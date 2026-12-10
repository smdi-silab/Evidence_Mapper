"""The smoke test (spec 007 FR-1, FR-6, T15, R8).

One dev comment's first chunk through E1, once per model, at each model's own output limit
so the measured output length isn't cut short. It shows that each model can be invoked, that
its answer fits the E1 schema, and how long the answer is; the max output tokens per stage
are set from those lengths before any scored run (R8). It is not scored.

The comment is chosen by a fixed rule unless one is named: the dev set's comment whose first
chunk is longest (ties to the lower comment ID), so the measured length is a near-worst case.

Order, as for every model command: dev guard (FR-3), design check (FR-5), estimate and budget
gate (FR-4); no call if any fails. One run manifest per model (phase `smoke`), so the
measured cost enters the phase ledger. Model output goes only to the gitignored work dir.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from evidence_mapper import __version__
from evidence_mapper.annotate.inputs import IssueList, RubricInfo
from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.extraction.chunk import CHUNKER_VERSION, Chunk, chunk_task, chunk_text
from evidence_mapper.extraction.schemas import E1Output
from evidence_mapper.extraction.spans import SPAN_VERIFIER_VERSION
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.client import (
    CallRecord,
    DataBlock,
    ModelAdapter,
    ModelClient,
    ModelRequest,
    render_user_message,
)
from evidence_mapper.models.prices import PriceFile
from evidence_mapper.models.prompts import Prompt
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
from evidence_mapper.split.manifest import git_info
from evidence_mapper.split.text import Freeze

PHASE = "smoke"
STAGE = "e1"
VARIANT = "smoke"
REASONING_EFFORT = "low"  # FR-1; sent only to models that take it


@dataclass(frozen=True)
class SmokeInput:
    task: BuiltTask
    chunk: Chunk
    rule: str

    @property
    def text(self) -> str:
        return chunk_text(self.task, self.chunk)


def pick_input(tasks: list[BuiltTask], comment_id: str | None = None) -> SmokeInput:
    """The named comment's first chunk, or by the fixed rule (longest first chunk)."""
    if comment_id is not None:
        for task in tasks:
            if task.record.comment_id == comment_id:
                return SmokeInput(task, chunk_task(task)[0], "named")
        raise ValueError(f"{comment_id} is not among the selected dev comments")
    firsts = [(task, chunks[0]) for task in tasks if (chunks := chunk_task(task))]
    if not firsts:
        raise ValueError("No selected comment has any text")
    task, chunk = min(firsts, key=lambda tc: (-tc[1].length, tc[0].record.comment_id))
    return SmokeInput(task, chunk, "longest first chunk, ties to the lower comment ID")


def request_for(model_id: str, prompt: Prompt, item: SmokeInput, max_tokens: int) -> ModelRequest:
    return ModelRequest(
        model_id=model_id,
        prompt_id=prompt.prompt_id,
        system_prompt=prompt.system,
        instructions=prompt.instructions,
        data_blocks=[DataBlock(block_id=item.chunk.chunk_id, text=item.text)],
        max_output_tokens=max_tokens,
        reasoning_effort=REASONING_EFFORT,
    )


def plan(
    models: dict[str, int], prompt: Prompt, item: SmokeInput
) -> dict[str, list[cost_mod.PlannedCall]]:
    """One call per model, priced at the model's full output limit (a worst case)."""
    user = render_user_message(prompt.instructions, [DataBlock(block_id="x", text=item.text)])
    tin = cost_mod.tokens_for(len(prompt.system) + len(user))
    return {
        m: [cost_mod.PlannedCall(stage=STAGE, input_tokens=tin, output_tokens=limit)]
        for m, limit in models.items()
    }


def assumptions() -> dict[str, str]:
    return {
        "output_tokens": "each model's full output limit (worst case)",
        "retries": "not included (reserve); up to 2 per call",
    }


@dataclass
class SmokeResult:
    run_id: str
    record: CallRecord
    measured_usd: Decimal
    manifest_path: Path


def run_one(
    *,
    data_dir: Path,
    adapter: ModelAdapter,
    adapter_name: str,
    model_id: str,
    max_tokens: int,
    prompt: Prompt,
    item: SmokeInput,
    freeze: Freeze,
    index: SplitIndex,
    selection: DevSelection,
    rubric: RubricInfo,
    issues: IssueList,
    design: DesignInfo,
    prices: PriceFile,
    budget_usd: Decimal,
    estimated_usd: Decimal,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> SmokeResult:
    started = now()
    t0 = time.monotonic()
    client = ModelClient(adapter)
    result = client.call(
        request_for(model_id, prompt, item, max_tokens),
        E1Output,
        context={"issue_ids": issues.choices()},
    )
    finished = now()
    record = result.record
    label = model_id.split(".", 1)[-1]
    run_id = make_run_id("smoke", label, started)

    work = run_work_dir(data_dir, run_id)
    work.mkdir(parents=True, exist_ok=True)
    output = result.output.model_dump(mode="json") if result.output is not None else None
    (work / "e1-output.json").write_text(
        json.dumps(
            {
                "chunk_id": item.chunk.chunk_id,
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
        stage=STAGE,
        variant=VARIANT,
        inputs=inputs_for(data_dir, freeze, index, selection, rubric, issues),
        design=design,
        code=CodeInfo(
            commit=git.code_commit, worktree_clean=git.worktree_clean, tool_version=__version__
        ),
        prompts=[Hashed(id=prompt.prompt_id, sha256=prompt.sha256)],
        model=ModelInfo(
            model_id=model_id, adapter=adapter_name, parameters=dict(record.parameters)
        ),
        versions={"chunker": CHUNKER_VERSION, "span_verifier": SPAN_VERIFIER_VERSION},
        calls=call_stats([record]),
        counts={"chunks": 1, "chunk_chars": item.chunk.length},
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
            f"Smoke test (T15), not scored. Input: {item.chunk.chunk_id}, chosen by rule: "
            f"{item.rule}. Max output tokens = the model's Bedrock limit."
        ),
    )
    path = write_manifest(data_dir, manifest)
    return SmokeResult(run_id, record, measured, path)
