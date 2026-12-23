"""G0b scoring: A, V and D (g0b design Decision 7; gate.md Metrics, Pass threshold and Minimum
counts; task 7.1).

Everything here works on IDs, counts and marks. No function reads or returns comment text or
statements.

- **A** (dev30, reader A against reader B): G0's U2 rule, `Σ min(count_A, count_B)` over
  (sentence, kind), pooled F1, the comment-clustered bootstrap (one stratum), the shuffle
  baseline and the -0313/-0338 breakdown, all from `evaluation/g0/score.py`.
- **V** (the scored `g0b` runs pooled): valid calls ÷ calls made less infrastructure errors,
  with the plain Wilson interval and the adjusted one at n_eff = the number of distinct calls.
- **D** (the lead's review of reader A on the anchor): (Disagree marks + Missing marks) ÷
  (reader A's propositions + Missing marks), pooled; its comment-clustered bootstrap
  interval (reported, not the bar); D by kind and by stratum; the Disagree/Missing split; the
  reason counts.

A proposition's kind is the kind reader A gave it; a Missing mark's kind is the lead's.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction

from pydantic import BaseModel

from evidence_mapper.annotate.models import Kind
from evidence_mapper.evaluation.g0 import score as g0s
from evidence_mapper.evaluation.g0.grid import CommentGrid
from evidence_mapper.evaluation.g0b import constants as k
from evidence_mapper.evaluation.g0b.constants import Mark
from evidence_mapper.evaluation.g0b.review import CommentReview, prop_key
from evidence_mapper.evaluation.uncertainty import wilson_p

Counts = g0s.Counts
Ratio = g0s.Ratio
Status = g0s.Status
STOP2_DEV30_MAX_FAILED = 2  # gate.md stop criterion 2: more than 2 dev30 comments
STOP2_ANCHOR_MAX_FAILED = 1  # more than 1 anchor comment


# --- A ---


class AgreementMetric(BaseModel):
    status: Status
    reasons: list[str]
    comments_in_set: int
    comments_scored: int
    failed_after_reread: dict[str, list[str]]  # reader -> comment IDs
    f1: Ratio
    matched: int
    n_a: int
    n_b: int
    interval: g0s.Interval
    breakdown: g0s.Breakdown
    shuffle: g0s.Shuffle
    per_comment: list[g0s.CommentAgreement]
    clears: bool


def agreement(
    comments: Sequence[str],
    a: Mapping[str, Counts],
    b: Mapping[str, Counts],
    grids: Mapping[str, CommentGrid],
    failed: Mapping[str, Sequence[str]],
    *,
    b_draws: int,
    seed: int,
    permutations: int,
    shuffle_seed: int,
) -> AgreementMetric:
    scored = [c for c in comments if c in a and c in b]
    per = [g0s.grid_agreement(c, a[c], b[c]) for c in scored]
    n_a, n_b = sum(c.n_a for c in per), sum(c.n_b for c in per)
    fails = {r: sorted(v) for r, v in failed.items() if v}
    reasons: list[str] = []
    status = Status.measured
    if any(len(v) > STOP2_DEV30_MAX_FAILED for v in fails.values()):
        status = Status.not_measured
        reasons.append(
            f"stop criterion 2: more than {STOP2_DEV30_MAX_FAILED} dev30 comments failed after "
            "a re-read"
        )
    else:
        if n_a + n_b < k.A_MIN_POSITIVES:
            status = Status.directional
            reasons.append(f"{n_a + n_b} positives, under {k.A_MIN_POSITIVES}")
        if len(scored) < k.A_COMMENTS or len(scored) < len(comments):
            status = Status.directional
            reasons.append(f"{len(scored)} of {len(comments)} comments read by both readers")
    shared = g0s.comment_draws(scored, b_draws, seed)
    interval = g0s.f1_interval(per, shared, seed)
    units = {c: [s.unit_id for s in grids[c].sentences] for c in scored}
    shuffle = g0s.shuffle_baseline(
        {c: a[c] for c in scored}, {c: b[c] for c in scored}, units, permutations, shuffle_seed
    )
    return AgreementMetric(
        status=status,
        reasons=reasons,
        comments_in_set=len(comments),
        comments_scored=len(scored),
        failed_after_reread=fails,
        f1=g0s.pooled(per),
        matched=sum(c.matched for c in per),
        n_a=n_a,
        n_b=n_b,
        interval=interval,
        breakdown=g0s.breakdown(per, [c for c in k.LONG_COMMENTS if c in comments]),
        shuffle=shuffle,
        per_comment=per,
        clears=status == Status.measured
        and interval.low is not None
        and interval.low >= k.A_LOWER_MIN,
    )


# --- V ---


@dataclass
class ValidityRun:
    run_id: str
    complete: bool
    valid: int
    denominator: int
    infrastructure_errors: int
    invalid_by: dict[str, int]
    call_ids: set[str] | None  # calls made, from the work outputs when present
    invalid_calls: set[str] | None


class WilsonInterval(BaseModel):
    n: float
    low: float | None
    high: float | None


class ValidityMetric(BaseModel):
    status: Status
    reasons: list[str]
    runs: list[str]
    complete_runs: int
    valid: Ratio
    infrastructure_errors: int
    invalid_by: dict[str, int]
    distinct_calls: int | None
    distinct_invalid_calls: int | None
    wilson: WilsonInterval | None
    wilson_adjusted: WilsonInterval | None  # n_eff = distinct calls
    clears: bool


def _wilson(p: float | None, n: float | None) -> WilsonInterval | None:
    if p is None or not n:
        return None
    iv = wilson_p(p, n)
    return WilsonInterval(n=n, low=iv[0] if iv else None, high=iv[1] if iv else None)


def validity(runs: Sequence[ValidityRun]) -> ValidityMetric:
    valid = sum(r.valid for r in runs)
    den = sum(r.denominator for r in runs)
    invalid_by: Counter[str] = Counter()
    for r in runs:
        invalid_by.update(r.invalid_by)
    known = all(r.call_ids is not None for r in runs) and bool(runs)
    distinct = len(set().union(*(r.call_ids or set() for r in runs))) if known else None
    bad = [r.invalid_calls for r in runs]
    distinct_bad = len(set().union(*bad)) if bad and all(x is not None for x in bad) else None
    complete = sum(r.complete for r in runs)
    reasons: list[str] = []
    if not runs:
        status = Status.not_measured
        reasons.append("no scored run (stop criterion 1, or not yet run)")
    else:
        status = Status.measured
        if den < k.V_MIN_CALLS:
            status = Status.directional
            reasons.append(f"{den} calls, under {k.V_MIN_CALLS}")
        if not complete:
            status = Status.directional
            reasons.append("no complete run: the calls don't cover all 30 dev30 comments")
    ratio = Ratio(x=valid, n=den)
    return ValidityMetric(
        status=status,
        reasons=reasons,
        runs=[r.run_id for r in runs],
        complete_runs=complete,
        valid=ratio,
        infrastructure_errors=sum(r.infrastructure_errors for r in runs),
        invalid_by=dict(sorted(invalid_by.items())),
        distinct_calls=distinct,
        distinct_invalid_calls=distinct_bad,
        wilson=_wilson(ratio.value, den),
        wilson_adjusted=_wilson(ratio.value, distinct),
        clears=status == Status.measured
        and den > 0
        and Fraction(valid, den) >= Fraction(str(k.V_MIN)),
    )


# --- D ---


class CommentD(BaseModel):
    comment_id: str
    stratum: str
    propositions: dict[str, int]  # kind -> reader A's propositions
    disagree: dict[str, int]  # kind (reader A's) -> Disagree marks
    missing: dict[str, int]  # kind (the lead's) -> Missing marks
    reasons: dict[str, int]  # reason (or "none given") -> Disagree marks
    seconds_open: float

    @property
    def x(self) -> int:
        return sum(self.disagree.values()) + sum(self.missing.values())

    @property
    def n(self) -> int:
        return sum(self.propositions.values()) + sum(self.missing.values())


class DInterval(BaseModel):
    low: float | None
    high: float | None
    b: int
    seed: int
    degenerate: bool
    empty_replicates: int


class DisagreeMetric(BaseModel):
    status: Status
    reasons: list[str]
    comments_in_anchor: int
    comments_reviewed: int
    failed_after_reread: list[str]
    strata: list[str]
    d: Ratio
    interval: DInterval
    by_kind: dict[str, Ratio]
    by_stratum: dict[str, Ratio]
    split: dict[str, Ratio]  # "disagree" and "missing", each over D's numerator
    reason_counts: dict[str, Ratio]  # each reason over the Disagree marks
    minutes_open: float
    per_comment: list[CommentD]
    clears: bool


NO_REASON = "none given"


def comment_d(
    comment_id: str,
    stratum: str,
    propositions: Mapping[str, Sequence[Kind]],
    review: CommentReview,
) -> CommentD:
    """One comment's counts. `propositions` maps each sentence to reader A's kinds, in list
    order (the review's keys are `<unit-id>/<index>`). Raises `ValueError` for an unmarked
    proposition."""
    props: Counter[str] = Counter()
    dis: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    for uid, kinds in propositions.items():
        for i, kind in enumerate(kinds):
            props[kind.value] += 1
            m = review.marks.get(prop_key(uid, i))
            if m is None:
                raise ValueError(f"{comment_id}: a proposition on {uid} has no mark")
            if m.mark == Mark.disagree:
                dis[kind.value] += 1
                reasons[m.reason.value if m.reason else NO_REASON] += 1
    missing = Counter(m.kind.value for m in review.missing)
    return CommentD(
        comment_id=comment_id,
        stratum=stratum,
        propositions=dict(props),
        disagree=dict(dis),
        missing=dict(missing),
        reasons=dict(reasons),
        seconds_open=review.seconds_open,
    )


def _sum_ratio(per: Sequence[CommentD]) -> Ratio:
    return Ratio(x=sum(c.x for c in per), n=sum(c.n for c in per))


def d_interval(per: Sequence[CommentD], b_draws: int, seed: int) -> DInterval:
    """Percentile interval of pooled D over comment resamples (one stratum)."""
    shared = g0s.comment_draws([c.comment_id for c in per], b_draws, seed)
    degenerate = len({Fraction(c.x, c.n) for c in per if c.n}) <= 1
    reps: list[float] = []
    empty = 0
    for count in shared:
        num = den = 0
        for c in per:
            m = count.get(c.comment_id, 0)
            num += m * c.x
            den += m * c.n
        if den:
            reps.append(num / den)
        else:
            empty += 1
    if not reps:
        return DInterval(
            low=None, high=None, b=b_draws, seed=seed, degenerate=True, empty_replicates=empty
        )
    reps.sort()
    lo = reps[int(math.floor(0.025 * (len(reps) - 1)))]
    hi = reps[int(math.ceil(0.975 * (len(reps) - 1)))]
    return DInterval(
        low=lo, high=hi, b=b_draws, seed=seed, degenerate=degenerate, empty_replicates=empty
    )


def disagree(
    anchor: Sequence[tuple[str, str]],  # (comment ID, stratum), the whole anchor
    propositions: Mapping[str, Mapping[str, Sequence[Kind]]],  # reviewed comments only
    reviews: Mapping[str, CommentReview],
    failed: Sequence[str],
    *,
    b_draws: int,
    seed: int,
) -> DisagreeMetric:
    failed_set = set(failed)
    per = [
        comment_d(cid, stratum, propositions.get(cid, {}), reviews.get(cid, CommentReview()))
        for cid, stratum in anchor
        if cid not in failed_set
    ]
    d = _sum_ratio(per)
    strata = sorted({c.stratum for c in per})
    reasons: list[str] = []
    status = Status.measured
    if len(failed_set) > STOP2_ANCHOR_MAX_FAILED:
        status = Status.not_measured
        reasons.append(
            f"stop criterion 2: more than {STOP2_ANCHOR_MAX_FAILED} anchor comment failed after "
            "a re-read"
        )
    else:
        if d.n < k.D_MIN_PROPOSITIONS:
            status = Status.directional
            reasons.append(f"{d.n} propositions in D's denominator, under {k.D_MIN_PROPOSITIONS}")
        if len(per) < k.D_MIN_COMMENTS:
            status = Status.directional
            reasons.append(f"{len(per)} anchor comments reviewed, under {k.D_MIN_COMMENTS}")
        all_strata = {s for _, s in anchor}
        if not all_strata <= set(strata) or len(all_strata) < 2:
            status = Status.directional
            reasons.append("both strata aren't present among the reviewed comments")
    kinds = [x.value for x in Kind]
    by_kind = {
        kind: Ratio(
            x=sum(c.disagree.get(kind, 0) + c.missing.get(kind, 0) for c in per),
            n=sum(c.propositions.get(kind, 0) + c.missing.get(kind, 0) for c in per),
        )
        for kind in kinds
    }
    by_stratum = {s: _sum_ratio([c for c in per if c.stratum == s]) for s in strata}
    n_dis = sum(sum(c.disagree.values()) for c in per)
    n_miss = sum(sum(c.missing.values()) for c in per)
    reason_total: Counter[str] = Counter()
    for c in per:
        reason_total.update(c.reasons)
    names = [r.value for r in k.Reason] + [NO_REASON]
    return DisagreeMetric(
        status=status,
        reasons=reasons,
        comments_in_anchor=len(anchor),
        comments_reviewed=len(per),
        failed_after_reread=sorted(failed_set),
        strata=strata,
        d=d,
        interval=d_interval(per, b_draws, seed),
        by_kind=by_kind,
        by_stratum=by_stratum,
        split={"disagree": Ratio(x=n_dis, n=d.x), "missing": Ratio(x=n_miss, n=d.x)},
        reason_counts={r: Ratio(x=reason_total.get(r, 0), n=n_dis) for r in names},
        minutes_open=round(sum(c.seconds_open for c in per) / 60, 1),
        per_comment=per,
        clears=status == Status.measured
        and d.n > 0
        and Fraction(d.x, d.n) <= Fraction(str(k.D_MAX)),
    )


# --- the scorecard (task 7.2) ---


class Scorecard(BaseModel):
    version: str = "v1"
    created_at: str
    code_commit: str | None
    worktree_clean: bool
    dev30_set_id: str
    anchor_set_id: str
    inputs: dict[str, str]  # role -> SHA-256
    labels_files: dict[str, list[str]]  # "<set>/<reader>" -> SHA-256s of the labels used
    reader_models: dict[str, list[str]]  # "<set>/<reader>" -> model IDs
    run_manifests: dict[str, str]  # run ID -> SHA-256
    thresholds: dict[str, str]
    seeds: dict[str, int]
    agreement: AgreementMetric
    validity: ValidityMetric
    disagree: DisagreeMetric
    passes: bool  # gate.md Decision rule: A, V and D all clear; GO or STOP is in results.md
