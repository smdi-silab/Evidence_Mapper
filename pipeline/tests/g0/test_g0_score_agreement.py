"""g0-unit task 7.1: A per unit on hand-made labels, with the expected F1 computed by hand.

- U1: AM-02 within kind (`pass1_agreement`).
- U2: Σ min(count_A, count_B) per (sentence, kind).
- U3 and U4: the (unit, kind) intersection; `both` is one positive of each kind.
- Pooled F1 over comments, and the long-letter breakdown.
"""

from fractions import Fraction

from evidence_mapper.annotate.models import (
    Kind,
    Locator,
    Occurrence,
    RecValue,
    ScopeField,
    ScopeValue,
)
from evidence_mapper.evaluation.g0.schemas import Label
from evidence_mapper.evaluation.g0.score import (
    CommentAgreement,
    breakdown,
    grid_agreement,
    labels_to_counts,
    pooled,
    u1_agreement,
)

C, R = Kind.claim, Kind.recommendation
DOC = "C-1"
PAGE = " ".join(f"t{k:02d}" for k in range(50))  # token k starts at 4k


def occ(oid: str, i: int, j: int, kind: Kind = C, doc: str = DOC) -> Occurrence:
    """An occurrence over tokens i..j-1 of PAGE."""
    rec = RecValue() if kind == R else None
    return Occurrence(
        occurrence_id=oid,
        comment_id=doc,
        annotator="x",
        kind=kind,
        spans=[Locator(doc_id=doc, page=1, start=4 * i, end=4 * j - 1)],
        normalized_statement="S.",
        scope={f: ScopeValue() for f in ScopeField},
        action=rec,
        target=rec,
        actor=rec,
        issue_primary="ISS-1",
        evidence_status="NO_EVIDENCE_IDENTIFIED",
        rubric_version="v1.1",
    )


def f1(r: object) -> Fraction:
    return Fraction(r.x, r.n)  # type: ignore[attr-defined]


def test_u1_matches_within_kind_only() -> None:
    """A: claims 0-10, 20-30 and a recommendation 30-40. B: claim 0-10 (same span), claim
    21-30 (Jaccard 9/10), and a *claim* over 30-40 (kind differs from A's recommendation).
    Within kind: 2 matches. F1 = 2·2 / (3 + 3) = 4/6."""
    a = [occ("a1", 0, 10), occ("a2", 20, 30), occ("a3", 30, 40, R)]
    b = [occ("b1", 0, 10), occ("b2", 21, 30), occ("b3", 30, 40)]
    got = u1_agreement(DOC, a, b, {(DOC, 1): PAGE})
    assert (got.matched, got.n_a, got.n_b) == (2, 3, 3)
    assert f1(pooled([got])) == Fraction(4, 6)


def test_u1_below_am02_threshold_is_no_match() -> None:
    """A 0-10 against B 6-16: overlap 4 tokens of 16 (Jaccard 0.25), neither contains the
    other: no match. F1 = 0 / 2."""
    got = u1_agreement(DOC, [occ("a", 0, 10)], [occ("b", 6, 16)], {(DOC, 1): PAGE})
    assert (got.matched, got.n_a, got.n_b) == (0, 1, 1)


def test_u2_min_count_rule() -> None:
    """s1 claim: A 2, B 1 -> 1. s1 rec: A 1, B 0 -> 0. s2 claim: A 1, B 3 -> 1.
    s3 rec: A 0, B 1 -> 0. matched 2, n_A 4, n_B 5: F1 = 4/9."""
    a = {("s1", C): 2, ("s1", R): 1, ("s2", C): 1}
    b = {("s1", C): 1, ("s2", C): 3, ("s3", R): 1}
    got = grid_agreement("c", a, b)
    assert (got.matched, got.n_a, got.n_b) == (2, 4, 5)
    assert f1(pooled([got])) == Fraction(4, 9)


def test_u3_u4_intersection_with_both() -> None:
    """A: s1 both, s2 claim, s3 none, s4 rec. B: s1 claim, s2 both, s3 rec, s4 none.
    A positives: (s1,C) (s1,R) (s2,C) (s4,R) = 4. B: (s1,C) (s2,C) (s2,R) (s3,R) = 4.
    Both have (s1,C) and (s2,C): matched 2, F1 = 4/8."""
    a = labels_to_counts(
        {"s1": Label.both, "s2": Label.claim, "s3": Label.none, "s4": Label.recommendation}
    )
    b = labels_to_counts(
        {"s1": Label.claim, "s2": Label.both, "s3": Label.recommendation, "s4": Label.none}
    )
    got = grid_agreement("c", a, b)
    assert (got.matched, got.n_a, got.n_b) == (2, 4, 4)
    assert f1(pooled([got])) == Fraction(1, 2)


def test_pooled_and_breakdown() -> None:
    """Pooled over comments, not averaged: (2·3 + 2·1 + 0) / (8 + 4 + 2) = 8/14. Long letter
    L: 6/8. Others: (2 + 0)/(4 + 2) = 2/6."""
    per = [
        CommentAgreement(comment_id="L", matched=3, n_a=4, n_b=4),
        CommentAgreement(comment_id="x", matched=1, n_a=2, n_b=2),
        CommentAgreement(comment_id="y", matched=0, n_a=1, n_b=1),
    ]
    assert f1(pooled(per)) == Fraction(8, 14)
    bd = breakdown(per, ["L"])
    assert f1(bd.long) == Fraction(6, 8)
    assert f1(bd.other) == Fraction(2, 6)


def test_comment_with_no_positives_counts_zero() -> None:
    got = grid_agreement("c", {}, {})
    assert (got.matched, got.n_a, got.n_b) == (0, 0, 0)
    assert pooled([got]).value is None
