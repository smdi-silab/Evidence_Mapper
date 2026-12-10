"""E1 runs on dev (spec 007 FR-8, FR-12, FR-13; plan R1, R2; tasks T20, T21).

E1 runs per chunk (chunker v1) on every dev comment of the run, once per model. Each answer
is validated against `E1Output` (≤ 2 retries); each quote is located in its chunk's frozen
text by the span verifier (exact, ambiguous, fuzzy, rejected). Located occurrences are the
run's predictions and are scored against the set's adjudicated occurrences with AM-02.

**Readings fixed before any scored run (2026-12-09).**
- Schema validity (R1 eligibility, R2 floor) = schema-valid calls ÷ calls, one call per chunk,
  after ≤ 2 retries. A chunk whose call fails contributes no predictions.
- Exact spans = occurrence quotes verified exactly (exact or ambiguous) ÷ every occurrence
  quote in schema-valid answers. Fuzzy and rejected count as failures (plan R1). Evidence
  quotes are located and counted too, but are not part of the rate.
- Predictions are the located occurrences (exact, ambiguous and fuzzy); rejected quotes are
  dropped and counted. Fuzzy predictions are scored at their fuzzy offsets.
- Recall's evidence units are comments: each comment holds its gold occurrences. Precision's
  denominator is predictions less duplicates; kind accuracy's is matched pairs.
- Long letters (plan R0's long-letter check) are dev30's -0313 and -0338.
- Measured cost of the dev pass (R1's order) is the model's run manifest's measured cost.
- Budget stop: all models of one invocation share the approved budget. A call is not made
  when measured spend so far plus one attempt at the full output cap would pass it. A run
  that skipped any chunk is incomplete: it is recorded, but its report holds no rule options.
- Infrastructure errors (amended 2026-12-09, before any scored run): a call that ends with
  `transport` or `throttled` got no answer from the model, so it says nothing about the
  model. The model's remaining chunks are not called, and the run is incomplete as above.
  `refused` (a content filter) is the model's own failure and counts against validity.

Model output (quotes, statements) goes only to the gitignored work dir; the terminal and the
committed manifest hold IDs, counts, tokens and cost (FR-12; SP-01).
"""

from __future__ import annotations

import json
import threading
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from evidence_mapper import __version__
from evidence_mapper.acquisition.text import NORMALIZATION
from evidence_mapper.annotate.models import Kind, Locator
from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.evaluation.extraction import (
    CommentExtraction,
    ScoredItem,
    aggregate,
    score_extraction,
)
from evidence_mapper.extraction.chunk import CHUNKER_VERSION, MAX_CHARS, Chunk, chunk_task
from evidence_mapper.extraction.schemas import E1Output, occurrence_id
from evidence_mapper.extraction.spans import SPAN_VERIFIER_VERSION, locate, locators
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
from evidence_mapper.runs.baseline import DevContext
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
from evidence_mapper.runs.report import attach_reports, write_report
from evidence_mapper.runs.select import Guard, Metric, OptionScores
from evidence_mapper.split.manifest import GitInfo, git_info

STAGE = "e1"
VARIANT = "BC"  # E1 is shared by variants B and C
REASONING_EFFORT = "low"  # plan R1
PHASES = ("r1", "e1-revisions")
PILOT_PHASE = "pilot"  # FR-16: scored, never a rule option
LONG_LETTERS = ("EPA-HQ-OW-2023-0222-0313", "EPA-HQ-OW-2023-0222-0338")
SCHEMA_VALIDITY_MIN = 0.99
EXACT_SPANS_MIN = 0.95
INFRA_ERRORS = frozenset({"transport", "throttled"})


class E1Prediction(BaseModel):
    """One located occurrence. Holds model text: work dir only."""

    occurrence_id: str
    comment_id: str
    chunk_id: str
    kind: Kind
    task_start: int
    task_end: int
    spans: list[Locator]
    span_status: str
    output: dict[str, Any]


@dataclass
class Spend:
    """Measured spend shared by the models of one invocation, against the approved budget."""

    budget_usd: Decimal
    prices: PriceFile
    spent: Decimal = Decimal(0)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def may_call(self, model_id: str, input_tokens: int, max_output_tokens: int) -> bool:
        p = self.prices.price(model_id)
        worst = cost_mod.cost_of(
            input_tokens, max_output_tokens, p.input_usd_per_million, p.output_usd_per_million
        )
        with self.lock:
            return self.spent + worst <= self.budget_usd

    def add(self, record: CallRecord) -> None:
        with self.lock:
            self.spent += cost_mod.measured_cost([record], self.prices)


@dataclass
class ChunkResult:
    chunk: Chunk
    record: CallRecord | None  # None: not called (budget stop)
    output: E1Output | None
    attempt_notes: list[dict[str, Any]]


def request_for(model_id: str, prompt: Prompt, text: str, chunk: Chunk, cap: int) -> ModelRequest:
    return ModelRequest(
        model_id=model_id,
        prompt_id=prompt.prompt_id,
        system_prompt=prompt.system,
        instructions=prompt.instructions,
        data_blocks=[DataBlock(block_id=chunk.chunk_id, text=text)],
        max_output_tokens=cap,
        reasoning_effort=REASONING_EFFORT,
    )


