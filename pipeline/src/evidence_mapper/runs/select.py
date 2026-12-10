"""The FR-13 selection rules R0 to R7 and the budget-limited rule (spec 007 plan, approved
2026-12-08). Claude Code applies them mechanically; nobody chooses from output.

Each rule takes **options** (one per model, prompt version, threshold, M or K) summarized as
`OptionScores`: the deciding metric, guard metrics, eligibility floors and the evidence units
behind the deciding metric. Stage score reports carry these summaries under
`scores.selection.<rule>` (gitignored); `run select` reads them, applies the rule, appends a
record to the committed `data/manifests/runs/selections.json` (rule, options, run IDs,
choice, whether it was data-driven, evidence counts, interpretation notes, report hash) and
writes the numbers to a gitignored selection report.

R0 as implemented:

- δ is 3 points when the deciding metric's raw denominator is ≥ 200, 5 points when it is 30
  to 199. With two options, the smaller denominator sets δ. Points are percentage points of
  the metric's value (a rate or an F1 in [0, 1]).
- A challenger beats the incumbent when its deciding value is higher by at least δ, no
  margin guard is worse by more than δ (each guard's δ from its own denominator), no
  "no rise" guard rises, no "no drop" guard drops, every floor holds, and, for extraction
  rules, its deciding value without the long letters is not lower. Equality is a tie, and
  ties go to the incumbent.
- Enough evidence: denominator ≥ 30; units from ≥ 10 distinct comments (≥ 5 distinct gold
  groups for group-based metrics); no unit holds more than 50% of the denominator. Checked
  on the incumbent's and the challenger's deciding metric; if either fails, the incumbent
  stays and the record says "not data-driven".
- R4 and R5 say "take the best F1". With R0 applied, the best grid point (ties to the higher
  τ) replaces the default only if it beats the default as above. Recorded in each record.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from evidence_mapper.models.prices import runs_manifest_dir

SELECTIONS_FILE = "selections.json"
EPS = 1e-9

UnitKind = Literal["comment", "group"]
GuardKind = Literal["margin", "no_rise", "no_drop"]
Outcome = Literal[
    "incumbent_kept",
    "challenger_won",
    "not_data_driven",
    "eligibility_not_met",
    "budget_limited",
    "smallest_within_margin",
]


class Metric(BaseModel):
    """A metric value with its raw denominator and the units behind the denominator."""

    value: float | None
    n: int
    units: dict[str, int] = Field(default_factory=dict, description="unit ID -> items in n")
    unit_kind: UnitKind = "comment"


class Guard(BaseModel):
    value: float
    n: int = 0
    kind: GuardKind = "margin"


class OptionScores(BaseModel):
    name: str
    run_ids: list[str] = []
    deciding: Metric
    guards: dict[str, Guard] = {}
    floors: dict[str, tuple[float, float]] = Field(
        default_factory=dict, description="name -> (value, minimum)"
    )
    without_long_letters: float | None = None
    cost_usd: Decimal | None = None
    format_only: bool = False  # R2 thin-evidence path: a format-only revision
    schema_validity: float | None = None


# R0


def margin(n: int) -> float:
    """δ in [0, 1] units: 0.03 for n ≥ 200, else 0.05."""
    return 0.03 if n >= 200 else 0.05


class Evidence(BaseModel):
    enough: bool
    n: int
    distinct_units: int
    max_share: float
    unit_kind: UnitKind
    reason: str | None = None


def evidence(metric: Metric) -> Evidence:
    distinct = len(metric.units)
    share = max(metric.units.values()) / metric.n if metric.units and metric.n else 1.0
    need_units = 10 if metric.unit_kind == "comment" else 5
    reasons = []
    if metric.n < 30:
        reasons.append(f"denominator {metric.n} < 30")
    if distinct < need_units:
        reasons.append(f"{distinct} distinct {metric.unit_kind}s < {need_units}")
    if share > 0.5:
        reasons.append(f"one {metric.unit_kind} holds {share:.0%} of the denominator")
    return Evidence(
        enough=not reasons,
        n=metric.n,
        distinct_units=distinct,
        max_share=round(share, 4),
        unit_kind=metric.unit_kind,
        reason="; ".join(reasons) or None,
    )


def floors_hold(option: OptionScores) -> bool:
    return all(value + EPS >= minimum for value, minimum in option.floors.values())


class Comparison(BaseModel):
    beats: bool
    reasons: list[str]


def compare(
    challenger: OptionScores, incumbent: OptionScores, *, long_letter_check: bool = False
) -> Comparison:
    """Does the challenger beat the incumbent under R0? Reasons name each failed condition."""
    reasons: list[str] = []
    c, i = challenger.deciding.value, incumbent.deciding.value
    if c is None or i is None:
        return Comparison(beats=False, reasons=["deciding metric missing"])
    delta = margin(min(challenger.deciding.n, incumbent.deciding.n))
    if c - i + EPS < delta:
        reasons.append(f"gain below margin {delta:.2f}")
    for name, g in challenger.guards.items():
        base = incumbent.guards.get(name)
        if base is None:
            reasons.append(f"guard {name} missing on incumbent")
            continue
        if g.kind == "margin" and g.value + margin(min(g.n, base.n)) + EPS < base.value:
            reasons.append(f"guard {name} worse by more than the margin")
        elif g.kind == "no_rise" and g.value > base.value + EPS:
            reasons.append(f"guard {name} rose")
        elif g.kind == "no_drop" and g.value + EPS < base.value:
            reasons.append(f"guard {name} dropped")
    if not floors_hold(challenger):
        reasons.append("eligibility floor not met")
    if long_letter_check:
        cw, iw = challenger.without_long_letters, incumbent.without_long_letters
        if cw is None or iw is None or cw + EPS < iw:
            reasons.append("long-letter check failed")
    return Comparison(beats=not reasons, reasons=reasons)


# Records


class OptionRef(BaseModel):
    name: str
    run_ids: list[str]


class Selection(BaseModel):
    """One applied rule. Committed: no scores, only evidence counts and the outcome."""

    selection_id: str
    rule: str
    subject: str
    recorded_at: str
    options: list[OptionRef]
    incumbent: str
    choice: str
    outcome: Outcome
    data_driven: bool
    evidence: list[Evidence] = []
    notes: list[str] = []
    report_sha256: str | None = None


class Decision(BaseModel):
    """A rule's result before it is recorded."""

    rule: str
    subject: str
    options: list[OptionScores]
    incumbent: str
    choice: str
    outcome: Outcome
    data_driven: bool
    evidence: list[Evidence] = []
    notes: list[str] = []
    steps: list[dict[str, object]] = []  # the numbers, for the gitignored report only


