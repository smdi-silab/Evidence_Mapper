"""Spec 006 T6 and T9: agreement (FR-4, FR-8; AC-7, AC-8)."""

import itertools
import math
import random
from fractions import Fraction

import pytest

from evidence_mapper.annotate.agreement import (
    Ratio,
    cohen_kappa,
    f1_status,
    kappa_status,
    pass1_agreement,
    pass3_agreement,
)
from evidence_mapper.annotate.match import hungarian_max
from evidence_mapper.annotate.models import (
    Kind,
    Locator,
    Occurrence,
    PairLabel,
    PairLabelRecord,
    PairSource,
    RecValue,
    ScopeField,
    ScopeValue,
)

DOC = "C-1"
PAGE = " ".join(f"t{k:02d}" for k in range(50))  # token k starts at 4k


def sp(i: int, j: int) -> list[Locator]:
    """Tokens i..j-1 of PAGE."""
    return [Locator(doc_id=DOC, page=1, start=4 * i, end=4 * j - 1)]


def occ(
    oid: str,
    span: tuple[int, int],
    *,
    who: str,
    kind: Kind = Kind.claim,
    evidence: str = "NO_EVIDENCE_IDENTIFIED",
    issue: str = "ISS-1",
) -> Occurrence:
    rec = RecValue() if kind == Kind.recommendation else None
    return Occurrence(
        occurrence_id=oid,
        comment_id=DOC,
        annotator=who,
        kind=kind,
        spans=sp(*span),
        normalized_statement="S.",
        scope={f: ScopeValue() for f in ScopeField},
        action=rec,
        target=rec,
        actor=rec,
        issue_primary=issue,
        evidence_status=evidence,
        rubric_version="v0.1",
    )


def test_ac7_pass1_hand_worked() -> None:
    """Hand-worked case (spans in tokens of PAGE):

    - exact match: A1 = B1 = [0, 10); Jaccard 1.
    - containment: A2 = [10, 20), B2 = [12, 16): Jaccard 4/10 < 0.5, contained, 4/10 >= 30%.
    - merge: B3 = [20, 30) over A3 = [20, 25) and A4 = [25, 30) (Jaccard 0.5 each).
    - split: A5 = [30, 40) with B4 = [30, 35) and B5 = [35, 40).
    - only A: A6 = [42, 46).

    |A| = 6, |B| = 5, matched 4 (A1-B1, A2-B2, B3 with A3 or A4, A5 with B4 or B5).
    Span F1 = 2·4 / 11 = 8/11. Only A: A6 and one of A3/A4 (2); only B: one of B4/B5 (1).
    Kinds: A2 is a recommendation, B2 a claim, so kind agreement is 3/4. Per kind: claims
    5 and 5 with 3 matched (B2 has no claim partner), F1 6/10; recommendations 1 and 0, F1 0/1.
    Evidence on matched pairs: (I, I), (N, N), (U, N), (N, N): agreement 3/4. Rows (A):
    I 1/4, N 2/4, U 1/4; columns (B): I 1/4, N 3/4. p_e = 1/16 + 6/16 = 7/16,
    κ = (12/16 − 7/16) / (9/16) = 5/9. Primary issue: A1 and B1 differ, so 3/4.
    """
    a = [
        occ("A1", (0, 10), who="a", evidence="EVIDENCE_INCLUDED", issue="ISS-2"),
        occ("A2", (10, 20), who="a", kind=Kind.recommendation),
        occ("A3", (20, 25), who="a", evidence="EVIDENCE_UNCLEAR"),
        occ("A4", (25, 30), who="a", evidence="EVIDENCE_UNCLEAR"),
        occ("A5", (30, 40), who="a"),
        occ("A6", (42, 46), who="a"),
    ]
    b = [
        occ("B1", (0, 10), who="b", evidence="EVIDENCE_INCLUDED"),
        occ("B2", (12, 16), who="b"),
        occ("B3", (20, 30), who="b"),
        occ("B4", (30, 35), who="b"),
        occ("B5", (35, 40), who="b"),
    ]
    r = pass1_agreement(a, b, {DOC: {(DOC, 1): PAGE}}, annotator_a="a", annotator_b="b")
    assert (r.overall.n_a, r.overall.n_b, r.overall.matched) == (6, 5, 4)
    assert (r.overall.f1.x, r.overall.f1.n) == (8, 11)
    claims, recs = r.per_kind[Kind.claim], r.per_kind[Kind.recommendation]
    assert (claims.f1.x, claims.f1.n) == (6, 10)
    assert (recs.f1.x, recs.f1.n) == (0, 1)
    pairs = {(m.a, m.b) for m in r.matches}
    assert {("A1", "B1"), ("A2", "B2")} <= pairs
    assert next(m for m in r.matches if m.a == "A2").containment is True
    assert len(r.only_a) == 2 and ("C-1", "A6") in r.only_a
    assert len(r.only_b) == 1
    assert [(m.one, sorted(m.many)) for m in r.merges] == [("B3", ["A3", "A4"])]
    assert [(m.one, sorted(m.many)) for m in r.splits] == [("A5", ["B4", "B5"])]
    assert (r.kind_agreement.x, r.kind_agreement.n) == (3, 4)
    assert (r.evidence_status.observed.x, r.evidence_status.observed.n) == (3, 4)
    assert r.evidence_status.kappa == pytest.approx(float(Fraction(5, 9)))
    assert (r.issue_agreement.x, r.issue_agreement.n) == (3, 4)


