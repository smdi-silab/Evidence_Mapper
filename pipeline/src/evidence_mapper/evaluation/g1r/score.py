"""G1r scoring: D and run agreement (g1r-qwen-review design Decision 5; gate.md Metrics, Pass
threshold and Minimum counts).

Everything here works on IDs, counts and marks. No function reads or returns comment text or
statements.

- **D** (the lead's review of the model's run 1): (Disagree marks + Missing marks) ÷ (the
  model's propositions + Missing marks), pooled over the comments, through G0b's `comment_d`
  with one stratum ("short") and G0b's `d_interval` (comment-clustered bootstrap, reported,
  not the bar). Also D by kind, the Disagree/Missing split, the Missing rate and the reason
  counts. A proposition's kind is the model's; a Missing mark's kind is the lead's.
- **Run agreement** (reported only): G0's `Σ min` over (sentence, kind) of run 1 against
  another run, as 2 × matched ÷ (both runs' propositions).

D needs a complete review: every comment done and every proposition marked.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from fractions import Fraction

from pydantic import BaseModel

from evidence_mapper.annotate.models import Kind
from evidence_mapper.evaluation.g0 import score as g0s
from evidence_mapper.evaluation.g0b import score as g0b_s
from evidence_mapper.evaluation.g0b.review import CommentReview, ReaderLabels, prop_key
from evidence_mapper.evaluation.g1r import constants as k

Counts = g0s.Counts
Ratio = g0s.Ratio
Status = g0s.Status
CommentD = g0b_s.CommentD
DInterval = g0b_s.DInterval
STRATUM = "short"  # one stratum: every comment
NO_REASON = g0b_s.NO_REASON


class IncompleteReview(ValueError):
    """The review isn't complete. The message names each comment and what is left."""


# --- D ---


class DisagreeMetric(BaseModel):
    status: Status
    reasons: list[str]
    comments_in_set: int
    comments_reviewed: int  # done, with every proposition marked
    comments_with: int  # with at least one proposition or Missing mark
    d: Ratio
    interval: DInterval
    by_kind: dict[str, Ratio]
    split: dict[str, Ratio]  # "disagree" and "missing", each over D's numerator
    missing_rate: Ratio  # Missing marks over D's denominator
    reason_counts: dict[str, Ratio]  # each reason over the Disagree marks
    minutes_open: float
    per_comment: list[CommentD]
    clears: bool


def left_to_do(
    comment_ids: Sequence[str],
    propositions: Mapping[str, Mapping[str, Sequence[Kind]]],
    reviews: Mapping[str, CommentReview],
) -> list[str]:
    """Each comment not yet complete, with what is left (IDs and counts only)."""
    out = []
    for cid in comment_ids:
        cr = reviews.get(cid, CommentReview())
        unmarked = sum(
            1
            for uid, kinds in propositions.get(cid, {}).items()
            for i in range(len(kinds))
            if prop_key(uid, i) not in cr.marks
        )
        if unmarked or not cr.done:
            what = [f"{unmarked} propositions unmarked"] if unmarked else []
            what += [] if cr.done else ["not marked done"]
            out.append(f"{cid}: {', '.join(what)}")
    return out


