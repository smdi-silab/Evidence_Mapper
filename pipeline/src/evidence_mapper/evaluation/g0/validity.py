"""G0 validity runs: Qwen3 32B on Bedrock, per unit (g0-unit design Decision 5; gate.md V;
task 5.2).

**U1** is E1 exactly as frozen in `frozen-step5.json`: prompt `e1@v1`, chunker v1, E1's
output cap, temperature 0, reasoning effort low, at most 2 retries, through `runs/e1.py`'s
`call_chunks`, unchanged. Its validity rule is E1's: the call's final answer is schema-valid.

**U2 to U4** use prompts `g0-u2@v1`, `g0-u3@v1` and `g0-u4@v1` and the list schemas in
`schemas.py`, with E1's settings and retry policy:
- **Calls are grid-aware** (`pack_calls`): per segment, the segment's header line, then whole
  `[<unit-id>] text` lines (as in the reader task files), packed greedily in text order while
  the data block stays within `CALL_MAX_CHARS` (6,000, as chunker v1). A unit whose line alone
  is longer gets a call to itself. Every unit is in exactly one call.
- **Valid** (gate.md): the final answer, after the retries, parses against the unit's schema
  and fits the call's grid: no unknown or repeated unit IDs, for U3 and U4 one label for every
  unit, and not truncated. The schema checks the grid through the validation context, so a
  grid failure is retried like any schema failure; `grid_problems` checks the parsed answer
  again, independently.

**Counting (gate.md V):** valid calls ÷ calls made, less infrastructure errors. As in E1
(`runs/e1.py`), `transport` and `throttled` got no answer from the model: the run's remaining
calls are not made, those errors are left out of the denominator, and the run is recorded as
incomplete. `refused` (a content filter) is the model's own failure and counts as invalid.

**Ceilings (gate.md stop criterion 1 and Budget):** every G0 run, smoke runs included, shares
the $5 Bedrock ceiling and the 1,200-attempt ceiling. Spending and attempts so far come from
the committed G0 run manifests. A call isn't made if measured spend plus one attempt at the
full output cap would pass the budget, or if its worst case (3 attempts) would pass the
attempt ceiling. A run that skipped any call is incomplete.

Outputs (labels and statements) go only to the gitignored `data/work/runs/<run-id>/`. The
committed manifest holds IDs, counts, tokens and cost (SP-01).
"""

from __future__ import annotations

import json
import math
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from evidence_mapper import __version__
from evidence_mapper.acquisition.text import NORMALIZATION
from evidence_mapper.annotate.inputs import IssueList, RubricInfo
from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.evaluation.g0.grid import GRID_VERSION, CommentGrid
from evidence_mapper.evaluation.g0.schemas import G0LabelsOutput, G0U2Output
from evidence_mapper.evaluation.g0.tasks import Unit, header_line, one_line
from evidence_mapper.extraction.chunk import CHUNKER_VERSION, MAX_CHARS
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.client import (
    CallRecord,
    DataBlock,
    ModelAdapter,
    ModelClient,
    ModelRequest,
    render_user_message,
)
from evidence_mapper.models.cost import PlannedCall
from evidence_mapper.models.prices import PriceFile, runs_manifest_dir
from evidence_mapper.models.prompts import Prompt
from evidence_mapper.runs import e1 as e1_mod
from evidence_mapper.runs import plan as plan_mod
from evidence_mapper.runs.design import DesignInfo
from evidence_mapper.runs.guard import DevSelection
from evidence_mapper.runs.manifest import (
    CodeInfo,
    CostInfo,
    Hashed,
    ModelInfo,
    RunManifest,
    Timings,
    call_stats,
    inputs_for,
    make_run_id,
    run_work_dir,
    write_call_records,
    write_manifest,
)
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import GitInfo, git_info
from evidence_mapper.split.text import Freeze