def _challenge(
    rule: str,
    subject: str,
    options: list[OptionScores],
    incumbent: OptionScores,
    challengers: list[OptionScores],
    *,
    long_letter_check: bool,
    notes: list[str],
) -> Decision:
    """Each challenger in turn against the current incumbent, under R0."""
    steps: list[dict[str, object]] = []
    evid: list[Evidence] = [evidence(incumbent.deciding)]
    current = incumbent
    data_driven = evid[0].enough
    for ch in challengers:
        ev = evidence(ch.deciding)
        evid.append(ev)
        if not (ev.enough and evidence(current.deciding).enough):
            data_driven = False
            steps.append({"challenger": ch.name, "incumbent": current.name, "result": "thin"})
            continue
        cmp = compare(ch, current, long_letter_check=long_letter_check)
        steps.append(
            {
                "challenger": ch.name,
                "incumbent": current.name,
                "challenger_value": ch.deciding.value,
                "incumbent_value": current.deciding.value,
                "beats": cmp.beats,
                "reasons": cmp.reasons,
            }
        )
        if cmp.beats:
            current = ch
    if not data_driven and current.name == incumbent.name:
        outcome: Outcome = "not_data_driven"
    else:
        outcome = "challenger_won" if current.name != incumbent.name else "incumbent_kept"
    return Decision(
        rule=rule,
        subject=subject,
        options=options,
        incumbent=incumbent.name,
        choice=current.name,
        outcome=outcome,
        data_driven=data_driven,
        evidence=evid,
        notes=notes,
        steps=steps,
    )


