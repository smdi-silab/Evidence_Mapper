"""The stratified holdout pass 3 pool (spec 008 FR-3, FR-4, AC-4, AC-5; plan 008 §3; design
§5.3.2; ADR 0022 item 12; ADR 0026).

**Mapping (FR-3).** Each variant's predicted occurrences are matched to the adopted pass 1
occurrences with the AM-02 matcher (`evaluation.extraction.score_extraction`, per comment).
A matched prediction takes its gold occurrence's pass 2 group. A predicted proposition pair
(P, Q) maps to every gold group pair (g(p), g(q)) over matched members p of P and q of Q;
pairs inside one gold group need no label. Unmatched predictions are extraction errors,
counted per variant.

**Readings fixed here (before any pool is built).**
- A variant's *predicted merges* are its propositions' member pairs plus the proposition pairs
  it labels `EQUIVALENT`. Its *predicted conflicts* are proposition pairs labeled
  `DIRECT_CONFLICT` or `PARTIAL_OR_QUALIFIED_CONFLICT` at its K (C's checked P2 label;
  variant A's rule label at the frozen K = 20).
- Only same-kind gold group pairs enter the pool. A pair whose two groups come from one
  comment is dropped (as spec 006 FR-7).
- Strata, in order, first wins (design §5.3.2):
  - **S1:** C's three runs' predicted merges and conflicts, all (spec 008 Open question 2).
    No pass 2 flagged pairs exist in this holdout (`adoption.json`: flagged 0); any that did
    would join S1. Over 400 pairs: refused, nothing written (AC-5).
  - **S2:** the other variants' predictions (A; B's W; ablations 1 and 4), sub-strata
    variant group x merge/conflict, up to 100 split evenly over the non-empty sub-strata.
  - **S3:** retrieval candidates (every variant's ranks, both modes) by best rank band
    1-5, 6-10, 11-20, 21-50, up to `S3_PER_BAND` x N / 100 per band.
  - **S4:** within-issue gold group pairs (same `issue`) by kind, up to 250 x N / 100,
    split evenly with an unfilled share going to the other kind.
  - **S5:** cross-issue same-kind pairs, 50; never weighted into a rate.
- Seeds: each draw uses `random.Random(f"{seed}:{stratum}:{sub}")` on the pool sorted by
  pair ID, so the same seed gives the same pool.

The pool file (committed) holds IDs, strata and counts only; never text or labels.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import random
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from evidence_mapper.annotate.groups import Group
from evidence_mapper.annotate.inputs import AnnotateError, manifests_dir
from evidence_mapper.annotate.models import Kind, Occurrence, PairLabel
from evidence_mapper.annotate.pairs import pair_id
from evidence_mapper.evaluation.extraction import ScoredItem, score_extraction

S1_MAX = 400
S2_TOTAL = 100
S3_PER_BAND = 50  # at the 100-cluster ceiling
S4_TOTAL = 250  # at the 100-cluster ceiling
S5_TOTAL = 50
CEILING_CLUSTERS = 100
BANDS = ((1, 5), (6, 10), (11, 20), (21, 50))
S1_VARIANTS = ("C", "C-run2", "C-run3")
CONFLICTS = frozenset(
    {PairLabel.DIRECT_CONFLICT.value, PairLabel.PARTIAL_OR_QUALIFIED_CONFLICT.value}
)
EQUIVALENT = PairLabel.EQUIVALENT.value
POOL_FILE = "pool.json"

GPair = tuple[str, str]  # gold group IDs, sorted


def gpair(a: str, b: str) -> GPair:
    return (a, b) if a < b else (b, a)


def variant_group(variant: str) -> str | None:
    """S2's sub-stratum group; None for S1's variants."""
    if variant in S1_VARIANTS:
        return None
    if variant == "A":
        return "A"
    if variant == "B-W":
        return "B"
    return "ablations"


# Gold


@dataclass
class Gold:
    groups: dict[str, Group]
    occ_group: dict[str, str]
    comments: dict[str, frozenset[str]]
    occurrences: list[Occurrence]

    @classmethod
    def build(cls, groups: Iterable[Group], occurrences: list[Occurrence]) -> Gold:
        by_id = {g.group_id or "": g for g in groups}
        occ_group = {m: gid for gid, g in by_id.items() for m in g.members}
        if set(occ_group) != {o.occurrence_id for o in occurrences}:
            raise AnnotateError("The pass 2 groups don't cover exactly the adopted occurrences")
        comment = {o.occurrence_id: o.comment_id for o in occurrences}
        comments = {gid: frozenset(comment[m] for m in g.members) for gid, g in by_id.items()}
        return cls(by_id, occ_group, comments, occurrences)

    def same_comment(self, p: GPair) -> bool:
        return len(self.comments[p[0]] | self.comments[p[1]]) == 1

    def same_kind(self, p: GPair) -> bool:
        return self.groups[p[0]].kind == self.groups[p[1]].kind


# Predictions mapped to gold


class VariantInput(BaseModel):
    """What the pool needs from a chain output (see `runs.chain.ChainOutput`)."""

    variant: str
    occurrences: list[ScoredItem]
    propositions: dict[str, list[str]]
    ranks: dict[str, dict[str, int]]
    k: int | None
    labels: dict[str, str | None]


@dataclass
class Mapped:
    variant: str
    matched: int
    unmatched: int
    merges: set[GPair] = field(default_factory=set)
    conflicts: set[GPair] = field(default_factory=set)
    ranks: dict[GPair, int] = field(default_factory=dict)


def map_variant(
    v: VariantInput, gold: Gold, pages: Mapping[tuple[str, int], str], comment_ids: list[str]
) -> Mapped:
    gold_items = [
        ScoredItem(
            occurrence_id=o.occurrence_id, comment_id=o.comment_id, kind=o.kind, spans=o.spans
        )
        for o in gold.occurrences
    ]
    results = score_extraction(gold_items, v.occurrences, dict(pages), comment_ids)
    pred_gold = {p: g for r in results for g, p in r.matched}
    to_group = {p: gold.occ_group[g] for p, g in pred_gold.items()}
    m = Mapped(v.variant, matched=len(pred_gold), unmatched=len(v.occurrences) - len(pred_gold))

    def groups_of(pid: str) -> set[str]:
        return {to_group[o] for o in v.propositions.get(pid, []) if o in to_group}

    def expand(a: str, b: str) -> set[GPair]:
        return {gpair(x, y) for x in groups_of(a) for y in groups_of(b) if x != y}

    for pid in v.propositions:
        gs = sorted(groups_of(pid))
        m.merges.update(gpair(x, y) for x, y in itertools.combinations(gs, 2))
    for key, label in v.labels.items():
        a, b = key.split("|")
        rank = v.ranks.get("issue_filtered", v.ranks.get("embeddings", {})).get(key)
        if v.k is not None and rank is not None and rank > v.k:
            continue  # A labels every pair to K = 50; its predictions are at its K
        if label == EQUIVALENT:
            m.merges |= expand(a, b)
        elif label in CONFLICTS:
            m.conflicts |= expand(a, b)
    for ranks in v.ranks.values():
        for key, r in ranks.items():
            a, b = key.split("|")
            for p in expand(a, b):
                m.ranks[p] = min(r, m.ranks.get(p, r))
    return m


# The pool


class Stratum(BaseModel):
    pool: int
    drawn: int
    sub: dict[str, Stratum] = {}


class PoolPair(BaseModel):
    model_config = ConfigDict(frozen=True)

    pair_id: str
    a: str
    b: str
    kind: Kind
    stratum: str
    sub: str | None = None


class VariantCounts(BaseModel):
    matched_predictions: int
    unmatched_predictions: int
    merges: int
    conflicts: int


class PoolFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    set_id: str
    seed: int
    comments: int
    groups_sha256: str
    step7_sha256: str
    caps: dict[str, int]
    same_comment_dropped: int
    variants: dict[str, VariantCounts]
    strata: dict[str, Stratum]
    pairs: list[PoolPair]


def caps_for(n_comments: int) -> dict[str, int]:
    scale = n_comments / CEILING_CLUSTERS
    return {
        "S1_max": S1_MAX,
        "S2": S2_TOTAL,
        "S3_per_band": max(1, round(S3_PER_BAND * scale)),
        "S4": max(1, round(S4_TOTAL * scale)),
        "S5": S5_TOTAL,
    }


def split_even(pools: Mapping[str, int], total: int) -> dict[str, int]:
    """Split `total` as evenly as possible over sub-strata, giving any share a sub-stratum
    can't fill to the others, in name order."""
    out = {name: 0 for name in pools}
    left = total
    open_ = sorted(n for n, size in pools.items() if size > 0)
    while left > 0 and open_:
        share, extra = divmod(left, len(open_))
        nxt = []
        for i, name in enumerate(open_):
            want = share + (1 if i < extra else 0)
            got = min(want, pools[name] - out[name])
            out[name] += got
            left -= got
            if out[name] < pools[name]:
                nxt.append(name)
        if nxt == open_ and share == 0 and extra == 0:
            break
        open_ = nxt
    return out