MODEL_ID = "qwen.qwen3-32b-v1:0"  # ADR 0023
PROMPTS: dict[Unit, str] = {
    Unit.u1: "e1@v1",  # frozen-step5.json
    Unit.u2: "g0-u2@v1",
    Unit.u3: "g0-u3@v1",
    Unit.u4: "g0-u4@v1",
}
SCHEMAS: dict[Unit, tuple[str, type[BaseModel]]] = {
    Unit.u2: ("g0_u2_output.v1", G0U2Output),
    Unit.u3: ("g0_labels_output.v1", G0LabelsOutput),
    Unit.u4: ("g0_labels_output.v1", G0LabelsOutput),
}
CAP_STAGE = "e1"  # every unit uses E1's output cap (design Decision 5: same settings as E1)
CALL_MAX_CHARS = MAX_CHARS  # 6,000, as chunker v1
MAX_RETRIES = 2  # the client's default, as E1
RUNS = 3  # scored runs per unit
BUDGET_USD = Decimal("5")  # gate.md Budget: every G0 run, smoke runs included
ATTEMPT_CEILING = 1200  # gate.md Budget: attempts, retries included
PHASE = "g0"
SMOKE_PHASE = "g0-smoke"
STAGE_PREFIX = "g0-"
INFRA_ERRORS = e1_mod.INFRA_ERRORS

# Estimate assumptions (not measurements): output tokens per unit in the call, plus a fixed
# part per call for the JSON frame and any reasoning. U2 lists propositions with statements.
OUTPUT_TOKENS_PER_UNIT: dict[Unit, int] = {Unit.u2: 80, Unit.u3: 30, Unit.u4: 30}
OUTPUT_TOKENS_PER_CALL = 300


class ValidityRefusal(Exception):
    """The run would break a ceiling or repeat a run. Nothing was called."""


# --- calls ---


@dataclass(frozen=True)
class G0Call:
    """One U2 to U4 model call: whole grid units of one segment."""

    call_id: str  # <comment-id>#c<nnn>
    comment_id: str
    segment: int
    unit_ids: tuple[str, ...]
    text: str  # the data block: header line, then one line per unit


def pack_calls(
    task: BuiltTask, grid: CommentGrid, unit: Unit, max_chars: int = CALL_MAX_CHARS
) -> list[G0Call]:
    """Every gridded unit of the comment in exactly one call, in text order."""
    if unit == Unit.u1:
        raise ValueError("U1 calls are E1's chunks")
    cid = task.record.comment_id
    units = grid.sentences if unit in (Unit.u2, Unit.u3) else grid.passages
    calls: list[G0Call] = []

    def flush(seg: int, header: str, lines: list[tuple[str, str]]) -> None:
        if lines:
            text = "\n".join([header, *(line for _, line in lines)])
            calls.append(
                G0Call(f"{cid}#c{len(calls) + 1:03d}", cid, seg, tuple(u for u, _ in lines), text)
            )

    for i, seg in enumerate(task.record.segments):
        header = header_line(task.text, seg.task_start)
        size = len(header)
        lines: list[tuple[str, str]] = []
        for u in (u for u in units if u.segment == i):
            line = f"[{u.unit_id}] {one_line(task.text[u.start : u.end])}"
            if lines and size + 1 + len(line) > max_chars:
                flush(i, header, lines)
                lines, size = [], len(header)
            lines.append((u.unit_id, line))
            size += 1 + len(line)
        flush(i, header, lines)
    return calls


def grid_problems(output: BaseModel, unit: Unit, unit_ids: tuple[str, ...]) -> list[str]:
    """The call's grid rules on a parsed answer: no problems names a unit ID or any text."""
    if isinstance(output, G0U2Output):
        given = [u.unit_id for u in output.units]
    elif isinstance(output, G0LabelsOutput):
        given = [u.unit_id for u in output.labels]
    else:
        raise TypeError(f"not a G0 output: {type(output).__name__}")
    problems = []
    if len(given) != len(set(given)):
        problems.append("repeated unit ID")
    if set(given) - set(unit_ids):
        problems.append("unknown unit ID")
    if unit in (Unit.u3, Unit.u4) and set(unit_ids) - set(given):
        problems.append("missing label")
    return problems