# R1. Model


def r1_model(options: list[OptionScores]) -> Decision:
    """Options carry floors `schema_validity` (≥ 0.99) and `exact_spans` (≥ 0.95), cost,
    recall as the deciding metric, precision as a margin guard and recall without the long
    letters."""
    eligible = sorted((o for o in options if floors_hold(o)), key=lambda o: (o.cost_usd, o.name))
    if not eligible:
        best = max(options, key=lambda o: (o.schema_validity or 0.0, o.name))
        return Decision(
            rule="R1",
            subject="model",
            options=options,
            incumbent=best.name,
            choice=best.name,
            outcome="eligibility_not_met",
            data_driven=False,
            notes=["no model met eligibility: highest schema validity chosen"],
        )
    return _challenge(
        "R1",
        "model",
        options,
        eligible[0],
        eligible[1:],
        long_letter_check=True,
        notes=["incumbent: the cheapest eligible model; challengers in order of cost"],
    )


# R2. Prompt iteration

R2_MAX_VERSION = 4


def r2_keep(
    prompt: str, incumbent: OptionScores, challenger: OptionScores, *, extraction: bool
) -> Decision:
    """Keep a revision under R0; with thin evidence, keep a format-only revision that raises
    schema validity by ≥ 1 point (and passes every floor)."""
    notes = ["R0 margins; long-letter check" if extraction else "R0 margins"]
    d = _challenge(
        "R2",
        prompt,
        [incumbent, challenger],
        incumbent,
        [challenger],
        long_letter_check=extraction,
        notes=notes,
    )
    if d.data_driven:
        return d
    iv, cv = incumbent.schema_validity, challenger.schema_validity
    if (
        challenger.format_only
        and iv is not None
        and cv is not None
        and cv - iv + EPS >= 0.01
        and floors_hold(challenger)
    ):
        return d.model_copy(
            update={
                "choice": challenger.name,
                "outcome": "challenger_won",
                "notes": [*notes, "thin evidence: format-only revision kept on schema validity"],
            }
        )
    return d


def r2_may_revise(next_version: int, kept_history: list[bool]) -> tuple[bool, str]:
    """Whether revision `next_version` (2 to 4) may be written. `kept_history` is the keep
    result of each earlier revision, in order."""
    if next_version > R2_MAX_VERSION:
        return False, f"budget of revisions used (v{R2_MAX_VERSION})"
    if len(kept_history) >= 2 and not kept_history[-1] and not kept_history[-2]:
        return False, "two revisions in a row not kept"
    return True, "allowed"


# R3. Variant A cue lexicon

R3_V1 = (
    "should",
    "must",
    "urge",
    "request",
    "oppose",
    "support",
    "recommend",
    "encourage",
    "ask",
    "need to",
    "require",
)


class CueStats(BaseModel):
    """For one token over dev30 sentences: gold recommendation spans it appears in, and its
    precision as a recommendation cue over the sentences it appears in."""

    rec_spans: int
    sentences: int
    precision: float


def r3_lexicon_v2(v1: tuple[str, ...], stats: dict[str, CueStats]) -> tuple[list[str], list[str]]:
    """The one tuning round: (added, removed). Adds single tokens in ≥ 5 gold
    recommendation spans with precision ≥ 0.6; removes v1 cues with precision < 0.3 over
    ≥ 10 sentences."""
    added = sorted(
        t
        for t, s in stats.items()
        if " " not in t and t not in v1 and s.rec_spans >= 5 and s.precision + EPS >= 0.6
    )
    removed = sorted(
        t for t in v1 if t in stats and stats[t].sentences >= 10 and stats[t].precision < 0.3
    )
    return added, removed