def call_chunks(
    client: ModelClient,
    tasks: list[BuiltTask],
    model_id: str,
    prompt: Prompt,
    cap: int,
    issue_ids: list[str],
    spend: Spend,
) -> list[ChunkResult]:
    out: list[ChunkResult] = []
    aborted = False
    for task in tasks:
        for chunk in chunk_task(task):
            text = task.text[chunk.task_start : chunk.task_end]
            request = request_for(model_id, prompt, text, chunk, cap)
            user = render_user_message(prompt.instructions, request.data_blocks)
            tin = cost_mod.tokens_for(len(prompt.system) + len(user))
            if aborted or not spend.may_call(model_id, tin, cap):
                out.append(ChunkResult(chunk, None, None, []))
                continue
            result = client.call(request, E1Output, context={"issue_ids": issue_ids})
            spend.add(result.record)
            if result.record.error in INFRA_ERRORS:
                aborted = True
            out.append(
                ChunkResult(
                    chunk,
                    result.record,
                    result.output,
                    [n.model_dump(mode="json") for n in result.attempt_notes],
                )
            )
    return out


@dataclass
class Located:
    predictions: list[E1Prediction]
    statuses: Counter[str]
    evidence_statuses: Counter[str]


def locate_outputs(tasks: list[BuiltTask], results: list[ChunkResult]) -> Located:
    by_comment = {t.record.comment_id: t for t in tasks}
    preds: list[E1Prediction] = []
    statuses: Counter[str] = Counter()
    ev_statuses: Counter[str] = Counter()
    for r in results:
        if r.output is None:
            continue
        task = by_comment[r.chunk.comment_id]
        text = task.text[r.chunk.task_start : r.chunk.task_end]
        after: int | None = None
        for occ in r.output.occurrences:
            m = locate(occ.quote, text, offset=r.chunk.task_start, after=after)
            statuses[m.status] += 1
            for ev in occ.evidence:
                if ev.quote:
                    ev_statuses[locate(ev.quote, text, offset=r.chunk.task_start).status] += 1
            if m.task_start is None or m.task_end is None:
                continue
            after = m.task_start
            preds.append(
                E1Prediction(
                    occurrence_id=occurrence_id(
                        task.record.comment_id, m.task_start, m.task_end, NORMALIZATION
                    ),
                    comment_id=task.record.comment_id,
                    chunk_id=r.chunk.chunk_id,
                    kind=occ.kind,
                    task_start=m.task_start,
                    task_end=m.task_end,
                    spans=locators(m.task_start, m.task_end, task.record.segments),
                    span_status=m.status,
                    output=occ.model_dump(mode="json"),
                )
            )
    return Located(preds, statuses, ev_statuses)


def _rate(num: int, den: int) -> float:
    return num / den if den else 0.0


def options(
    model_id: str,
    results: list[CommentExtraction],
    schema_validity: float,
    exact_spans: float,
    measured_usd: Decimal,
    format_only: bool,
) -> dict[str, list[dict[str, Any]]]:
    """R1 and R2 options for this run (one model, one prompt)."""
    agg = aggregate(results)
    without = aggregate(results, exclude=LONG_LETTERS)
    deciding = Metric(
        value=agg.recall.p,
        n=agg.recall.n,
        units={r.comment_id: r.gold for r in results if r.gold},
        unit_kind="comment",
    )
    floors = {
        "schema_validity": (schema_validity, SCHEMA_VALIDITY_MIN),
        "exact_spans": (exact_spans, EXACT_SPANS_MIN),
    }
    precision = Guard(value=agg.precision.p or 0.0, n=agg.precision.n, kind="margin")
    common = {
        "name": model_id,
        "deciding": deciding,
        "floors": floors,
        "without_long_letters": without.recall.p,
        "cost_usd": measured_usd,
        "schema_validity": schema_validity,
    }
    r1 = OptionScores(**common, guards={"extraction_precision": precision})
    r2 = OptionScores(
        **common,
        guards={
            "extraction_precision": precision,
            "kind_accuracy": Guard(
                value=agg.kind_accuracy.p or 0.0, n=agg.kind_accuracy.n, kind="margin"
            ),
        },
        format_only=format_only,
    )
    return {"R1": [r1.model_dump(mode="json")], "R2": [r2.model_dump(mode="json")]}


@dataclass
class E1RunResult:
    run_id: str
    model_id: str
    records: list[CallRecord]
    not_called: int
    measured_usd: Decimal
    report_hashes: dict[str, str]


