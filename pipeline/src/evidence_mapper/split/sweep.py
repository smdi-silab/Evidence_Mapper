"""Threshold sweep (spec 005, FR-4).

For each threshold, from highest to lowest: the number of clusters, the cluster-size
distribution, the 10 largest clusters by member IDs, and the merges added since the previous
(higher) threshold, as ID pairs with scores. No cannot-link pairs apply: the sweep comes
before review. The report holds IDs, scores and counts only, never text.
"""

from collections import Counter

from pydantic import BaseModel

from evidence_mapper import __version__
from evidence_mapper.split.cluster import Cluster, GroupIndex, Merge, build_clusters
from evidence_mapper.split.text import Freeze

DEFAULT_THRESHOLDS = tuple(round(0.5 + 0.05 * i, 2) for i in range(10))
LARGEST = 10


class SweepRow(BaseModel):
    threshold: float
    clusters: int
    sizes: dict[int, int]
    largest: list[Cluster]
    added: list[Merge]


def run_sweep(index: GroupIndex, freeze: Freeze, thresholds: list[float]) -> list[SweepRow]:
    ordered = sorted(set(thresholds), reverse=True)
    candidates = index.candidate_pairs(min(ordered))
    rows: list[SweepRow] = []
    seen: set[tuple[str, str]] = set()
    for tau in ordered:
        result = build_clusters(index, freeze, tau, candidates=candidates)
        applied = {(m.a, m.b) for m in result.applied}
        added = [m for m in result.applied if (m.a, m.b) not in seen]
        seen |= applied
        largest = sorted(result.clusters, key=lambda c: (-len(c.members), c.cluster_id))[:LARGEST]
        rows.append(
            SweepRow(
                threshold=tau,
                clusters=len(result.clusters),
                sizes=dict(sorted(Counter(len(c.members) for c in result.clusters).items())),
                largest=[c for c in largest if len(c.members) > 1],
                added=added,
            )
        )
    return rows


def _sizes(sizes: dict[int, int]) -> str:
    return ", ".join(f"{count}×{size}" for size, count in sizes.items())


def render_sweep(freeze: Freeze, index: GroupIndex, rows: list[SweepRow]) -> str:
    p = index.params
    lines = [
        f"# Threshold sweep: {freeze.freeze_id}",
        "",
        "IDs, scores and counts only; no comment text (spec 005, FR-4).",
        "",
        f"- Freeze manifest SHA-256: `{freeze.manifest_sha256}`",
        f"- Comments: {len(index.group_of)}; exact groups: {len(index.groups)}",
        f"- MinHash: bottom-k, sketch size {p.sketch_size}, shingles of {p.shingle_words} words, "
        f"seed {p.seed}",
        f"- Tool: evidence-mapper {__version__}",
        "",
        "## Summary",
        "",
        "| Threshold | Clusters | Largest | Merges added | Cluster sizes (count×size) |",
        "|---:|---:|---:|---:|---|",
    ]
    for r in rows:
        biggest = max(r.sizes) if r.sizes else 0
        lines.append(
            f"| {r.threshold:.2f} | {r.clusters} | {biggest} | {len(r.added)} | {_sizes(r.sizes)} |"
        )
    for r in rows:
        lines += ["", f"## Threshold {r.threshold:.2f}", ""]
        if r.largest:
            lines.append("Largest clusters:")
            lines.append("")
            for c in r.largest:
                lines.append(f"- `{c.cluster_id}` ({len(c.members)}): " + ", ".join(c.members))
            lines.append("")
        if r.added:
            lines.append("Merges added at this threshold (exact-group IDs, estimate):")
            lines.append("")
            for m in r.added:
                lines.append(f"- {m.a} + {m.b}: {m.similarity:.3f}")
        else:
            lines.append("No merges added at this threshold.")
    return "\n".join(lines) + "\n"
