"""Smoke calls for W, Q, P1 and P2 (spec 007 T16, R8, R8a). Not scored.

One call per stage per model, at the model's own output limit, so the measured output isn't
cut short. The measurement sets each stage's max output tokens by R8a before any scored run.

**Input rule (fixed before any call).** Each stage gets the largest input it will see on dev,
measured in characters of rendered data in that stage's own view (`models.items`):

- `w`: the (kind, primary issue) bucket of dev30's gold occurrences with the most characters;
  items sorted by occurrence ID, with item IDs `i001`, `i002`, ...;
- `q`: the same-kind pair of gold occurrences that share an issue (primary or secondary) with
  the most characters;
- `p1`, `p2`: the dev30 labeled group pair or challenge case with the most characters.

Ties go to the lower IDs. So the smoke input size x_s equals the stage's largest input X_s,
and R8a's cap is min(L_m, roundup_1024(2 × B_s)), with B_s the largest single attempt's
output across the models.

Order, as for every model command: dev guard (FR-3), design check (FR-5), estimate and budget
gate (FR-4), with no call if any fails. One run manifest per stage and model (phase `smoke`).
Model output goes only to the gitignored work dir; the terminal shows counts and costs.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from itertools import combinations
from pathlib import Path

from pydantic import BaseModel

from evidence_mapper import __version__
from evidence_mapper.annotate.inputs import IssueList, RubricInfo
from evidence_mapper.canonicalization.schemas import EquivalenceJudgment, WholeListGroups
from evidence_mapper.classification.schemas import PairLabelOutput
from evidence_mapper.evaluation.challenge import ChallengeSet
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.client import (
    CallRecord,
    DataBlock,
    ModelAdapter,
    ModelClient,
    ModelRequest,
    render_user_message,
)
from evidence_mapper.models.items import StatementItem, View, render_item
from evidence_mapper.models.limits import OutputLimits, StageLimits, r8a_cap
from evidence_mapper.models.prices import PriceFile
from evidence_mapper.models.prompts import Prompt
from evidence_mapper.runs.design import DesignInfo
from evidence_mapper.runs.dev_items import DevGold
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
from evidence_mapper.split.manifest import git_info
from evidence_mapper.split.text import Freeze

PHASE = "smoke"
STAGES: tuple[View, ...] = ("w", "q", "p1", "p2")
SCHEMAS: dict[str, type[BaseModel]] = {
    "w": WholeListGroups,
    "q": EquivalenceJudgment,
    "p1": PairLabelOutput,
    "p2": PairLabelOutput,
}
REASONING_EFFORT = "low"


@dataclass(frozen=True)
class StageInput:
    stage: View
    blocks: list[DataBlock]
    source_ids: list[str]  # occurrence, group or case IDs (no text)
    context: dict[str, object] | None = None
    uses_challenge: bool = False
    rule: str = ""

    @property
    def chars(self) -> int:
        return sum(len(b.text) for b in self.blocks)


def _pair_input(stage: View, a: StatementItem, b: StatementItem, ids: list[str]) -> StageInput:
    blocks = [
        DataBlock(block_id="A", text=render_item(a, stage)),
        DataBlock(block_id="B", text=render_item(b, stage)),
    ]
    return StageInput(stage, blocks, ids)


def pick_w(gold: DevGold) -> StageInput:
    buckets: dict[tuple[str, str], list[str]] = {}
    for oid, o in gold.occurrences.items():
        buckets.setdefault((o.kind.value, o.issue_primary), []).append(oid)
    best: StageInput | None = None
    best_key: tuple[int, str, str] | None = None
    for (kind, issue), oids in sorted(buckets.items()):
        oids = sorted(oids)
        items = [gold.occurrence_item(oid, f"i{n:03d}") for n, oid in enumerate(oids, start=1)]
        blocks = [DataBlock(block_id=it.item_id, text=render_item(it, "w")) for it in items]
        cand = StageInput(
            "w",
            blocks,
            oids,
            context={"item_ids": [it.item_id for it in items]},
            rule=f"largest (kind, primary issue) bucket: {kind} {issue}, {len(oids)} items",
        )
        key = (-cand.chars, kind, issue)
        if best_key is None or key < best_key:
            best, best_key = cand, key
    assert best is not None
    return best


def pick_q(gold: DevGold) -> StageInput:
    size = {oid: len(render_item(gold.occurrence_item(oid), "q")) for oid in gold.occurrences}
    best: tuple[int, str, str] | None = None
    for a, b in combinations(sorted(gold.occurrences), 2):
        oa, ob = gold.occurrences[a], gold.occurrences[b]
        issues_a = {oa.issue_primary, *([oa.issue_secondary] if oa.issue_secondary else [])}
        issues_b = {ob.issue_primary, *([ob.issue_secondary] if ob.issue_secondary else [])}
        if oa.kind != ob.kind or not issues_a & issues_b:
            continue
        key = (-(size[a] + size[b]), a, b)
        if best is None or key < best:
            best = key
    assert best is not None
    _, a, b = best
    inp = _pair_input("q", gold.occurrence_item(a, "A"), gold.occurrence_item(b, "B"), [a, b])
    return StageInput(
        "q", inp.blocks, inp.source_ids, rule="largest same-kind gold pair sharing an issue"
    )


def pick_p(stage: View, gold: DevGold, challenge: ChallengeSet) -> StageInput:
    cands: list[tuple[int, str, StageInput]] = []
    for p in gold.pairs.pairs:
        inp = _pair_input(stage, gold.group_item(p.a, "A"), gold.group_item(p.b, "B"), [p.pair_id])
        cands.append((-inp.chars, p.pair_id, inp))
    for case in challenge.cases:
        a, b = challenge.items(case)
        inp = _pair_input(stage, a, b, [case.case_id])
        cands.append((-inp.chars, case.case_id, inp))
    _, sid, inp = min(cands, key=lambda c: (c[0], c[1]))
    return StageInput(
        stage,
        inp.blocks,
        inp.source_ids,
        uses_challenge=sid.startswith("ch-"),
        rule="largest dev30 labeled pair or challenge case",
    )


def pick_inputs(gold: DevGold, challenge: ChallengeSet) -> dict[View, StageInput]:
    return {
        "w": pick_w(gold),
        "q": pick_q(gold),
        "p1": pick_p("p1", gold, challenge),
        "p2": pick_p("p2", gold, challenge),
    }


def request_for(model_id: str, prompt: Prompt, inp: StageInput, max_tokens: int) -> ModelRequest:
    return ModelRequest(
        model_id=model_id,
        prompt_id=prompt.prompt_id,
        system_prompt=prompt.system,
        instructions=prompt.instructions,
        data_blocks=inp.blocks,
        max_output_tokens=max_tokens,
        reasoning_effort=REASONING_EFFORT,
    )


def plan(
    limits: dict[str, int], prompts: dict[View, Prompt], inputs: dict[View, StageInput]
) -> dict[str, list[cost_mod.PlannedCall]]:
    """One call per stage per model, priced at the model's full output limit (worst case)."""
    out: dict[str, list[cost_mod.PlannedCall]] = {}
    for model_id, limit in limits.items():
        calls = []
        for stage, inp in inputs.items():
            p = prompts[stage]
            user = render_user_message(p.instructions, inp.blocks)
            calls.append(
                cost_mod.PlannedCall(
                    stage=stage,
                    input_tokens=cost_mod.tokens_for(len(p.system) + len(user)),
                    output_tokens=limit,
                )
            )
        out[model_id] = calls
    return out