def run_model(
    *,
    ctx: DevContext,
    adapter: ModelAdapter,
    model_id: str,
    cap: int,
    prompt: Prompt,
    prices: PriceFile,
    spend: Spend,
    phase: str,
    estimated_usd: Decimal,
    format_only: bool = False,
    git: GitInfo | None = None,
    extra_versions: dict[str, str] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> E1RunResult:
    """`git` is taken once per invocation, before any call: models run in parallel, and a
    manifest another model has already written would otherwise read as a dirty tree.

    In the `pilot` phase (FR-16) the run is scored but its report holds no rule options.
    `extra_versions` go into the manifest's versions (the pilot records its frozen file)."""
    if phase not in (*PHASES, PILOT_PHASE):
        raise ValueError(
            f"E1 runs are in phase {' or '.join((*PHASES, PILOT_PHASE))}, not {phase!r}"
        )
    started, t0 = now(), time.monotonic()
    client = ModelClient(adapter)
    results = call_chunks(client, ctx.tasks, model_id, prompt, cap, ctx.issues.choices(), spend)
    finished = now()
    label = f"{model_id.split('.', 1)[-1]}-{prompt.name}-v{prompt.version}"
    run_id = make_run_id("e1", label, started)
    records = [r.record for r in results if r.record is not None]
    not_called = sum(1 for r in results if r.record is None)
    located = locate_outputs(ctx.tasks, results)

    work = run_work_dir(ctx.data_dir, run_id)
    work.mkdir(parents=True, exist_ok=True)
    (work / "e1-outputs.json").write_text(
        json.dumps(
            {
                "chunks": [
                    {
                        "chunk_id": r.chunk.chunk_id,
                        "called": r.record is not None,
                        "output": r.output.model_dump(mode="json") if r.output else None,
                        "attempts": r.attempt_notes,
                    }
                    for r in results
                ],
                "predictions": [p.model_dump(mode="json") for p in located.predictions],
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    write_call_records(ctx.data_dir, run_id, records)

    gold = [
        ScoredItem(
            occurrence_id=o.occurrence_id, comment_id=o.comment_id, kind=o.kind, spans=o.spans
        )
        for o in ctx.gold.occurrences.values()
    ]
    preds = [
        ScoredItem(
            occurrence_id=p.occurrence_id, comment_id=p.comment_id, kind=p.kind, spans=p.spans
        )
        for p in located.predictions
    ]
    per_comment = score_extraction(gold, preds, ctx.pages, list(ctx.selection.comment_ids))
    quotes = sum(located.statuses.values())
    exact = located.statuses["exact"] + located.statuses["ambiguous"]
    validity = _rate(sum(1 for r in records if r.schema_valid), len(results))
    exact_rate = _rate(exact, quotes)
    measured = cost_mod.measured_cost(records, prices)
    infra = sum(1 for r in records if r.error in INFRA_ERRORS)
    complete = not_called == 0 and infra == 0

    git = git or git_info()
    manifest = RunManifest(
        run_id=run_id,
        phase=phase,
        stage=STAGE,
        variant=VARIANT,
        inputs=inputs_for(
            ctx.data_dir, ctx.freeze, ctx.index, ctx.selection, ctx.rubric, ctx.issues
        ),
        design=ctx.design,
        code=CodeInfo(
            commit=git.code_commit, worktree_clean=git.worktree_clean, tool_version=__version__
        ),
        prompts=[Hashed(id=prompt.prompt_id, sha256=prompt.sha256)],
        model=ModelInfo(
            model_id=model_id,
            adapter=adapter.name,
            parameters=dict(records[0].parameters) if records else {},
        ),
        versions={
            "chunker": CHUNKER_VERSION,
            "chunk_max_chars": str(MAX_CHARS),
            "span_verifier": SPAN_VERIFIER_VERSION,
            "normalization": NORMALIZATION,
            **(extra_versions or {}),
        },
        calls=call_stats(records),
        counts={
            "chunks": len(results),
            "chunks_not_called": not_called,
            "infrastructure_errors": infra,
            "predictions": len(located.predictions),
            "gold_occurrences": len(gold),
            **{f"spans_{k}": v for k, v in sorted(located.statuses.items())},
            **{f"evidence_spans_{k}": v for k, v in sorted(located.evidence_statuses.items())},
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
            f"E1 on dev ({phase}); max output tokens {cap} (R8a); budget_usd is the "
            "invocation's, shared by its models"
            + (
                ""
                if complete
                else f"; INCOMPLETE: {infra} infrastructure errors, {not_called} chunks not "
                "called (budget stop or infrastructure error)"
            )
        ),
    )
    write_manifest(ctx.data_dir, manifest)
    scores: dict[str, Any] = {
        "complete": complete,
        "schema_validity": validity,
        "exact_spans": exact_rate,
        "span_statuses": dict(located.statuses),
        "evidence_span_statuses": dict(located.evidence_statuses),
        "extraction": aggregate(per_comment).model_dump(mode="json"),
        "extraction_without_long_letters": aggregate(per_comment, exclude=LONG_LETTERS).model_dump(
            mode="json"
        ),
        "per_comment": [r.model_dump(mode="json") for r in per_comment],
    }
    if complete and phase != PILOT_PHASE:
        scores["selection"] = options(
            model_id, per_comment, validity, exact_rate, measured, format_only
        )
    hashes = write_report(ctx.data_dir, run_id, "report", scores)
    attach_reports(ctx.data_dir, run_id, hashes)
    return E1RunResult(run_id, model_id, records, not_called, measured, hashes)
