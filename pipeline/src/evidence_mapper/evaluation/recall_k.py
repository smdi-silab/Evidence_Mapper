"""Retrieval Recall@K on dev (spec 007 FR-12, R7; design §6.2, §5.3.2).

Relevant gold pairs: labeled `EQUIVALENT` (across gold groups), `DIRECT_CONFLICT`,
`PARTIAL_OR_QUALIFIED_CONFLICT` or `RELATED_COMPATIBLE`; plus pass 2 within-group pairs at
weight 1. A relevant pair is found when its ends share a predicted cluster or form a
candidate pair at K.

Weights: a dev30 labeled pair stands for its FR-7 stratum, so its weight is the stratum's
pool ÷ drawn (recorded in `pairs.json`). The cross-issue claim stratum can't enter a
weighted rate (design §5.3.2 item 4: ten drawn pairs weigh about 2,500 each); it is reported
separately as raw counts. The weighted figure is an estimate and is stated as one.
"""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import BaseModel

from evidence_mapper.annotate.models import Kind, PairLabel, PairSource
from evidence_mapper.evaluation.wilson import Rate, WeightedRate

RELEVANT = frozenset(
    {
        PairLabel.EQUIVALENT,
        PairLabel.DIRECT_CONFLICT,
        PairLabel.PARTIAL_OR_QUALIFIED_CONFLICT,
        PairLabel.RELATED_COMPATIBLE,
    }
)
CROSS_ISSUE_STRATUM = "claim_cross_issue"
WITHIN_GROUP = "within_group"


def stratum_of(kind: Kind, source: PairSource) -> str:
    """The FR-7 cap stratum of a dev30 labeled pair (`annotate.pairs._capped`)."""
    if kind == Kind.recommendation:
        return "recommendation"
    if source == PairSource.within_issue:
        return "claim_within_issue"
    return CROSS_ISSUE_STRATUM


class RelevantPair(BaseModel):
    a: str
    b: str
    stratum: str
    weight: float
    conflict: bool = False


def relevant_pairs(
    labeled: Iterable[tuple[str, str, Kind, PairSource, PairLabel]],
    strata: dict[str, tuple[int, int]],
    within_group: Iterable[tuple[str, str]] = (),
) -> list[RelevantPair]:
    """`labeled`: (a, b, kind, pair source, gold label). `strata`: name → (pool, drawn)."""
    out = [RelevantPair(a=a, b=b, stratum=WITHIN_GROUP, weight=1.0) for a, b in within_group]
    for a, b, kind, source, label in labeled:
        if label not in RELEVANT:
            continue
        stratum = stratum_of(kind, source)
        pool, drawn = strata[stratum]
        out.append(
            RelevantPair(
                a=a,
                b=b,
                stratum=stratum,
                weight=pool / drawn,
                conflict=label
                in (PairLabel.DIRECT_CONFLICT, PairLabel.PARTIAL_OR_QUALIFIED_CONFLICT),
            )
        )
    return out


class RecallAtK(BaseModel):
    k: int
    weighted: WeightedRate  # strata other than cross-issue, within-group at weight 1
    conflicts: Rate
    cross_issue: Rate  # sensitivity: raw, never weighted
    by_stratum: dict[str, Rate]


def recall_at_k(
    k: int,
    relevant: list[RelevantPair],
    candidates: Iterable[tuple[str, str]],
    same_cluster: Iterable[tuple[str, str]] = (),
) -> RecallAtK:
    found_pairs = {frozenset(p) for p in candidates} | {frozenset(p) for p in same_cluster}

    def hit(p: RelevantPair) -> bool:
        return frozenset((p.a, p.b)) in found_pairs

    main = [p for p in relevant if p.stratum != CROSS_ISSUE_STRATUM]
    cross = [p for p in relevant if p.stratum == CROSS_ISSUE_STRATUM]
    conflicts = [p for p in relevant if p.conflict]
    strata = sorted({p.stratum for p in relevant})
    return RecallAtK(
        k=k,
        weighted=WeightedRate.of([(hit(p), p.weight) for p in main]),
        conflicts=Rate.of(sum(hit(p) for p in conflicts), len(conflicts)),
        cross_issue=Rate.of(sum(hit(p) for p in cross), len(cross)),
        by_stratum={
            s: Rate.of(
                sum(hit(p) for p in relevant if p.stratum == s),
                sum(1 for p in relevant if p.stratum == s),
            )
            for s in strata
        },
    )
