"""The development/holdout split and the annotation order (spec 005, FR-8, FR-9; AC-5).

All randomness comes from SHA-256 keys, `key(seed, purpose, id)`: sorting by a key gives a
seeded random order that is identical on every platform and Python version.

Split, with holdout share h (as an exact fraction), N clusters and n_s in stratum s:
1. Each stratum's holdout count is floor(h * n_s), or one more.
2. The strata that round up are the first `round(h * N) - sum(floor(h * n_s))` strata with a
   fractional part, sorted by `key("round", stratum)`. The docket-wide holdout count is then
   exactly round(h * N), rounding halves up.
3. Within a stratum, clusters sorted by `key("side", cluster_id)` fill the holdout first.

Order: each side sorted by `key("order:<side>", cluster_id)`. The first `targets[side]`
clusters are marked for annotation.
"""

import hashlib
from collections import defaultdict
from fractions import Fraction
from typing import Literal

from pydantic import BaseModel

HOLDOUT_SHARE = Fraction(3, 5)
TARGETS: dict[str, int] = {"dev": 30, "holdout": 100}

Side = Literal["dev", "holdout"]


class Placement(BaseModel):
    side: Side
    order: int  # 1-based position in its side's annotation order
    annotate: bool


def key(seed: int, purpose: str, item: str) -> str:
    return hashlib.sha256(f"{seed}:{purpose}:{item}".encode()).hexdigest()


def _round_half_up(x: Fraction) -> int:
    return int((x + Fraction(1, 2)).__floor__())


def holdout_counts(sizes: dict[str, int], seed: int, share: Fraction) -> dict[str, int]:
    """Holdout clusters per stratum: floor or ceiling of share * size, totalling round(share*N)."""
    floors = {s: int((share * n).__floor__()) for s, n in sizes.items()}
    fractional = sorted(
        (s for s, n in sizes.items() if share * n != floors[s]), key=lambda s: key(seed, "round", s)
    )
    needed = _round_half_up(share * sum(sizes.values())) - sum(floors.values())
    counts = dict(floors)
    for s in fractional[:needed]:
        counts[s] += 1
    return counts


def assign(
    strata: dict[str, str],
    seed: int,
    share: Fraction = HOLDOUT_SHARE,
    targets: dict[str, int] | None = None,
) -> dict[str, Placement]:
    """Place every cluster (cluster_id -> stratum key) on one side, with its order."""
    targets = targets or TARGETS
    members: dict[str, list[str]] = defaultdict(list)
    for cid, s in strata.items():
        members[s].append(cid)
    counts = holdout_counts({s: len(m) for s, m in members.items()}, seed, share)
    side: dict[str, Side] = {}
    for s, cids in members.items():
        ranked = sorted(cids, key=lambda c: key(seed, "side", c))
        for i, cid in enumerate(ranked):
            side[cid] = "holdout" if i < counts[s] else "dev"
    out: dict[str, Placement] = {}
    for which in ("dev", "holdout"):
        ordered = sorted(
            (c for c in side if side[c] == which), key=lambda c: key(seed, f"order:{which}", c)
        )
        for pos, cid in enumerate(ordered, start=1):
            out[cid] = Placement(side=which, order=pos, annotate=pos <= targets[which])
    return out