def _draw(pool: Iterable[GPair], n: int, seed: int, tag: str) -> list[GPair]:
    ordered = sorted(pool)
    return sorted(random.Random(f"{seed}:{tag}").sample(ordered, n))


class PoolRefusal(AnnotateError):
    """S1 is larger than the limit: the lead decides (ADR 0022 item 12). Nothing written."""


def build_pool(
    gold: Gold,
    mapped: Mapping[str, Mapped],
    *,
    set_id: str,
    seed: int,
    n_comments: int,
    groups_sha256: str,
    step7_sha256: str,
    flagged: Iterable[GPair] = (),
) -> PoolFile:
    caps = caps_for(n_comments)
    gids = sorted(gold.groups)
    universe = [(a, b) for a, b in itertools.combinations(gids, 2) if gold.same_kind((a, b))]
    dropped = {p for p in universe if gold.same_comment(p)}
    eligible = set(universe) - dropped
    taken: set[GPair] = set()
    pairs: list[PoolPair] = []
    strata: dict[str, Stratum] = {}

    def add(chosen: Iterable[GPair], stratum: str, sub: str | None) -> None:
        for a, b in chosen:
            taken.add((a, b))
            pairs.append(
                PoolPair(
                    pair_id=pair_id(a, b),
                    a=a,
                    b=b,
                    kind=gold.groups[a].kind,
                    stratum=stratum,
                    sub=sub,
                )
            )

    # S1: all
    s1: set[GPair] = {gpair(*p) for p in flagged}
    for name in S1_VARIANTS:
        if name in mapped:
            s1 |= mapped[name].merges | mapped[name].conflicts
    s1 &= eligible
    if len(s1) > caps["S1_max"]:
        raise PoolRefusal(
            f"S1 holds {len(s1)} pairs, more than {caps['S1_max']}: the lead decides whether "
            "to raise the budget (ADR 0022 item 12). No pool was written."
        )
    add(sorted(s1), "S1", None)
    strata["S1"] = Stratum(pool=len(s1), drawn=len(s1))

    # S2: other variants' predictions, by group x merge/conflict
    s2_pools: dict[str, set[GPair]] = {}
    for name, mp in sorted(mapped.items()):
        group = variant_group(name)
        if group is None:
            continue
        for what, found in (("merge", mp.merges), ("conflict", mp.conflicts)):
            s2_pools.setdefault(f"{group}:{what}", set()).update(found)
    claimed: set[GPair] = set()
    for sub in sorted(s2_pools):  # a pair in two sub-strata goes to the first
        s2_pools[sub] = (s2_pools[sub] & eligible) - taken - claimed
        claimed |= s2_pools[sub]
    n2 = split_even({k: len(v) for k, v in s2_pools.items()}, caps["S2"])
    subs2 = {}
    for sub, pool in sorted(s2_pools.items()):
        chosen = _draw(pool, n2[sub], seed, f"S2:{sub}")
        add(chosen, "S2", sub)
        subs2[sub] = Stratum(pool=len(pool), drawn=len(chosen))
    strata["S2"] = Stratum(
        pool=sum(s.pool for s in subs2.values()),
        drawn=sum(s.drawn for s in subs2.values()),
        sub=subs2,
    )

    # S3: retrieval candidates by best rank band
    best: dict[GPair, int] = {}
    for mp in mapped.values():
        for p, r in mp.ranks.items():
            best[p] = min(r, best.get(p, r))
    subs3 = {}
    for lo, hi in BANDS:
        sub = f"rank{lo}-{hi}"
        pool = {p for p, r in best.items() if lo <= r <= hi} & eligible
        pool -= taken
        chosen = _draw(pool, min(len(pool), caps["S3_per_band"]), seed, f"S3:{sub}")
        add(chosen, "S3", sub)
        subs3[sub] = Stratum(pool=len(pool), drawn=len(chosen))
    strata["S3"] = Stratum(
        pool=sum(s.pool for s in subs3.values()),
        drawn=sum(s.drawn for s in subs3.values()),
        sub=subs3,
    )

    # S4: within-issue pairs by kind
    within = {p for p in eligible if gold.groups[p[0]].issue == gold.groups[p[1]].issue}
    s4_pools = {
        k.value: {p for p in within if gold.groups[p[0]].kind == k} - taken
        for k in (Kind.claim, Kind.recommendation)
    }
    n4 = split_even({k: len(v) for k, v in s4_pools.items()}, caps["S4"])
    subs4 = {}
    for sub, pool in sorted(s4_pools.items()):
        chosen = _draw(pool, n4[sub], seed, f"S4:{sub}")
        add(chosen, "S4", sub)
        subs4[sub] = Stratum(pool=len(pool), drawn=len(chosen))
    strata["S4"] = Stratum(
        pool=sum(s.pool for s in subs4.values()),
        drawn=sum(s.drawn for s in subs4.values()),
        sub=subs4,
    )

    # S5: cross-issue sample
    s5 = {p for p in eligible if gold.groups[p[0]].issue != gold.groups[p[1]].issue} - taken
    chosen = _draw(s5, min(len(s5), caps["S5"]), seed, "S5")
    add(chosen, "S5", None)
    strata["S5"] = Stratum(pool=len(s5), drawn=len(chosen))

    return PoolFile(
        set_id=set_id,
        seed=seed,
        comments=n_comments,
        groups_sha256=groups_sha256,
        step7_sha256=step7_sha256,
        caps=caps,
        same_comment_dropped=len(dropped),
        variants={
            name: VariantCounts(
                matched_predictions=mp.matched,
                unmatched_predictions=mp.unmatched,
                merges=len(mp.merges & eligible),
                conflicts=len(mp.conflicts & eligible),
            )
            for name, mp in sorted(mapped.items())
        },
        strata=strata,
        pairs=pairs,
    )


def pool_path(data_dir: Path, set_id: str) -> Path:
    return manifests_dir(data_dir, set_id) / POOL_FILE


def write_pool(data_dir: Path, pool: PoolFile) -> Path:
    """Exclusive: a pool is built once; the same content again is a no-op."""
    path = pool_path(data_dir, pool.set_id)
    text = json.dumps(pool.model_dump(mode="json"), indent=1, sort_keys=True) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != text:
            raise AnnotateError(f"{path} exists with other content; a new pool is the lead's call")
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def load_pool(data_dir: Path, set_id: str) -> PoolFile:
    path = pool_path(data_dir, set_id)
    if not path.is_file():
        raise AnnotateError(f"No pool for {set_id}: build it first")
    return PoolFile.model_validate_json(path.read_text(encoding="utf-8"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
