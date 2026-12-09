"""Variant A canonicalization: embedding agglomerative clustering (spec 007 FR-7; R4).

Items of the same kind are clustered by cosine with **complete linkage** at τ_eq: two items
share a cluster only if every pair in the cluster has cosine ≥ τ_eq. Complete linkage is
fixed in advance (not tuned): it can't chain dissimilar items together, which protects
precision, the gate metric for canonicalization. Variant A has no issue tags, so it clusters
across issues; kinds are never mixed.

Uses scipy (the `embed` extra). Items are sorted by ID first, so the result is deterministic;
clusters are returned sorted, each with sorted members.
"""

from __future__ import annotations

from collections.abc import Sequence

from evidence_mapper.annotate.models import Kind
from evidence_mapper.retrieval.embed import Vector

LINKAGE = "complete"


def cluster(items: Sequence[tuple[str, Kind, Vector]], tau_eq: float) -> list[list[str]]:
    """`items`: (item ID, kind, normalized vector). Returns clusters of item IDs."""
    import numpy as np
    from scipy.cluster.hierarchy import fcluster, linkage

    out: list[list[str]] = []
    for kind in Kind:
        group = sorted((i for i in items if i[1] == kind), key=lambda i: i[0])
        if len(group) < 2:
            out += [[i[0]] for i in group]
            continue
        m = np.asarray([i[2] for i in group], dtype=np.float64)
        sims = np.clip(m @ m.T, -1.0, 1.0)
        n = len(group)
        # Condensed cosine distances, as scipy expects.
        dist = np.concatenate([1.0 - sims[i, i + 1 :] for i in range(n - 1)])
        dist = np.clip(dist, 0.0, 2.0)
        z = linkage(dist, method=LINKAGE)
        # A merge at distance d joins clusters whose farthest pair has distance d; keep
        # merges with d <= 1 - tau (cosine >= tau). The epsilon absorbs float error.
        labels = fcluster(z, t=1.0 - tau_eq + 1e-9, criterion="distance")
        by_label: dict[int, list[str]] = {}
        for (item_id, _, _), lab in zip(group, labels, strict=True):
            by_label.setdefault(int(lab), []).append(item_id)
        out += [sorted(c) for c in by_label.values()]
    return sorted(out)