def request_for(prompt: Prompt, call: G0Call, cap: int) -> ModelRequest:
    return ModelRequest(
        model_id=MODEL_ID,
        prompt_id=prompt.prompt_id,
        system_prompt=prompt.system,
        instructions=prompt.instructions,
        data_blocks=[DataBlock(block_id=call.call_id, text=call.text)],
        max_output_tokens=cap,
        reasoning_effort=e1_mod.REASONING_EFFORT,
    )


# --- ceilings ---


@dataclass
class G0Spend(e1_mod.Spend):
    """E1's `Spend` (measured cost against the budget) plus the attempt ceiling."""

    attempts_left: int = ATTEMPT_CEILING
    attempts_per_call: int = MAX_RETRIES + 1
    attempts: int = field(default=0, init=False)

    def may_call(self, model_id: str, input_tokens: int, max_output_tokens: int) -> bool:
        with self.lock:
            if self.attempts + self.attempts_per_call > self.attempts_left:
                return False
        return super().may_call(model_id, input_tokens, max_output_tokens)

    def add(self, record: CallRecord) -> None:
        super().add(record)
        with self.lock:
            self.attempts += record.attempts


@dataclass(frozen=True)
class Ledger:
    """Measured spend and attempts of every committed G0 run so far."""

    spent_usd: Decimal
    attempts: int
    runs: list[RunManifest]


def ledger(data_dir: Path) -> Ledger:
    spent, attempts, runs = Decimal(0), 0, []
    for path in sorted(runs_manifest_dir(data_dir).glob("run-*.json")):
        m = RunManifest.model_validate_json(path.read_text(encoding="utf-8"))
        if m.phase not in (PHASE, SMOKE_PHASE):
            continue
        runs.append(m)
        spent += m.cost.measured_usd or Decimal(0)
        attempts += m.calls.attempts
    return Ledger(spent, attempts, runs)


def g0_spend(data_dir: Path, budget_usd: Decimal, prices: PriceFile) -> G0Spend:
    """The invocation's budget: the lower of the approved `--budget-usd` and what is left of
    G0's $5, and what is left of the 1,200 attempts."""
    led = ledger(data_dir)
    left = BUDGET_USD - led.spent_usd
    return G0Spend(
        budget_usd=min(budget_usd, left),
        prices=prices,
        attempts_left=ATTEMPT_CEILING - led.attempts,
    )


def check_ceilings(data_dir: Path, estimate_usd: Decimal, budget_usd: Decimal) -> None:
    """Before any call: the estimate fits `--budget-usd` and what is left of G0's $5."""
    led = ledger(data_dir)
    if estimate_usd > budget_usd:
        raise ValidityRefusal(
            f"Estimate ${estimate_usd} exceeds --budget-usd ${budget_usd}; no call was made"
        )
    if led.spent_usd + estimate_usd > BUDGET_USD:
        raise ValidityRefusal(
            f"Estimate ${estimate_usd} plus ${cost_mod.usd(led.spent_usd)} spent in G0 exceeds "
            f"G0's ${BUDGET_USD} (stop criterion 1); no call was made"
        )
    if led.attempts >= ATTEMPT_CEILING:
        raise ValidityRefusal(
            f"G0 has made {led.attempts} attempts, the ceiling is {ATTEMPT_CEILING} "
            "(stop criterion 1); no call was made"
        )


def check_not_run(data_dir: Path, set_id: str, unit: Unit, run: int) -> None:
    """A scored run is made once. Only an incomplete earlier run (budget stop or
    infrastructure error) may be made again; the lead decides when."""
    for m in ledger(data_dir).runs:
        same = (
            m.phase == PHASE
            and m.stage == f"{STAGE_PREFIX}{unit}"
            and m.versions.get("g0_run") == str(run)
            and [s.id for s in m.inputs.sets] == [set_id]
        )
        if same and m.counts.get("complete", 0) == 1:
            raise ValidityRefusal(f"{unit} run {run} on {set_id} exists: {m.run_id}")


# --- estimate ---