def assumptions() -> dict[str, str]:
    return {
        "output_tokens": "each model's full output limit (worst case)",
        "retries": "not included (reserve); up to 2 per call",
    }


@dataclass
class StageSmokeResult:
    stage: View
    model_id: str
    run_id: str
    record: CallRecord
    measured_usd: Decimal
    largest_attempt: int


def run_one(
    *,
    data_dir: Path,
    adapter: ModelAdapter,
    adapter_name: str,
    model_id: str,
    max_tokens: int,
    prompt: Prompt,
    inp: StageInput,
    freeze: Freeze,
    index: SplitIndex,
    selection: DevSelection,
    rubric: RubricInfo,
    issues: IssueList,
    challenge: ChallengeSet,
    design: DesignInfo,
    prices: PriceFile,
    budget_usd: Decimal,
    estimated_usd: Decimal,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> StageSmokeResult:
    started = now()
    t0 = time.monotonic()
    result = ModelClient(adapter).call(
        request_for(model_id, prompt, inp, max_tokens), SCHEMAS[inp.stage], context=inp.context
    )
    finished = now()
    record = result.record
    run_id = make_run_id(f"smoke-{inp.stage}", model_id.split(".", 1)[-1], started)

    work = run_work_dir(data_dir, run_id)
    work.mkdir(parents=True, exist_ok=True)
    output = result.output.model_dump(mode="json") if result.output is not None else None
    (work / f"{inp.stage}-output.json").write_text(
        json.dumps(
            {
                "source_ids": inp.source_ids,
                "output": output,
                "attempts": [n.model_dump(mode="json") for n in result.attempt_notes],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    write_call_records(data_dir, run_id, [record])

    measured = cost_mod.measured_cost([record], prices)
    git = git_info()
    manifest = RunManifest(
        run_id=run_id,
        phase=PHASE,
        stage=inp.stage,
        variant="smoke",
        inputs=inputs_for(
            data_dir,
            freeze,
            index,
            selection,
            rubric,
            issues,
            challenge_set=(
                Hashed(id=challenge.challenge_id, sha256=challenge.sha256)
                if inp.uses_challenge
                else None
            ),
        ),
        design=design,
        code=CodeInfo(
            commit=git.code_commit, worktree_clean=git.worktree_clean, tool_version=__version__
        ),
        prompts=[Hashed(id=prompt.prompt_id, sha256=prompt.sha256)],
        model=ModelInfo(
            model_id=model_id, adapter=adapter_name, parameters=dict(record.parameters)
        ),
        versions={"items_view": inp.stage},
        calls=call_stats([record]),
        counts={"input_chars": inp.chars, "data_blocks": len(inp.blocks)},
        cost=CostInfo(
            price_file_sha256=prices.sha256,
            budget_usd=budget_usd,
            estimated_usd=estimated_usd,
            measured_usd=measured,
        ),
        timings=Timings(
            started_at=started.isoformat(),
            finished_at=finished.isoformat(),
            wall_ms=int(round((time.monotonic() - t0) * 1000)),
        ),
        notes=(
            f"Stage smoke test (T16), not scored. Input by rule: {inp.rule}; "
            f"{inp.chars} characters. Max output tokens = the model's Bedrock limit."
        ),
    )
    write_manifest(data_dir, manifest)
    largest = max((n.output_tokens for n in result.attempt_notes), default=record.output_tokens)
    return StageSmokeResult(inp.stage, model_id, run_id, record, measured, largest)


def stage_limits(
    limits: OutputLimits, stage: View, inp: StageInput, results: list[StageSmokeResult]
) -> StageLimits:
    """R8a caps for one stage from its smoke results (x_s = X_s by the input rule)."""
    measured = max(r.largest_attempt for r in results)
    return StageLimits(
        measured_output_tokens=measured,
        measured_basis="largest single attempt's output tokens across the models' smoke calls",
        smoke_input_chars=inp.chars,
        max_input_chars=inp.chars,
        smoke_run_ids=sorted(r.run_id for r in results),
        caps={
            m: r8a_cap(limits.model_limits[m], measured, inp.chars, inp.chars)
            for m in limits.model_limits
        },
    )
