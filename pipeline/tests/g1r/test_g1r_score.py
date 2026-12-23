"""g1r-qwen-review task 5.2: D at exactly the bar, each minimum making D DIRECTIONAL, an
incomplete review refused with the comments named, the Missing rate, and run agreement on
hand-computed counts."""

from __future__ import annotations

import pytest

from evidence_mapper.annotate.models import Kind
from evidence_mapper.evaluation.g0b.constants import Mark, Reason
from evidence_mapper.evaluation.g0b.review import CommentReview, MissingMark, PropMark, prop_key
from evidence_mapper.evaluation.g1r import constants as k
from evidence_mapper.evaluation.g1r import score as sc

C, R = Kind.claim, Kind.recommendation


def _set(n_comments: int, per: int, kind: Kind = C) -> dict[str, dict[str, list[Kind]]]:
    return {f"c{i:02d}": {f"c{i:02d}#s1": [kind] * per} for i in range(n_comments)}


def _review(
    props: dict[str, dict[str, list[Kind]]], disagree: int = 0, missing: int = 0
) -> dict[str, CommentReview]:
    """Agree on everything, then `disagree` Disagree marks and `missing` Missing marks spread
    over the first comments (one each)."""
    out = {}
    for n, (cid, units) in enumerate(props.items()):
        cr = CommentReview(done=True, seconds_open=30.0)
        for uid, kinds in units.items():
            for i in range(len(kinds)):
                cr.marks[prop_key(uid, i)] = PropMark(mark=Mark.agree, at="t")
        if n < disagree:
            uid = next(iter(units))
            cr.marks[prop_key(uid, 0)] = PropMark(
                mark=Mark.disagree, reason=Reason.wrong_kind, at="t"
            )
        if n < missing:
            cr.missing.append(MissingMark(id="m1", sentence=next(iter(units)), kind=R, at="t"))
        out[cid] = cr
    return out


def _d(props: dict[str, dict[str, list[Kind]]], rv: dict[str, CommentReview]) -> sc.DisagreeMetric:
    return sc.disagree(list(props), props, rv, b_draws=200, seed=k.BOOTSTRAP_SEED)


def test_bar_at_exactly_one_tenth_clears() -> None:
    props = _set(28, 6)  # 168 propositions
    m = _d(props, _review(props, disagree=12, missing=2))  # 14 / 170
    assert (m.d.x, m.d.n) == (14, 170) and m.status == sc.Status.measured and m.clears
    props = _set(28, 5)  # 140 + 10 missing = 150: x = 15 is exactly 0.10
    m = _d(props, _review(props, disagree=5, missing=10))
    assert (m.d.x, m.d.n) == (15, 150) and m.d.value == 0.1
    assert m.status == sc.Status.measured and m.clears
    m = _d(props, _review(props, disagree=6, missing=10))  # 16 / 150
    assert m.status == sc.Status.measured and not m.clears


def test_breakdowns_and_missing_rate() -> None:
    props = _set(28, 6)
    m = _d(props, _review(props, disagree=3, missing=2))
    assert (m.split["disagree"].x, m.split["missing"].x, m.split["disagree"].n) == (3, 2, 5)
    assert (m.missing_rate.x, m.missing_rate.n) == (2, 170)
    assert (m.by_kind["claim"].x, m.by_kind["claim"].n) == (3, 168)
    assert (m.by_kind["recommendation"].x, m.by_kind["recommendation"].n) == (2, 2)
    assert (m.reason_counts["wrong kind"].x, m.reason_counts["wrong kind"].n) == (3, 3)
    assert m.minutes_open == 14.0 and m.comments_with == 28
    assert m.interval.seed == k.BOOTSTRAP_SEED and m.interval.low is not None


def test_each_minimum_makes_d_directional() -> None:
    props = _set(28, 5)  # 140 propositions, under 150
    m = _d(props, _review(props))
    assert m.status == sc.Status.directional and not m.clears
    assert m.reasons == ["140 propositions in D's denominator, under 150"]
    props = _set(27, 6)  # 27 comments reviewed, under 28
    m = _d(props, _review(props))
    assert m.status == sc.Status.directional and not m.clears
    assert m.reasons == ["27 comments reviewed, under 28"]
    props = {**_set(19, 8), **{f"z{i}": {} for i in range(9)}}  # 19 with any, under 20
    m = _d(props, _review(props))
    assert (m.d.n, m.comments_reviewed) == (152, 28)
    assert m.status == sc.Status.directional and not m.clears
    assert m.reasons == ["19 comments with a proposition or Missing mark, under 20"]
    m = _d(props, _review(props, missing=0) | {"z0": _missing_only("z0")})  # a Missing mark
    assert m.comments_with == 20 and m.status == sc.Status.measured


def _missing_only(cid: str) -> CommentReview:
    cr = CommentReview(done=True)
    cr.missing.append(MissingMark(id="m1", sentence=f"{cid}#s1", kind=C, at="t"))
    return cr


def test_incomplete_review_refused_with_comments_named() -> None:
    props = _set(28, 6)
    rv = _review(props)
    rv["c03"].done = False
    del rv["c07"].marks[prop_key("c07#s1", 2)]
    del rv["c09"]
    with pytest.raises(sc.IncompleteReview) as err:
        _d(props, rv)
    msg = str(err.value)
    assert "3 of 28 comments" in msg
    assert "c03: not marked done" in msg
    assert "c07: 1 propositions unmarked" in msg
    assert "c09: 6 propositions unmarked, not marked done" in msg


def test_run_agreement_hand_computed() -> None:
    run = {
        "a": {("a#s1", C): 2, ("a#s2", R): 1},
        "b": {("b#s1", C): 1},
    }
    other = {
        "a": {("a#s1", C): 1, ("a#s2", C): 1},  # min 1 on (s1, claim); kinds differ on s2
        "b": {("b#s1", C): 1, ("b#s2", R): 2},  # min 1
    }
    ra = sc.run_agreement("r1", run, "r2", other, ["a", "b"])
    assert (ra.matched, ra.n_run, ra.n_other) == (2, 4, 5)
    assert (ra.agreement.x, ra.agreement.n) == (4, 9)