def plan_calls(
    unit: Unit,
    tasks: list[BuiltTask],
    grids: dict[str, CommentGrid],
    prompt: Prompt,
    cap: int,
) -> list[PlannedCall]:
    if unit == Unit.u1:
        return plan_mod.plan_e1(tasks, prompt, cap)
    out = []
    for task in tasks:
        for call in pack_calls(task, grids[task.record.comment_id], unit):
            user = render_user_message(
                prompt.instructions, [DataBlock(block_id=call.call_id, text=call.text)]
            )
            tokens = OUTPUT_TOKENS_PER_CALL + OUTPUT_TOKENS_PER_UNIT[unit] * len(call.unit_ids)
            out.append(
                PlannedCall(
                    stage=f"{STAGE_PREFIX}{unit}",
                    input_tokens=cost_mod.tokens_for(len(prompt.system) + len(user)),
                    output_tokens=min(cap, tokens),
                )
            )
    return out


def assumptions(unit: Unit) -> dict[str, str]:
    if unit == Unit.u1:
        return plan_mod.e1_assumptions()
    return {
        f"{unit}_output_tokens": f"{OUTPUT_TOKENS_PER_CALL} per call + "
        f"{OUTPUT_TOKENS_PER_UNIT[unit]} per unit (assumption), capped at max output tokens",
        "retries": "not included (reserve)",
    }


# --- the run ---


@dataclass
class CallOutcome:
    call_id: str
    comment_id: str
    unit_ids: tuple[str, ...]  # empty for U1 (E1 chunks)
    record: CallRecord | None  # None: not called
    output: dict[str, Any] | None
    problems: list[str]
    attempt_notes: list[dict[str, Any]]

    @property
    def valid(self) -> bool:
        r = self.record
        return r is not None and r.schema_valid and r.error is None and not self.problems


def call_units(
    client: ModelClient,
    unit: Unit,
    tasks: list[BuiltTask],
    grids: dict[str, CommentGrid],
    prompt: Prompt,
    cap: int,
    spend: e1_mod.Spend,
) -> list[CallOutcome]:
    _, schema = SCHEMAS[unit]
    out: list[CallOutcome] = []
    aborted = False
    for task in tasks:
        for call in pack_calls(task, grids[task.record.comment_id], unit):
            request = request_for(prompt, call, cap)
            user = render_user_message(prompt.instructions, request.data_blocks)
            tin = cost_mod.tokens_for(len(prompt.system) + len(user))
            if aborted or not spend.may_call(MODEL_ID, tin, cap):
                out.append(
                    CallOutcome(call.call_id, call.comment_id, call.unit_ids, None, None, [], [])
                )
                continue
            result = client.call(request, schema, context={"unit_ids": list(call.unit_ids)})
            spend.add(result.record)
            if result.record.error in INFRA_ERRORS:
                aborted = True
            problems = grid_problems(result.output, unit, call.unit_ids) if result.output else []
            out.append(
                CallOutcome(
                    call.call_id,
                    call.comment_id,
                    call.unit_ids,
                    result.record,
                    result.output.model_dump(mode="json") if result.output else None,
                    problems,
                    [n.model_dump(mode="json") for n in result.attempt_notes],
                )
            )
    return out


def call_e1(
    client: ModelClient,
    tasks: list[BuiltTask],
    prompt: Prompt,
    cap: int,
    issue_ids: list[str],
    spend: e1_mod.Spend,
) -> list[CallOutcome]:
    """U1: E1's own call path, unchanged."""
    return [
        CallOutcome(
            r.chunk.chunk_id,
            r.chunk.comment_id,
            (),
            r.record,
            r.output.model_dump(mode="json") if r.output else None,
            [],
            r.attempt_notes,
        )
        for r in e1_mod.call_chunks(client, tasks, MODEL_ID, prompt, cap, issue_ids, spend)
    ]


@dataclass(frozen=True)
class Tally:
    """gate.md V for one run: valid ÷ (made − infrastructure errors)."""

    planned: int
    made: int
    not_called: int
    infrastructure_errors: int
    valid: int
    invalid_by: dict[str, int]  # schema_invalid, truncated, refused, grid

    @property
    def denominator(self) -> int:
        return self.made - self.infrastructure_errors

    @property
    def invalid(self) -> int:
        return self.denominator - self.valid

    @property
    def complete(self) -> bool:
        return self.not_called == 0 and self.infrastructure_errors == 0