def test_no_match_below_thresholds() -> None:
    """Jaccard 3/7 < 0.5 and neither contains the other: not a candidate."""
    a = [occ("A", (0, 5), who="a")]
    b = [occ("B", (2, 7), who="b")]
    r = pass1_agreement(a, b, {DOC: {(DOC, 1): PAGE}}, annotator_a="a", annotator_b="b")
    assert r.overall.matched == 0


def test_containment_below_30_percent_is_not_a_candidate() -> None:
    a = [occ("A", (0, 10), who="a")]
    b = [occ("B", (0, 2), who="b")]  # 2/10 = 20%
    r = pass1_agreement(a, b, {DOC: {(DOC, 1): PAGE}}, annotator_a="a", annotator_b="b")
    assert r.overall.matched == 0


def test_hungarian_matches_brute_force() -> None:
    rng = random.Random(7)
    for _ in range(200):
        rows, cols = rng.randint(1, 5), rng.randint(1, 5)
        w = [[rng.choice([0.0, rng.random()]) for _ in range(cols)] for _ in range(rows)]
        got = hungarian_max(w)
        assert len({i for i, _ in got}) == len(got) == len({j for _, j in got})
        best = 0.0
        if rows <= cols:
            for perm in itertools.permutations(range(cols), rows):
                best = max(best, sum(w[i][perm[i]] for i in range(rows)))
        else:
            for perm in itertools.permutations(range(rows), cols):
                best = max(best, sum(w[perm[j]][j] for j in range(cols)))
        assert sum(w[i][j] for i, j in got) == pytest.approx(best)


def test_kappa_undefined_with_one_category() -> None:
    k = cohen_kappa([("x", "x")] * 3, ["x", "y"])
    assert k.kappa is None and k.observed.x == 3


def _labels(who: str, labels: list[str]) -> list[PairLabelRecord]:
    out = []
    for i, label in enumerate(labels):
        extra: dict[str, str] = {}
        if label == "INDETERMINATE":
            extra["indeterminate_reason"] = "ambiguous_term"
        out.append(
            PairLabelRecord(
                pair_id=f"p{i}",
                a=f"g{i}",
                b=f"g{i + 1}",
                kind=Kind.claim,
                label=label,
                annotator=who,
                pair_source=PairSource.within_issue,
                rubric_version="v0.1",
                **extra,
            )
        )
    return out


