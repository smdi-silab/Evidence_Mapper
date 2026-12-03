"""Occurrence matching (AM-02; experiment design §6.1), used for agreement between annotators.

- Tokens: `\\w+` matches in the frozen page text. A token is identified by its position
  (doc_id, page, start), so repeated words stay distinct. A span's token set is every token
  whose first character lies inside one of its locators.
- Candidate pair (same comment only): Jaccard >= 0.5, or containment: one token set inside
  the other and covering at least 30% of the larger set.
- Assignment: one-to-one, maximizing total Jaccard (Hungarian algorithm, pure Python).
"""

import re
from collections.abc import Sequence

from pydantic import BaseModel

from evidence_mapper.annotate.models import Locator

JACCARD_MIN = 0.5
CONTAINMENT_MIN = 0.30
_TOKEN = re.compile(r"\w+")

Token = tuple[str, int, int]


def page_tokens(page_text: dict[tuple[str, int], str]) -> dict[tuple[str, int], list[int]]:
    """Token start offsets for each page."""
    return {k: [m.start() for m in _TOKEN.finditer(t)] for k, t in page_text.items()}


def span_tokens(
    locators: Sequence[Locator], tokens: dict[tuple[str, int], list[int]]
) -> frozenset[Token]:
    out: set[Token] = set()
    for loc in locators:
        for start in tokens.get((loc.doc_id, loc.page), []):
            if loc.start <= start < loc.end:
                out.add((loc.doc_id, loc.page, start))
    return frozenset(out)


class Candidate(BaseModel):
    i: int
    j: int
    jaccard: float
    containment: bool


def candidate(a: frozenset[Token], b: frozenset[Token]) -> tuple[float, bool] | None:
    if not a or not b:
        return None
    inter = len(a & b)
    jac = inter / len(a | b)
    small, large = (a, b) if len(a) <= len(b) else (b, a)
    contained = small <= large and len(small) / len(large) >= CONTAINMENT_MIN
    if jac >= JACCARD_MIN or contained:
        return jac, contained and jac < JACCARD_MIN
    return None


def candidates(a: list[frozenset[Token]], b: list[frozenset[Token]]) -> list[Candidate]:
    out = []
    for i, ta in enumerate(a):
        for j, tb in enumerate(b):
            hit = candidate(ta, tb)
            if hit is not None:
                out.append(Candidate(i=i, j=j, jaccard=hit[0], containment=hit[1]))
    return out


def hungarian_max(weights: list[list[float]]) -> list[tuple[int, int]]:
    """One-to-one assignment maximizing the total weight of a rectangular matrix.

    Returns (row, column) pairs for every row when rows <= columns, else for every column;
    callers drop pairs with no candidate. O(n^3), Kuhn-Munkres with potentials.
    """
    rows = len(weights)
    cols = len(weights[0]) if rows else 0
    if rows == 0 or cols == 0:
        return []
    n = max(rows, cols)
    top = max((w for row in weights for w in row), default=0.0)
    cost = [
        [(top - weights[i][j]) if i < rows and j < cols else top for j in range(n)]
        for i in range(n)
    ]
    inf = float("inf")
    u = [0.0] * (n + 1)
    v = [0.0] * (n + 1)
    p = [0] * (n + 1)
    way = [0] * (n + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [inf] * (n + 1)
        used = [False] * (n + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = inf
            j1 = 0
            for j in range(1, n + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    return sorted((p[j] - 1, j - 1) for j in range(1, n + 1) if p[j] - 1 < rows and j - 1 < cols)


def assign(cands: list[Candidate], n_a: int, n_b: int) -> list[Candidate]:
    """The one-to-one matches among candidates that maximize total Jaccard."""
    if not cands:
        return []
    by_cell = {(c.i, c.j): c for c in cands}
    weights = [[0.0] * n_b for _ in range(n_a)]
    for (i, j), c in by_cell.items():
        weights[i][j] = c.jaccard  # > 0: every candidate shares a token
    return [by_cell[cell] for cell in hungarian_max(weights) if cell in by_cell]