def r3_keep(v1: OptionScores, v2: OptionScores) -> Decision:
    """Deciding: kind accuracy on matched occurrences; guard: extraction recall (margin)."""
    return _challenge(
        "R3",
        "variant A lexicon",
        [v1, v2],
        v1,
        [v2],
        long_letter_check=False,
        notes=["deciding kind accuracy; guard extraction recall"],
    )


# R4, R5. Variant A thresholds


def _best_then_challenge(
    rule: str, subject: str, options: list[OptionScores], default: str, values: dict[str, float]
) -> Decision:
    """Best deciding value (ties to the higher threshold), then R0 against the default."""
    incumbent = next(o for o in options if o.name == default)
    scored = [o for o in options if o.deciding.value is not None]
    notes = [
        "R4/R5 'take the best' read with R0: the best grid point (ties to the higher "
        "threshold) replaces the default only if it beats it by the margin",
    ]
    if not scored:
        d = _challenge(rule, subject, options, incumbent, [], long_letter_check=False, notes=notes)
        return d.model_copy(
            update={
                "outcome": "not_data_driven",
                "data_driven": False,
                "notes": [*notes, "no grid point has a value: the default stands"],
            }
        )
    best = max(scored, key=lambda o: (o.deciding.value, values[o.name]))
    if best.name == incumbent.name:
        d = _challenge(rule, subject, options, incumbent, [], long_letter_check=False, notes=notes)
        return d.model_copy(
            update={"outcome": "incumbent_kept" if d.data_driven else "not_data_driven"}
        )
    return _challenge(
        rule, subject, options, incumbent, [best], long_letter_check=False, notes=notes
    )


R4_GRID = (0.70, 0.75, 0.80, 0.85, 0.90, 0.95)
R4_DEFAULT = 0.85


def r4_tau_eq(options: list[OptionScores]) -> Decision:
    """Options named by τ ('0.85'); deciding canonical pairwise F1 on gold occurrences, units
    gold groups."""
    values = {o.name: float(o.name) for o in options}
    _check_grid(values, R4_GRID, "R4")
    return _best_then_challenge("R4", "variant A tau_eq", options, _fmt(R4_DEFAULT), values)


R5_DEFAULT = 0.70


def r5_grid(tau_eq: float) -> tuple[float, ...]:
    out, t = [], 0.50
    while t <= tau_eq - 0.05 + EPS:
        out.append(round(t, 2))
        t += 0.05
    return tuple(out)


def r5_tau_r(options: list[OptionScores], tau_eq: float) -> Decision:
    """Options named by τ_r; deciding `RELATED_COMPATIBLE` F1 on the 400 labeled pairs."""
    values = {o.name: float(o.name) for o in options}
    _check_grid(values, r5_grid(tau_eq), "R5")
    default = _fmt(R5_DEFAULT)
    if default not in values:
        raise SelectionError(f"R5's default {default} isn't in the grid for tau_eq {tau_eq}")
    return _best_then_challenge("R5", "variant A tau_r", options, default, values)


# R6, R7. Smallest setting within 5 points of the largest


def _smallest_within(
    rule: str,
    subject: str,
    options: list[OptionScores],
    grid: tuple[int, ...],
    default: int,
    within: float = 0.05,
) -> Decision:
    values = {o.name: int(o.name) for o in options}
    _check_grid(values, grid, rule)
    by_value = {values[o.name]: o for o in options}
    top = by_value[max(grid)]
    evid = [evidence(top.deciding)]
    notes = [
        f"smallest setting whose value is within {within:.2f} of the largest; "
        f"default {default} if not data-driven"
    ]
    if not evid[0].enough or top.deciding.value is None:
        return Decision(
            rule=rule,
            subject=subject,
            options=options,
            incumbent=str(default),
            choice=str(default),
            outcome="not_data_driven",
            data_driven=False,
            evidence=evid,
            notes=notes,
        )
    target = top.deciding.value - within
    chosen = next(
        v
        for v in sorted(grid)
        if by_value[v].deciding.value is not None and by_value[v].deciding.value + EPS >= target
    )
    return Decision(
        rule=rule,
        subject=subject,
        options=options,
        incumbent=str(default),
        choice=str(chosen),
        outcome="smallest_within_margin",
        data_driven=True,
        evidence=evid,
        notes=notes,
        steps=[{"setting": v, "value": by_value[v].deciding.value} for v in sorted(grid)],
    )


