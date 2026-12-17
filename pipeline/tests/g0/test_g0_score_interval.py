"""g0-unit task 7.2: the comment-clustered bootstrap (same seed, same interval; one stratum;
the degenerate case), the shuffle baseline and κ for U3 and U4."""

from evidence_mapper.annotate.models import Kind
from evidence_mapper.evaluation.g0.schemas import Label
from evidence_mapper.evaluation.g0.score import (
    CommentAgreement,
    comment_draws,
    f1_interval,
    label_kappa,
    labels_to_counts,
    pooled,
    shuffle_baseline,
)

C, R = Kind.claim, Kind.recommendation


def _per() -> list[CommentAgreement]:
    return [
        CommentAgreement(comment_id=f"c{i}", matched=m, n_a=na, n_b=nb)
        for i, (m, na, nb) in enumerate(
            [(3, 4, 4), (1, 2, 3), (0, 1, 1), (5, 6, 5), (2, 2, 2), (0, 0, 0), (4, 7, 6)]
        )
    ]


def test_same_seed_same_interval_and_other_seed_differs() -> None:
    per = _per()
    ids = [c.comment_id for c in per]
    one = f1_interval(per, comment_draws(ids, 2000, 7), 7)
    two = f1_interval(per, comment_draws(ids, 2000, 7), 7)
    other = f1_interval(per, comment_draws(ids, 2000, 8), 8)
    assert one == two
    assert (one.low, one.high) != (other.low, other.high)
    point = pooled(per).value
    assert one.low is not None and one.high is not None and point is not None
    assert one.low < point < one.high  # the comments really are resampled: one stratum
    assert not one.degenerate
    assert (one.b, one.seed) == (2000, 7)


def test_draws_resample_across_comments() -> None:
    """Each replicate holds as many draws as comments, and some comment is drawn twice."""
    ids = ["a", "b", "c", "d"]
    reps = comment_draws(ids, 50, 1)
    assert all(sum(r.values()) == 4 for r in reps)
    assert any(max(r.values()) > 1 for r in reps)


def test_degenerate_when_every_comment_has_the_same_ratio() -> None:
    """Perfect agreement everywhere: every replicate is 1.0; the interval is [1, 1] and it is
    flagged degenerate."""
    per = [CommentAgreement(comment_id=f"c{i}", matched=2, n_a=2, n_b=2) for i in range(5)]
    got = f1_interval(per, comment_draws([c.comment_id for c in per], 500, 3), 3)
    assert got.degenerate
    assert (got.low, got.high) == (1.0, 1.0)


def test_degenerate_when_no_positives() -> None:
    per = [CommentAgreement(comment_id="c", matched=0, n_a=0, n_b=0)]
    got = f1_interval(per, comment_draws(["c"], 100, 3), 3)
    assert got.degenerate
    assert (got.low, got.high) == (None, None)
    assert got.empty_replicates == 100


def test_shuffle_baseline_is_seeded_and_below_a_when_labels_line_up() -> None:
    units = {"c1": [f"s{i}" for i in range(10)], "c2": [f"t{i}" for i in range(8)]}
    a = {"c1": {("s0", C): 1, ("s3", R): 1, ("s7", C): 1}, "c2": {("t2", C): 1, ("t5", C): 1}}
    b = {cid: dict(v) for cid, v in a.items()}  # identical: A = 1.0
    one = shuffle_baseline(a, b, units, 300, 11)
    assert one == shuffle_baseline(a, b, units, 300, 11)
    assert one.mean_f1 is not None and one.a_minus_shuffle is not None
    assert 0 < one.mean_f1 < 1
    assert abs(one.a_minus_shuffle - (1 - one.mean_f1)) < 1e-12


def test_shuffle_baseline_one_unit_is_unchanged() -> None:
    """A comment with one grid unit can't be permuted: the baseline equals A."""
    units = {"c": ["s0"]}
    a = {"c": {("s0", C): 2}}
    b = {"c": {("s0", C): 1}}
    got = shuffle_baseline(a, b, units, 20, 1)
    assert got.mean_f1 == 2 * 1 / 3
    assert got.a_minus_shuffle == 0.0


def test_kappa_over_four_labels() -> None:
    """4 units: agree on s1 (claim) and s2 (none); differ on s3 and s4. p_o = 2/4.
    Marginals A: claim 2, none 1, both 1. B: claim 2, none 1, recommendation 1.
    p_e = (claim 2·2 + none 1·1 + rec 0·1 + both 1·0)/16 = 5/16.
    κ = (8/16 − 5/16)/(11/16) = 3/11."""
    a = {"c": {"s1": Label.claim, "s2": Label.none, "s3": Label.claim, "s4": Label.both}}
    b = {"c": {"s1": Label.claim, "s2": Label.none, "s3": Label.recommendation, "s4": Label.claim}}
    got = label_kappa(a, b, {"c": ["s1", "s2", "s3", "s4"]})
    assert got.n == 4
    assert (got.observed.x, got.observed.n) == (2, 4)
    assert got.kappa is not None and abs(got.kappa - 3 / 11) < 1e-12
    assert labels_to_counts(a["c"]) == {("s1", C): 1, ("s3", C): 1, ("s4", C): 1, ("s4", R): 1}