def disagree(
    comment_ids: Sequence[str],
    propositions: Mapping[str, Mapping[str, Sequence[Kind]]],
    reviews: Mapping[str, CommentReview],
    *,
    b_draws: int,
    seed: int,
) -> DisagreeMetric:
    """D over the comments. Raises `IncompleteReview` naming every comment not complete."""
    left = left_to_do(comment_ids, propositions, reviews)
    if left:
        raise IncompleteReview(
            f"Refused: the review isn't complete ({len(left)} of {len(comment_ids)} comments):\n  "
            + "\n  ".join(left)
        )
    per = [
        g0b_s.comment_d(cid, STRATUM, propositions.get(cid, {}), reviews[cid])
        for cid in comment_ids
    ]
    d = Ratio(x=sum(c.x for c in per), n=sum(c.n for c in per))
    with_any = sum(1 for c in per if c.n)
    reasons: list[str] = []
    status = Status.measured
    if d.n < k.D_MIN_PROPOSITIONS:
        status = Status.directional
        reasons.append(f"{d.n} propositions in D's denominator, under {k.D_MIN_PROPOSITIONS}")
    if len(per) < k.D_MIN_COMMENTS_REVIEWED:
        status = Status.directional
        reasons.append(f"{len(per)} comments reviewed, under {k.D_MIN_COMMENTS_REVIEWED}")
    if with_any < k.D_MIN_COMMENTS_WITH:
        status = Status.directional
        reasons.append(
            f"{with_any} comments with a proposition or Missing mark, under {k.D_MIN_COMMENTS_WITH}"
        )
    kinds = [x.value for x in Kind]
    by_kind = {
        kind: Ratio(
            x=sum(c.disagree.get(kind, 0) + c.missing.get(kind, 0) for c in per),
            n=sum(c.propositions.get(kind, 0) + c.missing.get(kind, 0) for c in per),
        )
        for kind in kinds
    }
    n_dis = sum(sum(c.disagree.values()) for c in per)
    n_miss = sum(sum(c.missing.values()) for c in per)
    reason_total: Counter[str] = Counter()
    for c in per:
        reason_total.update(c.reasons)
    names = [*k.REASONS, NO_REASON]
    return DisagreeMetric(
        status=status,
        reasons=reasons,
        comments_in_set=len(comment_ids),
        comments_reviewed=len(per),
        comments_with=with_any,
        d=d,
        interval=g0b_s.d_interval(per, b_draws, seed),
        by_kind=by_kind,
        split={"disagree": Ratio(x=n_dis, n=d.x), "missing": Ratio(x=n_miss, n=d.x)},
        missing_rate=Ratio(x=n_miss, n=d.n),
        reason_counts={r: Ratio(x=reason_total.get(r, 0), n=n_dis) for r in names},
        minutes_open=round(sum(c.seconds_open for c in per) / 60, 1),
        per_comment=per,
        clears=status == Status.measured
        and d.n > 0
        and Fraction(d.x, d.n) <= Fraction(str(k.D_MAX)),
    )


def kinds_by_sentence(labels: ReaderLabels) -> dict[str, dict[str, list[Kind]]]:
    """comment -> sentence -> the model's kinds in list order (the review's keys)."""
    return {
        c: {u: [p.kind for p in ps] for u, ps in units.items()}
        for c, units in labels.propositions.items()
    }


# --- run agreement ---


class RunAgreement(BaseModel):
    run_id: str
    other_run_id: str
    matched: int  # Σ min over (sentence, kind)
    n_run: int
    n_other: int
    agreement: Ratio  # 2 × matched over n_run + n_other


def counts(labels: ReaderLabels) -> dict[str, Counts]:
    """comment -> (sentence, kind) -> propositions."""
    out: dict[str, Counts] = {}
    for c in labels.files:
        got: Counts = {}
        for uid, ps in labels.propositions.get(c, {}).items():
            for p in ps:
                got[(uid, p.kind)] = got.get((uid, p.kind), 0) + 1
        out[c] = got
    return out


def run_agreement(
    run_id: str,
    run: Mapping[str, Counts],
    other_id: str,
    other: Mapping[str, Counts],
    comment_ids: Sequence[str],
) -> RunAgreement:
    per = [g0s.grid_agreement(c, run.get(c, {}), other.get(c, {})) for c in comment_ids]
    matched = sum(c.matched for c in per)
    n_a, n_b = sum(c.n_a for c in per), sum(c.n_b for c in per)
    return RunAgreement(
        run_id=run_id,
        other_run_id=other_id,
        matched=matched,
        n_run=n_a,
        n_other=n_b,
        agreement=Ratio(x=2 * matched, n=n_a + n_b),
    )


# --- the scorecard (task 5.3) ---


class Scorecard(BaseModel):
    version: str = "v1"
    created_at: str
    code_commit: str | None
    worktree_clean: bool
    set_id: str
    run_id: str
    comment_ids: list[str]
    inputs: dict[str, str]  # role -> SHA-256
    thresholds: dict[str, str]
    seeds: dict[str, int]
    disagree: DisagreeMetric
    run_agreement: list[RunAgreement]
    passes: bool  # gate.md Decision rule: D clears; GO or STOP is recorded in results.md
