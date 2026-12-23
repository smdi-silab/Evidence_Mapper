"""g0b-acceptability task 7.1: D, its denominator, the splitting cases from gate.md and the
by-kind split, on hand-made reviews with expected values computed by hand; V's Wilson
intervals; A's status."""

from __future__ import annotations

import pytest

from evidence_mapper.annotate.models import Kind
from evidence_mapper.evaluation.g0b import score as s
from evidence_mapper.evaluation.g0b.constants import Mark, Reason
from evidence_mapper.evaluation.g0b.review import CommentReview, MissingMark, PropMark

C, R = Kind.claim, Kind.recommendation


def _review(marks: dict[str, tuple[Mark, Reason | None]], missing: list[Kind]) -> CommentReview:
    return CommentReview(
        marks={key: PropMark(mark=m, reason=r, at="t") for key, (m, r) in marks.items()},
        missing=[
            MissingMark(id=f"m{i}", sentence="x#s0001", kind=kind, at="t")
            for i, kind in enumerate(missing, start=1)
        ],
        seconds_open=60.0,
    )


A, D = Mark.agree, Mark.disagree


def test_splitting_cases_from_gate_md() -> None:
    """One listed proposition that should be two: Agree + Missing (D = 1/2).
    Two listed that should be one: Agree + Disagree (D = 1/2)."""
    one = _review({"c1#s0001/0": (A, None)}, [C])
    one_for_two = s.comment_d("c1", "short", {"c1#s0001": [C]}, one)
    assert (one_for_two.x, one_for_two.n) == (1, 2)
    two_for_one = s.comment_d(
        "c2",
        "short",
        {"c2#s0001": [C, C]},
        _review({"c2#s0001/0": (A, None), "c2#s0001/1": (D, Reason.repeat)}, []),
    )
    assert (two_for_one.x, two_for_one.n) == (1, 2)
    assert two_for_one.reasons == {"repeat on this sentence": 1}


def test_unmarked_proposition_is_an_error() -> None:
    with pytest.raises(ValueError, match="no mark"):
        s.comment_d("c", "short", {"c#s0001": [C]}, _review({}, []))


def test_d_pooled_by_kind_by_stratum_split_and_reasons() -> None:
    """Hand count:
    c1 (short): 4 propositions (3 claims, 1 rec); Disagree on 1 claim (wrong kind) and on
      the rec (no reason); 1 Missing rec.  x = 3, n = 5.
    c2 (long): 3 propositions (1 claim, 2 recs), all Agree; 2 Missing claims.  x = 2, n = 5.
    c3 (short): no propositions, no Missing.  x = 0, n = 0.
    D = 5/10. Claims: (1 + 2) / (4 + 2) = 3/6. Recs: (1 + 1) / (3 + 1) = 2/4.
    Short: 3/5; long: 2/5. Split: disagree 2/5, missing 3/5. Reasons over 2 Disagree marks:
    wrong kind 1, none given 1."""
    props = {
        "c1": {"c1#s0001": [C, C], "c1#s0002": [C, R]},
        "c2": {"c2#s0001": [C, R, R]},
        "c3": {},
    }
    reviews = {
        "c1": _review(
            {
                "c1#s0001/0": (A, None),
                "c1#s0001/1": (D, Reason.wrong_kind),
                "c1#s0002/0": (A, None),
                "c1#s0002/1": (D, None),
            },
            [R],
        ),
        "c2": _review({f"c2#s0001/{i}": (A, None) for i in range(3)}, [C, C]),
        "c3": _review({}, []),
    }
    anchor = [("c1", "short"), ("c2", "long"), ("c3", "short")]
    m = s.disagree(anchor, props, reviews, [], b_draws=200, seed=1)
    assert (m.d.x, m.d.n) == (5, 10)
    assert (m.by_kind["claim"].x, m.by_kind["claim"].n) == (3, 6)
    assert (m.by_kind["recommendation"].x, m.by_kind["recommendation"].n) == (2, 4)
    assert (m.by_stratum["short"].x, m.by_stratum["short"].n) == (3, 5)
    assert (m.by_stratum["long"].x, m.by_stratum["long"].n) == (2, 5)
    assert (m.split["disagree"].x, m.split["missing"].x, m.split["missing"].n) == (2, 3, 5)
    assert m.reason_counts["wrong kind"].x == 1 and m.reason_counts["none given"].x == 1
    assert m.reason_counts["other"].x == 0 and m.reason_counts["other"].n == 2
    assert m.minutes_open == 3.0
    # Under the minimums (10 propositions, 3 comments): DIRECTIONAL, so it can't clear.
    assert m.status == s.Status.directional and not m.clears
    assert m.interval.low is not None and m.interval.low <= 0.5 <= m.interval.high


def test_d_clears_at_the_bar_and_failed_rereads() -> None:
    """12 comments of 15 propositions each (180), 1 Disagree per comment (12):
    with 6 Missing, D = 18 / 186 = 0.097 ≤ 0.10 clears; with 12, D = 24 / 192 = 0.125."""
    anchor = [(f"c{i:02d}", "short" if i < 10 else "long") for i in range(12)]
    props = {c: {f"{c}#s0001": [C] * 15} for c, _ in anchor}

    def reviews(extra_missing: int) -> dict[str, CommentReview]:
        out = {}
        for j, (c, _) in enumerate(anchor):
            marks = {f"{c}#s0001/{i}": (D if i == 0 else A, None) for i in range(15)}
            out[c] = _review(marks, [C] if j < extra_missing else [])
        return out

    m = s.disagree(anchor, props, reviews(6), [], b_draws=100, seed=1)
    assert (m.d.x, m.d.n) == (18, 186) and m.status == s.Status.measured and m.clears
    # 12 Missing: 24 / 192 = 0.125 > 0.10.
    m = s.disagree(anchor, props, reviews(12), [], b_draws=100, seed=1)
    assert (m.d.x, m.d.n) == (24, 192) and not m.clears
    # One anchor comment failed after its re-read: left out, still measured.
    m = s.disagree(anchor, props, reviews(6), ["c00"], b_draws=100, seed=1)
    assert m.comments_reviewed == 11 and m.status == s.Status.measured
    # Two: stop criterion 2, not measured.
    m = s.disagree(anchor, props, reviews(6), ["c00", "c01"], b_draws=100, seed=1)
    assert m.status == s.Status.not_measured and not m.clears
    # Only one stratum present: directional.
    m = s.disagree(anchor[:10] + [("c99", "short")], props, reviews(0), [], b_draws=10, seed=1)
    assert m.status == s.Status.directional


def test_validity_wilson_and_status() -> None:
    runs = [
        s.ValidityRun(
            f"r{i}",
            True,
            58 - (i == 1),
            58,
            0,
            {"grid": 1} if i == 1 else {},
            {f"c{j}" for j in range(58)},
            {"c3"} if i == 1 else set(),
        )
        for i in range(3)
    ]
    m = s.validity(runs)
    assert (m.valid.x, m.valid.n) == (173, 174) and m.distinct_calls == 58
    assert m.status == s.Status.measured and m.clears  # 173/174 = 0.9943 ≥ 0.99
    assert m.wilson is not None and m.wilson.n == 174
    assert m.wilson_adjusted is not None and m.wilson_adjusted.n == 58
    assert m.wilson_adjusted.low < m.wilson.low  # fewer effective calls: wider
    two = s.validity(runs[:2])  # 115/116, under 150 calls
    assert two.status == s.Status.directional and not two.clears
    assert s.validity([]).status == s.Status.not_measured