R6_GRID = (5, 10, 20)
R6_DEFAULT = 10
R7_GRID = (5, 10, 20, 50)
R7_DEFAULT = 20


def r6_m(options: list[OptionScores]) -> Decision:
    """Deciding: share of gold within-issue equivalent pairs that are candidates; units groups."""
    return _smallest_within("R6", "C candidate pairs M", options, R6_GRID, R6_DEFAULT)


def r7_k(options: list[OptionScores]) -> Decision:
    """Deciding: weighted dev Recall@K; evidence counts raw relevant labeled pairs."""
    return _smallest_within("R7", "retrieval K", options, R7_GRID, R7_DEFAULT)


# Budget-limited


def budget_limited(rule: str, subject: str, incumbent: str, reason: str) -> Decision:
    """A run that doesn't fit its phase allocation isn't made; the incumbent stays."""
    return Decision(
        rule=rule,
        subject=subject,
        options=[],
        incumbent=incumbent,
        choice=incumbent,
        outcome="budget_limited",
        data_driven=False,
        notes=[f"budget-limited: {reason}"],
    )


# Helpers, recording


class SelectionError(Exception):
    pass


def _fmt(value: float) -> str:
    return f"{value:.2f}"


def _check_grid(values: dict[str, float] | dict[str, int], grid: tuple, rule: str) -> None:
    got = sorted(values.values())
    if got != sorted(grid):
        raise SelectionError(f"{rule} needs exactly the grid {list(grid)}; got {got}")


def selections_path(data_dir: Path) -> Path:
    return runs_manifest_dir(data_dir) / SELECTIONS_FILE


def selection_report_path(data_dir: Path, selection_id: str) -> Path:
    return data_dir / "work" / "runs" / "selections" / f"{selection_id}.json"


def load_selections(data_dir: Path) -> list[Selection]:
    path = selections_path(data_dir)
    if not path.is_file():
        return []
    return [Selection.model_validate(s) for s in json.loads(path.read_text(encoding="utf-8"))]


def record(data_dir: Path, decision: Decision, now: datetime | None = None) -> Selection:
    """Write the numbers to the gitignored report, then append the record (no scores)."""
    now = now or datetime.now(UTC)
    existing = load_selections(data_dir)
    selection_id = f"sel-{len(existing) + 1:03d}-{decision.rule.lower()}"
    report = {
        "banner": "Development only. Targets are Claude's annotations (ADR 0020). "
        "Never gate results.",
        "selection_id": selection_id,
        "decision": decision.model_dump(mode="json"),
    }
    rpath = selection_report_path(data_dir, selection_id)
    rpath.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    rpath.write_text(text, encoding="utf-8")
    sel = Selection(
        selection_id=selection_id,
        rule=decision.rule,
        subject=decision.subject,
        recorded_at=now.astimezone(UTC).isoformat(),
        options=[OptionRef(name=o.name, run_ids=o.run_ids) for o in decision.options],
        incumbent=decision.incumbent,
        choice=decision.choice,
        outcome=decision.outcome,
        data_driven=decision.data_driven,
        evidence=decision.evidence,
        notes=decision.notes,
        report_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )
    path = selections_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [s.model_dump(mode="json") for s in [*existing, sel]]
    path.write_text(json.dumps(rows, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return sel
