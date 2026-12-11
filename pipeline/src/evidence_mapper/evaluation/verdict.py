"""Gate rows, readings, verdicts and the §8.3 outcome (spec 009 FR-10, FR-12, AC-7, AC-8;
design v1 §8.1 to §8.3).

Each of the seven §8.1 rows has a target and a list of minimums: counts of raw labeled items
and of distinct units, never weighted estimates (ADR 0022 item 15). A row is
**gate-counting** only when every minimum is met.

Readings (§8.2), from the dependence-adjusted interval (§6.3):
- count: gate-counting · directional;
- observed: met (p̂ ≥ target) · not met;
- statistical: confirmed (low ≥ target) · compatible (low < target ≤ high) · excluded
  (high < target).

Verdicts: FAILS (excluded, at any n); MEETS (gate-counting and observed met, with its
statistical reading); BELOW TARGET (gate-counting, not met, compatible); DIRECTIONAL (not
gate-counting and not excluded, with its observed reading). A row with no data at all is
DIRECTIONAL with the observed reading "no data".

Outcome (§8.3), in order:
1. STOP / REFRAME if source attribution, canonical equivalence precision or extraction
   recall FAILS, or review found false merges that would materially mislead.
2. GO if every row MEETS.
3. NARROW if extraction (recall and precision), canonical equivalence precision, source
   attribution and retrieval recall MEET, and direct-conflict precision is BELOW TARGET,
   FAILS or DIRECTIONAL.
4. Otherwise no automatic outcome: the team decides from the evidence and says why.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

from pydantic import BaseModel

from evidence_mapper.evaluation.uncertainty import Uncertainty


class Row(StrEnum):
    extraction_recall = "extraction_recall"
    extraction_precision = "extraction_precision"
    canonical_precision = "canonical_precision"
    retrieval_recall = "retrieval_recall"
    direct_conflict_precision = "direct_conflict_precision"
    source_attribution = "source_attribution"
    output_validity = "output_validity"


class Minimum(BaseModel):
    count: str  # name of the count in the row's counts
    at_least: float
    what: str


class RowSpec(BaseModel):
    row: Row
    title: str
    target: float
    minimums: list[Minimum]


# Design §8.1, verbatim targets and minimums.
GATE_ROWS: tuple[RowSpec, ...] = (
    RowSpec(
        row=Row.extraction_recall,
        title="Occurrence extraction recall",
        target=0.90,
        minimums=[
            Minimum(count="gold_occurrences", at_least=100, what="≥ 100 gold occurrences"),
            Minimum(count="comments", at_least=30, what="from ≥ 30 comments"),
        ],
    ),
    RowSpec(
        row=Row.extraction_precision,
        title="Occurrence extraction precision",
        target=0.90,
        minimums=[
            Minimum(count="predictions", at_least=100, what="≥ 100 predictions"),
            Minimum(count="comments", at_least=30, what="from ≥ 30 comments"),
        ],
    ),
    RowSpec(
        row=Row.canonical_precision,
        title="Canonical equivalence precision",
        target=0.95,
        minimums=[
            Minimum(count="gold_equivalent_pairs", at_least=50, what="≥ 50 gold equivalent pairs"),
            Minimum(
                count="predicted_merged_pairs", at_least=50, what="≥ 50 predicted merged pairs"
            ),
            Minimum(count="gold_groups", at_least=15, what="gold pairs from ≥ 15 gold groups"),
            Minimum(
                count="predicted_clusters",
                at_least=15,
                what="merged pairs from ≥ 15 predicted clusters",
            ),
        ],
    ),
    RowSpec(
        row=Row.retrieval_recall,
        title="Relevant candidate retrieval recall",
        target=0.95,
        minimums=[
            Minimum(count="relevant_pairs", at_least=50, what="≥ 50 relevant pairs"),
            Minimum(count="comments", at_least=20, what="endpoints in ≥ 20 comments"),
        ],
    ),
    RowSpec(
        row=Row.direct_conflict_precision,
        title="Direct-conflict precision",
        target=0.90,
        minimums=[
            Minimum(
                count="gold_conflicts",
                at_least=30,
                what="≥ 30 gold genuine conflicts (labeled group pairs, direct or partial)",
            ),
            Minimum(count="coverage_floor_met", at_least=1, what="the coverage floor (≥ 0.5) met"),
            Minimum(
                count="conflict_comments", at_least=15, what="conflict endpoints in ≥ 15 comments"
            ),
        ],
    ),
    RowSpec(
        row=Row.source_attribution,
        title="Source attribution correctness",
        target=0.98,
        minimums=[
            Minimum(count="reviewed", at_least=100, what="≥ 100 predictions reviewed"),
            Minimum(count="comments", at_least=30, what="from ≥ 30 comments"),
        ],
    ),
    RowSpec(
        row=Row.output_validity,
        title="Structured output validity",
        target=0.99,
        minimums=[
            Minimum(count="calls", at_least=300, what="≥ 300 calls"),
            Minimum(count="comments", at_least=30, what="covering ≥ 30 comments"),
        ],
    ),
)
SPECS = {s.row: s for s in GATE_ROWS}


class Verdict(StrEnum):
    FAILS = "FAILS"
    MEETS = "MEETS"
    BELOW_TARGET = "BELOW TARGET"
    DIRECTIONAL = "DIRECTIONAL"


class Outcome(StrEnum):
    STOP_REFRAME = "STOP / REFRAME"
    GO = "GO"
    NARROW = "NARROW"
    NO_AUTOMATIC = "NO AUTOMATIC OUTCOME"


class RowResult(BaseModel):
    row: Row
    title: str
    target: float
    counts: dict[str, float]
    unmet_minimums: list[str]
    count_reading: str  # gate-counting | directional
    observed: str  # met | not met | no data
    statistical: str | None  # confirmed | compatible | excluded
    verdict: Verdict
    label: str  # e.g. "MEETS (compatible)", "DIRECTIONAL (observed met)"
    lower_bound_note: str | None  # the §8.2 sentence for MEETS (compatible)
    uncertainty: Uncertainty | None


def statistical_reading(target: float, u: Uncertainty | None) -> str | None:
    if u is None or u.adjusted is None:
        return None
    if u.adjusted.low >= target:
        return "confirmed"
    if u.adjusted.high < target:
        return "excluded"
    return "compatible"


def assess_row(spec: RowSpec, counts: Mapping[str, float], u: Uncertainty | None) -> RowResult:
    unmet = [m.what for m in spec.minimums if counts.get(m.count, 0) < m.at_least]
    count_reading = "directional" if unmet else "gate-counting"
    observed = (
        "no data" if u is None or u.p is None else ("met" if u.p >= spec.target else "not met")
    )
    stat = statistical_reading(spec.target, u)
    note = None
    if stat == "excluded":
        verdict, label = Verdict.FAILS, "FAILS"
    elif count_reading == "gate-counting" and observed == "met":
        verdict, label = Verdict.MEETS, f"MEETS ({stat})"
        if stat == "compatible" and u is not None and u.adjusted is not None:
            note = (
                "met on the holdout; the data are also consistent with a true rate as low as "
                f"{u.adjusted.low:.3f}"
            )
    elif count_reading == "gate-counting" and observed == "not met":
        verdict, label = Verdict.BELOW_TARGET, "BELOW TARGET"
    else:
        verdict, label = Verdict.DIRECTIONAL, f"DIRECTIONAL (observed {observed})"
    return RowResult(
        row=spec.row,
        title=spec.title,
        target=spec.target,
        counts=dict(counts),
        unmet_minimums=unmet,
        count_reading=count_reading,
        observed=observed,
        statistical=stat,
        verdict=verdict,
        label=label,
        lower_bound_note=note,
        uncertainty=u,
    )


class OutcomeResult(BaseModel):
    outcome: Outcome
    reasons: list[str]


STOP_ROWS = (Row.source_attribution, Row.canonical_precision, Row.extraction_recall)
NARROW_ROWS = (
    Row.extraction_recall,
    Row.extraction_precision,
    Row.canonical_precision,
    Row.source_attribution,
    Row.retrieval_recall,
)


def outcome(verdicts: Mapping[Row, Verdict], misleading_false_merges: bool) -> OutcomeResult:
    """Apply §8.3 in order. `misleading_false_merges` is the review's judgment (§8.3)."""
    fails = [r for r in STOP_ROWS if verdicts.get(r) == Verdict.FAILS]
    if fails or misleading_false_merges:
        reasons = [f"{SPECS[r].title} FAILS" for r in fails]
        if misleading_false_merges:
            reasons.append("review found false merges that would materially mislead")
        return OutcomeResult(outcome=Outcome.STOP_REFRAME, reasons=reasons)
    if all(verdicts.get(s.row) == Verdict.MEETS for s in GATE_ROWS):
        return OutcomeResult(outcome=Outcome.GO, reasons=["every gate row MEETS"])
    if all(verdicts.get(r) == Verdict.MEETS for r in NARROW_ROWS) and verdicts.get(
        Row.direct_conflict_precision
    ) in (Verdict.BELOW_TARGET, Verdict.FAILS, Verdict.DIRECTIONAL):
        return OutcomeResult(
            outcome=Outcome.NARROW,
            reasons=[
                "extraction, canonicalization, attribution and retrieval MEET; direct-conflict "
                f"precision is {verdicts[Row.direct_conflict_precision]}"
            ],
        )
    not_meeting = [
        f"{s.title}: {verdicts.get(s.row, 'not scored')}"
        for s in GATE_ROWS
        if verdicts.get(s.row) != Verdict.MEETS
    ]
    return OutcomeResult(
        outcome=Outcome.NO_AUTOMATIC,
        reasons=[
            "mixed or directional upstream (§8.3); rows not meeting: " + "; ".join(not_meeting)
        ],
    )
