"""Spec 009 T3: readings, verdicts and the §8.3 outcome (FR-10, FR-12, AC-7, AC-8)."""

import pytest

from evidence_mapper.evaluation import verdict as v
from evidence_mapper.evaluation.uncertainty import Item, Uncertainty, assess
from evidence_mapper.evaluation.verdict import Outcome, Row, Verdict


def _u(x: int, n: int, units: int) -> Uncertainty:
    items = [Item(1 if i < x else 0, frozenset({f"c{i % units}"})) for i in range(n)]
    return assess(items, {}, b=50)


RECALL = v.SPECS[Row.extraction_recall]


def test_ac7_below_minimum_is_directional_even_when_met() -> None:
    """AC-7: 20 comments can't meet the 30-comment floor: DIRECTIONAL whatever p̂."""
    r = v.assess_row(RECALL, {"gold_occurrences": 348, "comments": 20}, _u(345, 348, 20))
    assert r.count_reading == "directional" and r.verdict == Verdict.DIRECTIONAL
    assert r.label == "DIRECTIONAL (observed met)"
    assert r.unmet_minimums == ["from ≥ 30 comments"]


def test_ac7_excluded_fails_at_any_n() -> None:
    """AC-7: an adjusted upper bound below target is FAILS, even below the minimums."""
    r = v.assess_row(RECALL, {"gold_occurrences": 40, "comments": 20}, _u(10, 40, 20))
    assert r.statistical == "excluded" and r.verdict == Verdict.FAILS


def test_meets_compatible_carries_lower_bound_sentence() -> None:
    r = v.assess_row(RECALL, {"gold_occurrences": 120, "comments": 40}, _u(110, 120, 40))
    assert r.verdict == Verdict.MEETS and r.label == "MEETS (compatible)"
    assert r.lower_bound_note and "as low as" in r.lower_bound_note


def test_below_target() -> None:
    r = v.assess_row(RECALL, {"gold_occurrences": 120, "comments": 40}, _u(104, 120, 40))
    assert r.verdict == Verdict.BELOW_TARGET


def test_no_data_is_directional() -> None:
    r = v.assess_row(v.SPECS[Row.canonical_precision], {}, None)
    assert r.verdict == Verdict.DIRECTIONAL and r.observed == "no data"


ALL_MEET = {s.row: Verdict.MEETS for s in v.GATE_ROWS}


@pytest.mark.parametrize(
    ("changes", "flag", "expected"),
    [
        ({}, False, Outcome.GO),
        ({Row.source_attribution: Verdict.FAILS}, False, Outcome.STOP_REFRAME),
        ({Row.canonical_precision: Verdict.FAILS}, False, Outcome.STOP_REFRAME),
        ({Row.extraction_recall: Verdict.FAILS}, False, Outcome.STOP_REFRAME),
        ({}, True, Outcome.STOP_REFRAME),
        ({Row.direct_conflict_precision: Verdict.DIRECTIONAL}, False, Outcome.NARROW),
        ({Row.direct_conflict_precision: Verdict.FAILS}, False, Outcome.NARROW),
        ({Row.direct_conflict_precision: Verdict.BELOW_TARGET}, False, Outcome.NARROW),
        ({Row.extraction_recall: Verdict.DIRECTIONAL}, False, Outcome.NO_AUTOMATIC),
        ({Row.output_validity: Verdict.FAILS}, False, Outcome.NO_AUTOMATIC),
        ({Row.extraction_precision: Verdict.FAILS}, False, Outcome.NO_AUTOMATIC),
    ],
)
def test_ac8_outcome_rules(changes: dict, flag: bool, expected: Outcome) -> None:  # type: ignore[type-arg]
    """AC-8: one case per §8.3 branch."""
    assert v.outcome({**ALL_MEET, **changes}, flag).outcome == expected
