"""Bottom-k MinHash (spec 005, FR-3; plan: in-house, one hash per shingle).

- Shingles: overlapping runs of `shingle_words` lowercase word tokens (`\\w+`). A text with
  fewer tokens gives one shingle of all of them; an empty text gives none.
- Each shingle is hashed once with keyed BLAKE2b (8 bytes). The key comes from the master
  seed, so sketches are reproducible on every platform.
- A sketch keeps the `sketch_size` smallest distinct hashes (or all of them).
- The Jaccard estimate for two texts is the share of the `sketch_size` smallest hashes of the
  two sketches' union that appear in both sketches. It is exact when the two texts have at
  most `sketch_size` distinct shingles between them. Standard error is about
  sqrt(J(1-J)/sketch_size).
- Pruning bound (exact): for shingle counts a <= b, Jaccard <= a/b.
"""

import hashlib
import heapq
import re
from dataclasses import dataclass, field

SHINGLE_WORDS = 5
SKETCH_SIZE = 256

_TOKEN = re.compile(r"\w+")


def shingles(text: str, shingle_words: int = SHINGLE_WORDS) -> set[str]:
    tokens = _TOKEN.findall(text.lower())
    if not tokens:
        return set()
    if len(tokens) < shingle_words:
        return {" ".join(tokens)}
    return {" ".join(tokens[i : i + shingle_words]) for i in range(len(tokens) - shingle_words + 1)}


def exact_jaccard(a: str, b: str, shingle_words: int = SHINGLE_WORDS) -> float:
    sa, sb = shingles(a, shingle_words), shingles(b, shingle_words)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def hash_key(seed: int) -> bytes:
    return hashlib.sha256(f"{seed}:minhash".encode()).digest()[:16]


@dataclass(frozen=True)
class Sketch:
    """The smallest hashes of a text's shingles, and how many distinct shingles it has."""

    hashes: frozenset[int]
    shingle_count: int
    smallest: tuple[int, ...] = field(repr=False)

    @property
    def empty(self) -> bool:
        return self.shingle_count == 0


def sketch(
    text: str,
    *,
    seed: int,
    shingle_words: int = SHINGLE_WORDS,
    sketch_size: int = SKETCH_SIZE,
) -> Sketch:
    key = hash_key(seed)
    values = {
        int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8, key=key).digest(), "big")
        for s in shingles(text, shingle_words)
    }
    smallest = tuple(heapq.nsmallest(sketch_size, values))
    return Sketch(hashes=frozenset(smallest), shingle_count=len(values), smallest=smallest)


def estimate(a: Sketch, b: Sketch, sketch_size: int = SKETCH_SIZE) -> float:
    """Estimated Jaccard similarity of the two texts' shingle sets. 0.0 if either is empty."""
    if a.empty or b.empty:
        return 0.0
    union = heapq.nsmallest(sketch_size, a.hashes | b.hashes)
    both = sum(1 for h in union if h in a.hashes and h in b.hashes)
    return both / len(union)


def upper_bound(a: Sketch, b: Sketch) -> float:
    """The largest Jaccard similarity the two shingle counts allow."""
    small, large = sorted((a.shingle_count, b.shingle_count))
    return small / large if large else 0.0


def similar_pairs(
    sketches: dict[str, Sketch], min_similarity: float, sketch_size: int = SKETCH_SIZE
) -> list[tuple[str, str, float]]:
    """Every pair (a, b) with a < b whose estimate is >= min_similarity.

    Pairs whose shingle counts rule out min_similarity are skipped without estimating.
    Sorted by falling estimate, then by IDs.
    """
    ids = sorted(
        (k for k, s in sketches.items() if not s.empty),
        key=lambda k: (sketches[k].shingle_count, k),
    )
    out: list[tuple[str, str, float]] = []
    for i, a in enumerate(ids):
        sa = sketches[a]
        for b in ids[i + 1 :]:
            sb = sketches[b]
            if sa.shingle_count / sb.shingle_count < min_similarity:
                break  # counts only grow from here, so the bound only falls
            est = estimate(sa, sb, sketch_size)
            if est >= min_similarity:
                x, y = sorted((a, b))
                out.append((x, y, est))
    out.sort(key=lambda p: (-p[2], p[0], p[1]))
    return out