def tally(outcomes: list[CallOutcome]) -> Tally:
    records = [o.record for o in outcomes if o.record is not None]
    infra = sum(1 for r in records if r.error in INFRA_ERRORS)
    by: Counter[str] = Counter()
    for o in outcomes:
        r = o.record
        if r is None or r.error in INFRA_ERRORS or o.valid:
            continue
        by[r.error or ("grid" if o.problems else "schema_invalid")] += 1
    return Tally(
        planned=len(outcomes),
        made=len(records),
        not_called=len(outcomes) - len(records),
        infrastructure_errors=infra,
        valid=sum(1 for o in outcomes if o.valid),
        invalid_by=dict(sorted(by.items())),
    )


@dataclass(frozen=True)
class RunInputs:
    """Everything a validity run reads, resolved and guarded by the caller."""

    data_dir: Path
    freeze: Freeze
    index: SplitIndex
    set_ids: tuple[str, ...]
    tasks: list[BuiltTask]
    grids: dict[str, CommentGrid]  # U2 to U4
    grids_sha256: str | None  # the committed grids file; None for smoke (built in memory)
    rubric: RubricInfo
    issues: IssueList
    design: DesignInfo


@dataclass(frozen=True)
class RunNaming:
    """How a run is named and filed. The defaults are G0's; G0b passes its own (g0b design
    Decision 5), so its runs never count toward G0's ledger or repeat check."""

    stage: str = "g0"  # the run ID's stage part
    unit_tag: str | None = None  # the unit in the run ID; None: the unit's own name
    phase: str = PHASE
    smoke_phase: str = SMOKE_PHASE
    variant: str = "g0"
    gate: str = "G0"  # in the manifest's notes
    budget_usd: Decimal = BUDGET_USD


G0_NAMING = RunNaming()


@dataclass
class ValidityResult:
    run_id: str
    unit: Unit
    tally: Tally
    measured_usd: Decimal
    records: list[CallRecord]


