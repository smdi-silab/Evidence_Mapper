"""Embedding top-K candidate pairs (spec 007 FR-10; design §5.1, §5.2 item 2).

Two modes, both over items of the **same kind**:

- `embeddings`: each item's K nearest items by cosine (the "embeddings alone" ablation, and
  variant A's retrieval);
- `issue_filtered`: the same, among items that share an issue (primary or secondary;
  `UNMAPPED` counts as an issue, as in pass 3's pairing). This matches C's candidate rule
  (plan 007 "C canonicalization").

An item's neighbours are sorted by descending cosine, ties broken by item ID, so the output
is deterministic (TX-06). Candidate pairs are the union of every item's top K, as unordered
pairs `(a, b)` with `a < b`.

Similarities use numpy when it is installed (the `embed` extra) and plain Python otherwise;
both give the same order.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from evidence_mapper.annotate.models import Kind
from evidence_mapper.retrieval.embed import Vector, cosine

Mode = Literal["embeddings", "issue_filtered"]
K_GRID = (5, 10, 20, 50)


class RetrievalItem(BaseModel):
    model_config = ConfigDict(frozen=True)

    item_id: str
    kind: Kind
    issues: frozenset[str]
    vector: Vector


def similarity_matrix(vectors: Sequence[Vector]) -> list[list[float]]:
    """Cosine between every pair of normalized vectors."""
    try:
        import numpy as np
    except ImportError:
        return [[cosine(a, b) for b in vectors] for a in vectors]
    m = np.asarray(vectors, dtype=np.float64)
    return (m @ m.T).tolist()


def neighbours(
    items: Sequence[RetrievalItem], mode: Mode, k_max: int
) -> dict[str, list[tuple[str, float]]]:
    """Each item's eligible neighbours, best first, at most `k_max`."""
    sims = similarity_matrix([it.vector for it in items])
    out: dict[str, list[tuple[str, float]]] = {}
    for i, a in enumerate(items):
        ranked = [
            (b.item_id, sims[i][j])
            for j, b in enumerate(items)
            if j != i and b.kind == a.kind and (mode == "embeddings" or bool(a.issues & b.issues))
        ]
        ranked.sort(key=lambda t: (-t[1], t[0]))
        out[a.item_id] = ranked[:k_max]
    return out


def candidate_pairs(nbrs: dict[str, list[tuple[str, float]]], k: int) -> set[tuple[str, str]]:
    """The union of every item's top K, as sorted pairs."""
    pairs: set[tuple[str, str]] = set()
    for a, ranked in nbrs.items():
        for b, _ in ranked[:k]:
            pairs.add((a, b) if a < b else (b, a))
    return pairs


def candidates_by_k(
    items: Sequence[RetrievalItem], mode: Mode, ks: Sequence[int] = K_GRID
) -> dict[int, set[tuple[str, str]]]:
    """Candidate pairs at each K, from one similarity pass."""
    nbrs = neighbours(items, mode, max(ks))
    return {k: candidate_pairs(nbrs, k) for k in ks}