A10 = [
    "EQUIVALENT",
    "EQUIVALENT",
    "DIRECT_CONFLICT",
    "DIRECT_CONFLICT",
    "PARTIAL_OR_QUALIFIED_CONFLICT",
    "RELATED_COMPATIBLE",
    "RELATED_COMPATIBLE",
    "UNRELATED",
    "UNRELATED",
    "INDETERMINATE",
]
B10 = [
    "EQUIVALENT",
    "RELATED_COMPATIBLE",
    "DIRECT_CONFLICT",
    "PARTIAL_OR_QUALIFIED_CONFLICT",
    "PARTIAL_OR_QUALIFIED_CONFLICT",
    "RELATED_COMPATIBLE",
    "UNRELATED",
    "UNRELATED",
    "UNRELATED",
    "INDETERMINATE",
]


def test_ac8_kappa_hand_worked() -> None:
    """Six labels: agreement 7/10. Marginals A: EQ 2, DC 2, PQ 1, RC 2, UN 2, IN 1;
    B: EQ 1, DC 1, PQ 2, RC 2, UN 3, IN 1. p_e = (2+2+2+4+6+1)/100 = 17/100,
    κ = (70 − 17)/83 = 53/83.
    Collapsed: only pair 7 (compatible vs other) disagrees: 9/10. Marginals A: compatible 4,
    conflict 3, other 3; B: compatible 3, conflict 3, other 4. p_e = (12+9+12)/100 = 33/100,
    κ = (90 − 33)/67 = 57/67. Pairs touch groups g0..g10: 11 distinct.
    """
    r = pass3_agreement(_labels("a", A10), _labels("b", B10), annotator_a="a", annotator_b="b")
    assert (r.six.observed.x, r.six.observed.n) == (7, 10)
    assert r.six.expected == pytest.approx(0.17)
    assert r.six.kappa == pytest.approx(53 / 83)
    assert (r.collapsed.observed.x, r.collapsed.observed.n) == (9, 10)
    assert r.collapsed.kappa == pytest.approx(57 / 67)
    assert r.pairs == 10 and r.distinct_groups == 11
    six_idx = {x.value: i for i, x in enumerate(PairLabel)}
    assert r.six.confusion[six_idx["RELATED_COMPATIBLE"]][six_idx["UNRELATED"]] == 1
    assert sum(map(sum, r.six.confusion)) == 10


def test_ac8_se_hand_worked() -> None:
    """2x2, n = 10: (yes, yes) 4, (yes, no) 1, (no, yes) 1, (no, no) 4. p_o = .8, p_e = .5,
    κ = .6. FCE 1969: first term 2 × .4 × (1 − 1 × .4)² = .288; second (1 − .6)² × (.1 × 1² +
    .1 × 1²) = .032; third (.6 − .5 × .4)² = .16. Var = (.288 + .032 − .16) / (10 × .25) =
    .064, SE = √.064."""
    pairs = [("y", "y")] * 4 + [("y", "n"), ("n", "y")] + [("n", "n")] * 4
    k = cohen_kappa(pairs, ["y", "n"])
    assert k.kappa == pytest.approx(0.6)
    assert k.se == pytest.approx(math.sqrt(0.064))
    assert k.ci_low == pytest.approx(0.6 - 1.959963984540054 * math.sqrt(0.064))


def test_ac8_perfect_kappa_is_one() -> None:
    r = pass3_agreement(_labels("a", A10), _labels("b", A10), annotator_a="a", annotator_b="b")
    assert r.six.kappa == pytest.approx(1.0) and r.collapsed.kappa == pytest.approx(1.0)
    assert r.six.se == pytest.approx(0.0)


def test_ac8_under_50_pairs_check_only() -> None:
    r = pass3_agreement(_labels("a", A10), _labels("b", A10), annotator_a="a", annotator_b="b")
    assert kappa_status(r.six) == "check only"
    many_a, many_b = _labels("a", A10 * 5), _labels("b", A10 * 5)
    big = pass3_agreement(many_a, many_b, annotator_a="a", annotator_b="b")
    assert big.pairs == 50 and kappa_status(big.six) == "at or above"
    low = pass3_agreement(many_a, _labels("b", B10 * 5), annotator_a="a", annotator_b="b")
    assert kappa_status(low.six) == "at or above"  # 53/83 ≈ 0.64
    assert f1_status(Ratio(x=6, n=10)) == "below" and f1_status(Ratio(x=0, n=0)) == "check only"
