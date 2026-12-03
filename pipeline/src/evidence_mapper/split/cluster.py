"""Near-duplicate clusters (spec 005, FR-3, FR-5, FR-6; AC-2, AC-3, AC-11).

- Exact groups (FR-2) are the starting units. A group's ID is its lowest comment ID; its
  members share one clustering text, so one sketch stands for the group.
- Candidate merges are group pairs whose MinHash estimate is >= the threshold. They are
  applied in order of falling similarity, ties broken by IDs, into a union-find.
- Must-link pairs (`same` review decisions) are applied first, as forced merges, whatever
  their similarity. A must-link that would join a cannot-link pair is an error.
- A merge is skipped if it would put any cannot-link pair into one cluster, including through
  a third comment. Skipped merges are recorded.
- Each applied merge records the sizes of the two clusters it joined.
- A cannot-link pair inside one exact group is an error: identical text can't be split.
- Cluster ID: `cl:<lowest member comment ID>`.
- Representative: longest clustering text, then earliest posted date, then lowest ID.
"""

from collections import defaultdict
from collections.abc import Iterable

from pydantic import BaseModel

from evidence_mapper.split.minhash import (
    SHINGLE_WORDS,
    SKETCH_SIZE,
    Sketch,
    estimate,
    similar_pairs,
    sketch,
)
from evidence_mapper.split.text import CommentText, Freeze, SplitInputError, exact_groups

DEFAULT_SEED = 20261202  # fixed by plan 005; never re-rolled


class MinHashParams(BaseModel):
    seed: int = DEFAULT_SEED
    shingle_words: int = SHINGLE_WORDS
    sketch_size: int = SKETCH_SIZE


class Merge(BaseModel):
    """A candidate merge between two exact groups, named by their lowest comment IDs."""

    a: str
    b: str
    similarity: float
    size_a: int | None = None
    size_b: int | None = None


class Cluster(BaseModel):
    cluster_id: str
    representative: str
    members: list[str]


class Clustering(BaseModel):
    threshold: float
    clusters: list[Cluster]
    applied: list[Merge]
    skipped: list[Merge]
    forced: list[Merge] = []


class GroupIndex:
    """Exact groups and their sketches, built once and reused for every threshold."""

    def __init__(self, texts: dict[str, CommentText], params: MinHashParams) -> None:
        self.texts = texts
        self.params = params
        self.groups: dict[str, list[str]] = {g[0]: g for g in exact_groups(texts)}
        self.group_of: dict[str, str] = {c: gid for gid, g in self.groups.items() for c in g}
        self.sketches: dict[str, Sketch] = {
            gid: sketch(
                texts[gid].text,
                seed=params.seed,
                shingle_words=params.shingle_words,
                sketch_size=params.sketch_size,
            )
            for gid in self.groups
        }

    def candidate_pairs(self, min_similarity: float) -> list[Merge]:
        return [
            Merge(a=a, b=b, similarity=s)
            for a, b, s in similar_pairs(self.sketches, min_similarity, self.params.sketch_size)
        ]


def _representative(members: list[str], texts: dict[str, CommentText], freeze: Freeze) -> str:
    def key(cid: str) -> tuple[int, int, str, str]:
        posted = freeze.comments[cid].posted_date
        return (-len(texts[cid].text), 0 if posted else 1, posted or "", cid)

    return min(members, key=key)


def build_clusters(
    index: GroupIndex,
    freeze: Freeze,
    threshold: float,
    *,
    candidates: list[Merge] | None = None,
    cannot_link: Iterable[tuple[str, str]] = (),
    must_link: Iterable[tuple[str, str]] = (),
) -> Clustering:
    """Merge exact groups at `threshold`, honouring must-link and cannot-link comment pairs."""
    partners: dict[str, set[str]] = defaultdict(set)
    for x, y in cannot_link:
        for cid in (x, y):
            if cid not in index.group_of:
                raise SplitInputError(f"Cannot-link pair names unknown comment {cid}")
        if index.group_of[x] == index.group_of[y]:
            raise SplitInputError(
                f"Cannot-link pair {x} / {y} is inside one exact group (identical text)"
            )
        partners[x].add(y)
        partners[y].add(x)

    parent = {gid: gid for gid in index.groups}
    comps: dict[str, list[str]] = {gid: list(g) for gid, g in index.groups.items()}

    def find(g: str) -> str:
        while parent[g] != g:
            parent[g] = parent[parent[g]]
            g = parent[g]
        return g

    def blocking(ra: str, rb: str) -> tuple[str, str] | None:
        """A cannot-link pair that joining these two clusters would put together, if any."""
        small, large = sorted((ra, rb), key=lambda r: len(comps[r]))
        for c in comps[small]:
            for p in partners.get(c, ()):
                if find(index.group_of[p]) == large:
                    return (c, p)
        return None

    def join(ra: str, rb: str, m: Merge) -> Merge:
        small, large = sorted((ra, rb), key=lambda r: len(comps[r]))
        record = m.model_copy(update={"size_a": len(comps[ra]), "size_b": len(comps[rb])})
        parent[small] = large
        comps[large].extend(comps.pop(small))
        return record

    forced: list[Merge] = []
    for x, y in sorted(tuple(sorted(pair)) for pair in must_link):
        for cid in (x, y):
            if cid not in index.group_of:
                raise SplitInputError(f"Must-link pair names unknown comment {cid}")
        ga, gb = index.group_of[x], index.group_of[y]
        ra, rb = find(ga), find(gb)
        if ra == rb:
            continue
        if clash := blocking(ra, rb):
            raise SplitInputError(
                f"Must-link pair {x} / {y} would join cannot-link pair {clash[0]} / {clash[1]}"
            )
        est = estimate(index.sketches[ga], index.sketches[gb], index.params.sketch_size)
        forced.append(join(ra, rb, Merge(a=x, b=y, similarity=round(est, 4))))

    pairs = candidates if candidates is not None else index.candidate_pairs(threshold)
    applied: list[Merge] = []
    skipped: list[Merge] = []
    for m in sorted(pairs, key=lambda p: (-p.similarity, p.a, p.b)):
        if m.similarity < threshold:
            continue
        ra, rb = find(m.a), find(m.b)
        if ra == rb:
            continue
        if blocking(ra, rb):
            skipped.append(m)
            continue
        applied.append(join(ra, rb, m))

    clusters = []
    for members in comps.values():
        members = sorted(members)
        clusters.append(
            Cluster(
                cluster_id=f"cl:{members[0]}",
                representative=_representative(members, index.texts, freeze),
                members=members,
            )
        )
    clusters.sort(key=lambda c: c.cluster_id)
    return Clustering(
        threshold=threshold, clusters=clusters, applied=applied, skipped=skipped, forced=forced
    )
