"""G0 scoring arithmetic: A, its interval, the shuffle baseline, κ, G and R1 to R3 (g0-unit
design Decision 6; gate.md Metrics; tasks 7.1 to 7.3).

Everything here works on IDs, offsets and counts. No function reads or returns comment text,
apart from `u1_agreement`, which passes page texts through to AM-02's token matching in
memory (as `pass1_agreement` always has).

**A, per unit (gate.md Metrics, Definitions).** Per comment: matched, n_A and n_B.
- U1: AM-02 within kind, through `pass1_agreement` (matched = the within-kind matches summed
  over the two kinds; n = occurrences).
- U2: for each (sentence, kind), matched = min(count_A, count_B); n = propositions.
- U3 and U4: the (unit, kind) positives both readers have; a `both` label is one positive of
  each kind. With counts of 1 this is the U2 rule, so one function serves U2 to U4.
- Pooled F1 = 2·Σmatched / Σ(n_A + n_B) over the comments, with the long-letter breakdown.

**Interval.** A comment-clustered bootstrap: the comments are resampled with replacement
(gate.md: "resample the 30 comments with replacement"), so they form **one** stratum of
`draws()`. Each replicate recomputes the pooled ratio; the interval is the 2.5th and 97.5th
percentiles, as in `uncertainty.bootstrap`. The same draws serve every unit. **Degenerate**
when every comment with positives has the same 2·matched/n (every replicate then equals the
point value), or when no comment has positives.

**Shuffle baseline (U2 to U4).** Within each comment, reader B's per-unit label vectors
(its counts per kind) are permuted across the comment's grid units, A's are kept, and the
pooled F1 is recomputed; the mean over the permutations is reported.

**G.** The lead's U2 propositions become (sentence, kind) counts. For U3 a sentence has a
kind if the lead listed at least one proposition of that kind in it; for U4 a passage has a
kind if any of its sentences does. Each is compared with each reader by the unit's A rule.

**R1 to R3.** An adjudicated occurrence's main spans (`spans`, not restatements) are mapped
to task offsets. It **crosses** if they overlap more than one grid unit, and it is
**assigned** to the unit holding most of its characters (ties: the earlier unit).
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction

from pydantic import BaseModel, computed_field

from evidence_mapper.annotate.agreement import cohen_kappa, pass1_agreement
from evidence_mapper.annotate.models import Kind, Locator, Occurrence
from evidence_mapper.annotate.tasks import TaskRecord
from evidence_mapper.evaluation.g0.grid import CommentGrid
from evidence_mapper.evaluation.g0.schemas import Label
from evidence_mapper.evaluation.g0.tasks import Unit
from evidence_mapper.evaluation.uncertainty import draws

Counts = dict[tuple[str, Kind], int]  # (grid unit ID, kind) -> count
ONE_STRATUM = "comments"


class Ratio(BaseModel):
    x: int
    n: int

    @computed_field  # type: ignore[prop-decorator]
    @property
    def value(self) -> float | None:
        return self.x / self.n if self.n else None


class CommentAgreement(BaseModel):
    comment_id: str
    matched: int
    n_a: int
    n_b: int


# --- 7.1 agreement ---


def grid_agreement(comment_id: str, a: Counts, b: Counts) -> CommentAgreement:
    """U2 to U4: Σ min(count_A, count_B) over (unit, kind)."""
    return CommentAgreement(
        comment_id=comment_id,
        matched=sum(min(n, b.get(k, 0)) for k, n in a.items()),
        n_a=sum(a.values()),
        n_b=sum(b.values()),
    )


def u1_agreement(
    comment_id: str,
    a: list[Occurrence],
    b: list[Occurrence],
    pages: dict[tuple[str, int], str],
) -> CommentAgreement:
    """U1: AM-02 within kind (`pass1_agreement`'s per-kind matches) for one comment."""
    if any(o.comment_id != comment_id for o in [*a, *b]):
        raise ValueError(f"occurrences of another comment passed for {comment_id}")
    res = pass1_agreement(a, b, {comment_id: pages}, annotator_a="a", annotator_b="b")
    return CommentAgreement(
        comment_id=comment_id,
        matched=sum(k.matched for k in res.per_kind.values()),
        n_a=len(a),
        n_b=len(b),
    )


def pooled(per: Sequence[CommentAgreement]) -> Ratio:
    """F1 = 2·Σmatched / Σ(n_A + n_B)."""
    return Ratio(x=2 * sum(c.matched for c in per), n=sum(c.n_a + c.n_b for c in per))


class Breakdown(BaseModel):
    long_letters: list[str]
    long: Ratio
    other: Ratio


def breakdown(per: Sequence[CommentAgreement], long_letters: Sequence[str]) -> Breakdown:
    long = set(long_letters)
    return Breakdown(
        long_letters=sorted(long),
        long=pooled([c for c in per if c.comment_id in long]),
        other=pooled([c for c in per if c.comment_id not in long]),
    )


# --- 7.2 interval, shuffle baseline, κ ---


class Interval(BaseModel):
    low: float | None
    high: float | None
    b: int
    seed: int
    degenerate: bool
    empty_replicates: int  # replicates with no positives at all (skipped)


def comment_draws(comments: Sequence[str], b: int, seed: int) -> list[dict[str, int]]:
    """B resamples of the comments, with replacement, all in one stratum."""
    return draws(list(comments), {c: ONE_STRATUM for c in comments}, b, seed)


def f1_interval(
    per: Sequence[CommentAgreement], shared: list[dict[str, int]], seed: int
) -> Interval:
    """Percentile interval of the pooled F1 over shared comment draws."""
    ratios = {Fraction(2 * c.matched, c.n_a + c.n_b) for c in per if c.n_a + c.n_b}
    degenerate = len(ratios) <= 1
    reps: list[float] = []
    empty = 0
    for count in shared:
        num = den = 0
        for c in per:
            m = count.get(c.comment_id, 0)
            if m:
                num += m * 2 * c.matched
                den += m * (c.n_a + c.n_b)
        if den:
            reps.append(num / den)
        else:
            empty += 1
    if not reps:
        return Interval(
            low=None, high=None, b=len(shared), seed=seed, degenerate=True, empty_replicates=empty
        )
    reps.sort()
    lo = reps[int(math.floor(0.025 * (len(reps) - 1)))]
    hi = reps[int(math.ceil(0.975 * (len(reps) - 1)))]
    return Interval(
        low=lo, high=hi, b=len(shared), seed=seed, degenerate=degenerate, empty_replicates=empty
    )


class Shuffle(BaseModel):
    permutations: int
    seed: int
    mean_f1: float | None
    a_minus_shuffle: float | None


def shuffle_baseline(
    a: Mapping[str, Counts],
    b: Mapping[str, Counts],
    grid_units: Mapping[str, Sequence[str]],
    permutations: int,
    seed: int,
) -> Shuffle:
    """Reader B's per-unit vectors permuted across each comment's grid units; mean pooled F1.
    `grid_units` lists every unit of each scored comment, positive or not."""
    rng = random.Random(seed)
    comments = sorted(grid_units)
    vectors: dict[str, list[dict[Kind, int]]] = {}
    for cid in comments:
        by_unit: dict[str, dict[Kind, int]] = defaultdict(dict)
        for (uid, kind), n in b.get(cid, {}).items():
            by_unit[uid][kind] = n
        vectors[cid] = [by_unit.get(u, {}) for u in grid_units[cid]]
    observed = pooled([grid_agreement(c, a.get(c, {}), b.get(c, {})) for c in comments])
    total: list[float] = []
    for _ in range(permutations):
        per = []
        for cid in comments:
            vec = list(vectors[cid])
            rng.shuffle(vec)
            permuted: Counts = {
                (u, k): n for u, v in zip(grid_units[cid], vec, strict=True) for k, n in v.items()
            }
            per.append(grid_agreement(cid, a.get(cid, {}), permuted))
        v = pooled(per).value
        if v is not None:
            total.append(v)
    mean = sum(total) / len(total) if total else None
    return Shuffle(
        permutations=permutations,
        seed=seed,
        mean_f1=mean,
        a_minus_shuffle=(observed.value - mean)
        if observed.value is not None and mean is not None
        else None,
    )


class KappaResult(BaseModel):
    n: int
    observed: Ratio
    expected: float | None
    kappa: float | None
    categories: list[str]
    confusion: list[list[int]]


def label_kappa(
    a: Mapping[str, Mapping[str, Label]],
    b: Mapping[str, Mapping[str, Label]],
    grid_units: Mapping[str, Sequence[str]],
) -> KappaResult:
    """Cohen's κ over every grid unit's label (none, claim, recommendation, both), U3 and U4.
    A unit a reader left out counts as none (import refuses incomplete U3 and U4 reads)."""
    pairs = [
        (a[c].get(u, Label.none).value, b[c].get(u, Label.none).value)
        for c in sorted(grid_units)
        for u in grid_units[c]
    ]
    k = cohen_kappa(pairs, [x.value for x in Label])
    return KappaResult(
        n=k.n,
        observed=Ratio(x=k.observed.x, n=k.observed.n),
        expected=k.expected,
        kappa=k.kappa,
        categories=k.categories,
        confusion=k.confusion,
    )


def labels_to_counts(labels: Mapping[str, Label]) -> Counts:
    return {(u, k): 1 for u, lab in labels.items() for k in lab.kinds()}


# --- 7.3 G: the lead's U2 labels and their projection ---


def lead_counts(propositions: Sequence[tuple[str, Kind]]) -> Counts:
    """The lead's U2 propositions, as (sentence, kind) -> count."""
    out: Counts = {}
    for sid, kind in propositions:
        out[(sid, kind)] = out.get((sid, kind), 0) + 1
    return out


def project(u2: Counts, grid: CommentGrid, unit: Unit) -> Counts:
    """U2 counts onto U2 (unchanged), U3 (a sentence has a kind if it holds one) or U4 (a
    passage has a kind if any of its sentences holds one)."""
    if unit == Unit.u2:
        return dict(u2)
    if unit == Unit.u3:
        return {(sid, k): 1 for (sid, k), n in u2.items() if n > 0}
    if unit == Unit.u4:
        index = {s.unit_id: i for i, s in enumerate(grid.sentences)}
        passage_of: dict[int, str] = {}
        for p in grid.passages:
            for i in range(p.first_sentence, p.last_sentence + 1):
                passage_of[i] = p.unit_id
        return {(passage_of[index[sid]], k): 1 for (sid, k), n in u2.items() if n > 0}
    raise ValueError("U1 has no projection")


class Gap(BaseModel):
    """gate.md G for one unit: lead against each reader, and A–B, on the anchor comments."""

    comments: list[str]
    lead_positives: int
    lead_a: Ratio
    lead_b: Ratio
    lead_mean: float | None
    a_b: Ratio
    gap_target: float | None  # a_b − 0.10
    clears: bool | None


GAP_MARGIN = 0.10


def anchor_gap(
    lead: Mapping[str, Counts],
    a: Mapping[str, Counts],
    b: Mapping[str, Counts],
    comments: Sequence[str],
) -> Gap:
    """All three already on the unit's grid (lead projected). Point estimates, no interval."""
    cs = sorted(comments)
    la = pooled([grid_agreement(c, lead.get(c, {}), a.get(c, {})) for c in cs])
    lb = pooled([grid_agreement(c, lead.get(c, {}), b.get(c, {})) for c in cs])
    ab = pooled([grid_agreement(c, a.get(c, {}), b.get(c, {})) for c in cs])
    mean = (la.value + lb.value) / 2 if la.value is not None and lb.value is not None else None
    target = ab.value - GAP_MARGIN if ab.value is not None else None
    return Gap(
        comments=cs,
        lead_positives=sum(sum(lead.get(c, {}).values()) for c in cs),
        lead_a=la,
        lead_b=lb,
        lead_mean=mean,
        a_b=ab,
        gap_target=target,
        clears=None if mean is None or target is None else mean >= target - 1e-12,
    )


# --- 7.3 R1 to R3: resolution lost ---


def task_ranges(record: TaskRecord, span: Sequence[Locator]) -> list[tuple[int, int]] | None:
    """A span's page locators as task offsets; None if any locator is on no task segment."""
    out = []
    for loc in span:
        seg = next(
            (s for s in record.segments if (s.doc_id, s.page) == (loc.doc_id, loc.page)), None
        )
        if seg is None or seg.task_start + loc.end > seg.task_end:
            return None
        out.append((seg.task_start + loc.start, seg.task_start + loc.end))
    return out


def grid_spans(grid: CommentGrid, unit: Unit) -> list[tuple[str, int, int]]:
    if unit in (Unit.u2, Unit.u3):
        return [(s.unit_id, s.start, s.end) for s in grid.sentences]
    if unit == Unit.u4:
        return [(p.unit_id, p.start, p.end) for p in grid.passages]
    raise ValueError("U1 has no grid")


class Placement(BaseModel):
    touched: list[str]  # grid units its spans overlap, in grid order
    assigned: str | None  # the unit holding most of its characters


def place(ranges: Sequence[tuple[int, int]], units: Sequence[tuple[str, int, int]]) -> Placement:
    chars: dict[str, int] = {}
    for uid, us, ue in units:
        n = sum(max(0, min(e, ue) - max(s, us)) for s, e in ranges)
        if n > 0:
            chars[uid] = n
    touched = [u for u, _, _ in units if u in chars]
    assigned = max(touched, key=lambda u: (chars[u], -touched.index(u))) if touched else None
    return Placement(touched=touched, assigned=assigned)


class Resolution(BaseModel):
    unit: Unit
    occurrences: int
    unmapped: int  # a locator on no task segment
    unplaced: int  # mapped, but overlapping no grid unit
    r1_crowded: Ratio  # units with ≥ 2 assigned ÷ units with ≥ 1
    r2_mixed: Ratio  # units with both kinds assigned ÷ units with ≥ 1
    r3_crossing: Ratio  # occurrences touching > 1 unit ÷ all occurrences


def resolution(
    occurrences: Sequence[Occurrence],
    records: Mapping[str, TaskRecord],
    grids: Mapping[str, CommentGrid],
    unit: Unit,
) -> Resolution:
    by_unit: dict[str, list[Kind]] = defaultdict(list)
    crossing = unmapped = unplaced = 0
    for o in occurrences:
        ranges = task_ranges(records[o.comment_id], o.spans)
        if ranges is None:
            unmapped += 1
            continue
        pl = place(ranges, grid_spans(grids[o.comment_id], unit))
        if pl.assigned is None:
            unplaced += 1
            continue
        crossing += len(pl.touched) > 1
        by_unit[pl.assigned].append(o.kind)
    held = len(by_unit)
    return Resolution(
        unit=unit,
        occurrences=len(occurrences),
        unmapped=unmapped,
        unplaced=unplaced,
        r1_crowded=Ratio(x=sum(1 for ks in by_unit.values() if len(ks) >= 2), n=held),
        r2_mixed=Ratio(x=sum(1 for ks in by_unit.values() if len(set(ks)) == 2), n=held),
        r3_crossing=Ratio(x=crossing, n=len(occurrences)),
    )


# --- 7.4 the scorecard ---

A_LOWER_MIN = 0.70  # gate.md Pass threshold: lower bound of the 95% interval
V_MIN = Fraction(99, 100)  # ≥ 99% observed, all runs pooled
A_MIN_POSITIVES = 100  # gate.md Minimum counts: Opus + Sonnet positive units
V_MIN_CALLS = 150
G_MIN_LEAD_POSITIVES = 30
G_MIN_COMMENTS = 8
STOP2_MAX_FAILED = 2  # stop criterion 2: more than 2 failed comments, after a re-read


class Status(StrEnum):
    measured = "MEASURED"
    directional = "DIRECTIONAL"  # below a minimum count or floor: can't qualify a unit
    not_measured = "NOT_MEASURED"


class AgreementMetric(BaseModel):
    unit: Unit
    status: Status
    reasons: list[str]
    comments_in_set: int
    comments_scored: int
    failed_after_reread: dict[str, list[str]]  # reader -> comment IDs
    f1: Ratio
    matched: int
    n_a: int
    n_b: int
    interval: Interval | None
    breakdown: Breakdown
    shuffle: Shuffle | None  # U2 to U4
    kappa: KappaResult | None  # U3 and U4
    per_comment: list[CommentAgreement]
    clears: bool


class ValidityMetric(BaseModel):
    unit: Unit
    status: Status
    reasons: list[str]
    runs: list[str]
    complete_runs: int
    valid: Ratio
    infrastructure_errors: int
    invalid_by: dict[str, int]
    distinct_invalid_calls: int | None  # over the runs, from the work outputs when present
    clears: bool


class GapMetric(BaseModel):
    unit: Unit
    status: Status
    reasons: list[str]
    from_unit: Unit  # U1 uses U2's gap (gate.md Pass threshold)
    gap: Gap | None
    clears: bool


class UnitResult(BaseModel):
    unit: Unit
    a: bool
    v: bool
    g: bool
    clears: bool


class AnchorSummary(BaseModel):
    comments: list[str]
    replacements: int
    stopped: bool
    minutes_open: float


class Scorecard(BaseModel):
    version: str = "v1"
    set_id: str
    created_at: str
    code_commit: str | None
    worktree_clean: bool
    inputs: dict[str, str]  # role -> SHA-256
    labels_files: dict[str, list[str]]  # "<unit>/<reader>" -> SHA-256s of the labels used
    run_manifests: dict[str, str]  # run ID -> SHA-256
    reader_models: dict[str, list[str]]  # "<unit>/<reader>" -> model IDs
    thresholds: dict[str, str]
    seeds: dict[str, int]
    anchor: AnchorSummary
    agreement: list[AgreementMetric]
    validity: list[ValidityMetric]
    gap: list[GapMetric]
    resolution: list[Resolution]  # reported only
    resolution_note: str | None
    units: list[UnitResult]
    finest_clearing_unit: Unit | None  # gate.md Decision rule, applied mechanically


@dataclass
class ValidityRun:
    run_id: str
    complete: bool
    valid: int
    denominator: int
    infrastructure_errors: int
    invalid_by: dict[str, int]
    invalid_calls: set[str] | None  # call IDs, when the work outputs are present


@dataclass
class ScoreInputs:
    """Everything `build_scorecard` needs, loaded and checked by `g0 score`."""

    set_id: str
    comments: list[str]
    grids: dict[str, CommentGrid]
    grid_reads: dict[Unit, dict[str, dict[str, Counts]]]  # U2-U4: unit -> reader -> comment
    labels: dict[Unit, dict[str, dict[str, dict[str, Label]]]]  # U3, U4 labels for κ
    u1: dict[str, dict[str, list[Occurrence]]]  # reader -> comment -> occurrences
    pages: dict[str, dict[tuple[str, int], str]]  # U1 only, in memory
    failed_after_reread: dict[Unit, dict[str, list[str]]]
    lead_anchor: list[str]
    lead_propositions: dict[str, list[tuple[str, Kind]]]
    lead_stopped: bool
    lead_minutes: float
    replacements: int
    runs: dict[Unit, list[ValidityRun]]
    adjudicated: list[Occurrence] | None
    records: dict[str, TaskRecord]
    long_letters: list[str]
    b: int
    seed: int
    permutations: int
    shuffle_seed: int


def _agreement(
    x: ScoreInputs, unit: Unit, shared: list[dict[str, int]]
) -> tuple[AgreementMetric, dict[str, dict[str, Counts]]]:
    failed = {r: sorted(v) for r, v in x.failed_after_reread.get(unit, {}).items() if v}
    reasons: list[str] = []
    if unit == Unit.u1:
        a, b = x.u1.get("a", {}), x.u1.get("b", {})
        scored = [c for c in x.comments if c in a and c in b]
        per = [u1_agreement(c, a[c], b[c], x.pages[c]) for c in scored]
        counts: dict[str, dict[str, Counts]] = {}
    else:
        counts = x.grid_reads[unit]
        a, b = counts.get("a", {}), counts.get("b", {})
        scored = [c for c in x.comments if c in a and c in b]
        per = [grid_agreement(c, a[c], b[c]) for c in scored]
    f1 = pooled(per)
    n_a, n_b = sum(c.n_a for c in per), sum(c.n_b for c in per)
    status = Status.measured
    if any(len(v) > STOP2_MAX_FAILED for v in failed.values()):
        status = Status.not_measured
        reasons.append(
            f"stop criterion 2: more than {STOP2_MAX_FAILED} comments failed after a re-read"
        )
    else:
        if n_a + n_b < A_MIN_POSITIVES:
            status = Status.directional
            reasons.append(f"{n_a + n_b} positive units, under {A_MIN_POSITIVES}")
        if len(scored) < len(x.comments):
            status = Status.directional
            reasons.append(f"{len(scored)} of {len(x.comments)} comments read by both readers")
    units_of = (
        {c: [u for u, _, _ in grid_spans(x.grids[c], unit)] for c in scored}
        if (unit != Unit.u1)
        else {}
    )
    shuffle = (
        shuffle_baseline(
            {c: a[c] for c in scored},
            {c: b[c] for c in scored},
            units_of,
            x.permutations,
            x.shuffle_seed,
        )
        if unit != Unit.u1
        else None
    )
    kappa = None
    if unit in (Unit.u3, Unit.u4):
        la, lb = x.labels[unit].get("a", {}), x.labels[unit].get("b", {})
        kappa = label_kappa({c: la[c] for c in scored}, {c: lb[c] for c in scored}, units_of)
    interval = f1_interval(per, shared, x.seed)
    clears = status == Status.measured and interval.low is not None and interval.low >= A_LOWER_MIN
    return (
        AgreementMetric(
            unit=unit,
            status=status,
            reasons=reasons,
            comments_in_set=len(x.comments),
            comments_scored=len(scored),
            failed_after_reread=failed,
            f1=f1,
            matched=sum(c.matched for c in per),
            n_a=n_a,
            n_b=n_b,
            interval=interval,
            breakdown=breakdown(per, [c for c in x.long_letters if c in x.comments]),
            shuffle=shuffle,
            kappa=kappa,
            per_comment=per,
            clears=clears,
        ),
        counts,
    )


def _validity(unit: Unit, runs: list[ValidityRun]) -> ValidityMetric:
    valid = sum(r.valid for r in runs)
    den = sum(r.denominator for r in runs)
    invalid_by: dict[str, int] = defaultdict(int)
    for r in runs:
        for k, n in r.invalid_by.items():
            invalid_by[k] += n
    calls = [r.invalid_calls for r in runs]
    distinct = len(set().union(*calls)) if calls and all(c is not None for c in calls) else None
    complete = sum(r.complete for r in runs)
    reasons: list[str] = []
    if not runs:
        status = Status.not_measured
        reasons.append("no scored run (stop criterion 1, or not yet run)")
    else:
        status = Status.measured
        if den < V_MIN_CALLS:
            status = Status.directional
            reasons.append(f"{den} calls, under {V_MIN_CALLS}")
        if not complete:
            status = Status.directional
            reasons.append("no complete run: the calls don't cover every comment")
    return ValidityMetric(
        unit=unit,
        status=status,
        reasons=reasons,
        runs=[r.run_id for r in runs],
        complete_runs=complete,
        valid=Ratio(x=valid, n=den),
        infrastructure_errors=sum(r.infrastructure_errors for r in runs),
        invalid_by=dict(sorted(invalid_by.items())),
        distinct_invalid_calls=distinct,
        clears=status == Status.measured and Fraction(valid, den) >= V_MIN,
    )


def _gap(x: ScoreInputs, unit: Unit, counts: dict[str, dict[str, Counts]]) -> GapMetric:
    if x.lead_stopped:
        return GapMetric(
            unit=unit,
            status=Status.not_measured,
            reasons=["the anchor stopped (stop criterion 3)"],
            from_unit=unit,
            gap=None,
            clears=False,
        )
    a, b = counts.get("a", {}), counts.get("b", {})
    cs = [c for c in x.lead_anchor if c in a and c in b]
    lead = {c: project(lead_counts(x.lead_propositions.get(c, [])), x.grids[c], unit) for c in cs}
    gap = anchor_gap(lead, a, b, cs)
    reasons = []
    status = Status.measured
    if gap.lead_positives < G_MIN_LEAD_POSITIVES:
        status = Status.directional
        reasons.append(f"{gap.lead_positives} lead positives, under {G_MIN_LEAD_POSITIVES}")
    if len(cs) < max(G_MIN_COMMENTS, len(x.lead_anchor)):
        status = Status.directional
        reasons.append(
            f"{len(cs)} of {len(x.lead_anchor)} anchor comments scored (floor {G_MIN_COMMENTS})"
        )
    return GapMetric(
        unit=unit,
        status=status,
        reasons=reasons,
        from_unit=unit,
        gap=gap,
        clears=status == Status.measured and bool(gap.clears),
    )


def build_scorecard(
    x: ScoreInputs,
    *,
    created_at: str,
    code_commit: str | None,
    worktree_clean: bool,
    inputs: dict[str, str],
    labels_files: dict[str, list[str]],
    run_manifests: dict[str, str],
    reader_models: dict[str, list[str]],
) -> Scorecard:
    shared = comment_draws(x.comments, x.b, x.seed)
    agreement: list[AgreementMetric] = []
    gaps: dict[Unit, GapMetric] = {}
    for unit in Unit:
        metric, counts = _agreement(x, unit, shared)
        agreement.append(metric)
        if unit != Unit.u1:
            gaps[unit] = _gap(x, unit, counts)
    gaps[Unit.u1] = gaps[Unit.u2].model_copy(update={"unit": Unit.u1})
    validity = [_validity(u, x.runs.get(u, [])) for u in Unit]
    results = [
        UnitResult(
            unit=u,
            a=agreement[i].clears,
            v=validity[i].clears,
            g=gaps[u].clears,
            clears=agreement[i].clears and validity[i].clears and gaps[u].clears,
        )
        for i, u in enumerate(Unit)
    ]
    resolution_rows: list[Resolution] = []
    note = None
    if x.adjudicated is None:
        note = "no adjudicated pass 1 set for this set: R1 to R3 not measured"
    else:
        resolution_rows = [
            resolution(x.adjudicated, x.records, x.grids, u) for u in (Unit.u2, Unit.u3, Unit.u4)
        ]
    return Scorecard(
        set_id=x.set_id,
        created_at=created_at,
        code_commit=code_commit,
        worktree_clean=worktree_clean,
        inputs=inputs,
        labels_files=labels_files,
        run_manifests=run_manifests,
        reader_models=reader_models,
        thresholds={
            "a_lower_bound_min": str(A_LOWER_MIN),
            "v_min": "0.99",
            "g_margin": str(GAP_MARGIN),
            "a_min_positives": str(A_MIN_POSITIVES),
            "v_min_calls": str(V_MIN_CALLS),
            "g_min_lead_positives": str(G_MIN_LEAD_POSITIVES),
            "g_min_comments": str(G_MIN_COMMENTS),
            "stop2_max_failed": str(STOP2_MAX_FAILED),
        },
        seeds={
            "bootstrap_b": x.b,
            "bootstrap_seed": x.seed,
            "shuffle_permutations": x.permutations,
            "shuffle_seed": x.shuffle_seed,
        },
        anchor=AnchorSummary(
            comments=list(x.lead_anchor),
            replacements=x.replacements,
            stopped=x.lead_stopped,
            minutes_open=round(x.lead_minutes, 1),
        ),
        agreement=agreement,
        validity=validity,
        gap=[gaps[u] for u in Unit],
        resolution=resolution_rows,
        resolution_note=note,
        units=results,
        finest_clearing_unit=next((r.unit for r in results if r.clears), None),
    )