def run_validity(
    *,
    inputs: RunInputs,
    unit: Unit,
    run: int | None,  # None: a smoke run
    adapter: ModelAdapter,
    prompt: Prompt,
    cap: int,
    prices: PriceFile,
    spend: G0Spend,
    estimated_usd: Decimal,
    git: GitInfo | None = None,
    extra_versions: dict[str, str] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    expected_prompt: str | None = None,
    naming: RunNaming = G0_NAMING,
) -> ValidityResult:
    """One run of one unit: every call, then the manifest (committed) and the outputs (work
    dir). The caller has run the guard, the freeze check and `check_ceilings`.

    `expected_prompt` is the only prompt accepted; `None` keeps G0's (`PROMPTS[unit]`).
    `naming` files the run; the default is G0's."""
    want = expected_prompt if expected_prompt is not None else PROMPTS[unit]
    if prompt.prompt_id != want:
        raise ValidityRefusal(f"{unit} runs use {want}, not {prompt.prompt_id}")
    smoke = run is None
    if smoke and unit == Unit.u1:
        raise ValidityRefusal("U1 has no smoke run: E1 is frozen as it is")
    if run is not None and not 1 <= run <= RUNS:
        raise ValidityRefusal(f"--run is 1 to {RUNS}")
    git = git or git_info()
    started, t0 = now(), time.monotonic()
    client = ModelClient(adapter, max_retries=MAX_RETRIES)
    if unit == Unit.u1:
        outcomes = call_e1(client, inputs.tasks, prompt, cap, inputs.issues.choices(), spend)
    else:
        outcomes = call_units(client, unit, inputs.tasks, inputs.grids, prompt, cap, spend)
    finished = now()
    tag = "smoke" if smoke else f"run{run}"
    run_id = make_run_id(naming.stage, f"qwen3-32b-{naming.unit_tag or unit}-{tag}", started)
    records = [o.record for o in outcomes if o.record is not None]
    t = tally(outcomes)

    work = run_work_dir(inputs.data_dir, run_id)
    work.mkdir(parents=True, exist_ok=True)
    (work / "g0-outputs.json").write_text(
        json.dumps(
            {
                "calls": [
                    {
                        "call_id": o.call_id,
                        "comment_id": o.comment_id,
                        "unit_ids": list(o.unit_ids),
                        "called": o.record is not None,
                        "valid": o.valid,
                        "error": o.record.error if o.record else None,
                        "problems": o.problems,
                        "output": o.output,
                        "attempts": o.attempt_notes,
                    }
                    for o in outcomes
                ]
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    write_call_records(inputs.data_dir, run_id, records)

    measured = cost_mod.measured_cost(records, prices)
    selection = DevSelection(
        inputs.index.split_id, inputs.set_ids, tuple(x.record.comment_id for x in inputs.tasks)
    )
    versions = {
        "g0_unit": str(unit),
        "normalization": NORMALIZATION,
        **({"g0_run": str(run)} if not smoke else {}),
        **(extra_versions or {}),
    }
    if unit == Unit.u1:
        versions |= {"chunker": CHUNKER_VERSION, "chunk_max_chars": str(MAX_CHARS)}
    else:
        versions |= {
            "grid": GRID_VERSION,
            "call_max_chars": str(CALL_MAX_CHARS),
            "output_schema": SCHEMAS[unit][0],
        }
        if inputs.grids_sha256:
            versions["grids_sha256"] = inputs.grids_sha256
    units_in_calls = sum(len(o.unit_ids) for o in outcomes)
    manifest = RunManifest(
        run_id=run_id,
        phase=naming.smoke_phase if smoke else naming.phase,
        stage=f"{STAGE_PREFIX}{unit}",
        variant=naming.variant,
        inputs=inputs_for(
            inputs.data_dir,
            inputs.freeze,
            inputs.index,
            selection,
            inputs.rubric,
            inputs.issues,
        ),
        design=inputs.design,
        code=CodeInfo(
            commit=git.code_commit, worktree_clean=git.worktree_clean, tool_version=__version__
        ),
        prompts=[Hashed(id=prompt.prompt_id, sha256=prompt.sha256)],
        model=ModelInfo(
            model_id=MODEL_ID,
            adapter=adapter.name,
            parameters=dict(records[0].parameters) if records else {},
        ),
        versions=versions,
        calls=call_stats(records),
        counts={
            "complete": int(t.complete),
            "calls_planned": t.planned,
            "calls_made": t.made,
            "calls_not_called": t.not_called,
            "infrastructure_errors": t.infrastructure_errors,
            "validity_numerator": t.valid,
            "validity_denominator": t.denominator,
            **{f"invalid_{k}": v for k, v in t.invalid_by.items()},
            "comments": len(inputs.tasks),
            **({"units": units_in_calls} if unit != Unit.u1 else {}),
        },
        cost=CostInfo(
            price_file_sha256=prices.sha256,
            budget_usd=spend.budget_usd,
            estimated_usd=estimated_usd,
            measured_usd=measured,
        ),
        timings=Timings(
            started_at=started.isoformat(),
            finished_at=finished.isoformat(),
            wall_ms=int(round((time.monotonic() - t0) * 1000)),
        ),
        notes=(
            f"{naming.gate} validity, {naming.unit_tag or unit}, "
            f"{'smoke (not scored)' if smoke else f'run {run} of {RUNS}'}; "
            f"max output tokens {cap} (E1's R8a cap); budget_usd is this invocation's, within "
            f"{naming.gate}'s ${naming.budget_usd}"
            + (
                ""
                if t.complete
                else f"; INCOMPLETE: {t.infrastructure_errors} infrastructure errors, "
                f"{t.not_called} calls not made (budget or attempt ceiling, or an "
                "infrastructure error)"
            )
        ),
    )
    write_manifest(inputs.data_dir, manifest)
    return ValidityResult(run_id, unit, t, measured, records)


def worst_case_attempts(planned: list[PlannedCall]) -> int:
    return len(planned) * (MAX_RETRIES + 1)


def rate(t: Tally) -> float:
    return t.valid / t.denominator if t.denominator else math.nan
