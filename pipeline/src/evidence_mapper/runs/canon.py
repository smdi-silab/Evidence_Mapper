"""W and Q runs on gold dev occurrences, and R6 (spec 007 FR-9, FR-12, FR-13; plan R2, R6;
task T23).

- `tune_r6`: C's candidate pairs at M ∈ {5, 10, 20} over gold dev30 occurrences, and the
  share of gold within-issue equivalent pairs that are candidates; options for
  `run select R6`. No model calls.
- `run_stage`: one prompt (W for B, Q for C) on the chosen model over every gold dev30
  occurrence; groups scored against the dev30 gold groups; options for `run select R2`.

**Readings fixed before any scored run (2026-12-09).**
- Items are the set's adjudicated occurrences, in the `w` / `q` view (`models.items`). An
  item's issues are its primary and secondary issue; B's bucket uses the primary only
  (`whole_list`).
- **Embedding text for C's candidates is the occurrence's span text** (multi-span quotes
  joined as pass 3 showed them), the same text variant A and R4 embed. Not the normalized
  statement: span text is the same kind of input on gold and on E1 output, and A and C then
  differ only in the issue filter, not in what was embedded.
- Gold equivalent pairs are dev30's within-group pairs plus pass 3 `EQUIVALENT` group pairs;
  there are none in either raw pass 3 set, which is checked (as in R4).
- **R6**: the denominator is the gold equivalent pairs whose two occurrences share an issue
  (primary or secondary); a pair is found at M when it is among C's candidates at M (before
  the scope veto, which is part of the merge, not of retrieval). Units are gold groups.
- **R2 for W and Q**: deciding metric canonical pairwise precision (`evaluation.canon`); its
  units are the **predicted** groups (each predicted pair counted under the group that
  produced it), `unit_kind` "group", so R0's "≥ 5 distinct groups, none over 50%" applies to
  predicted groups. Guard: pairwise recall (margin), units gold groups. Schema validity =
  schema-valid calls ÷ calls; with no floor in R2's table, it is used only by the
  thin-evidence format-only path.
- Q runs at the M of the latest R6 selection, and W and Q only on the model of the latest R1
  selection (plan R2 "chosen model"); both are refused otherwise.
- Budget stop and infrastructure errors as in `run e1`: no call when measured spend plus one
  attempt at the full cap would pass the approved budget; after a `transport` or `throttled`
  error no further call is made. A run with either is incomplete: recorded, no options.

Model output goes only to the gitignored work dir; the terminal and the committed manifest
hold IDs, counts, tokens and cost (FR-12; SP-01).
"""

from __future__ import annotations

import json
import math
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from evidence_mapper import __version__
from evidence_mapper.canonicalization import merge as merge_mod
from evidence_mapper.canonicalization import pairwise, whole_list
from evidence_mapper.evaluation.canon import GoldPair, gold_equivalent_pairs, score_canon
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.client import (
    CallRecord,
    ModelAdapter,
    ModelClient,
    ModelRequest,
    render_user_message,
)
from evidence_mapper.models.items import StatementItem
from evidence_mapper.models.prices import PriceFile
from evidence_mapper.models.prompts import Prompt
from evidence_mapper.retrieval.embed import Embedder, EmbedderInfo, Vector
from evidence_mapper.retrieval.topk import RetrievalItem, candidates_by_k
from evidence_mapper.runs.baseline import DevContext, TuneResult, _finish, _no_equivalent_labels
from evidence_mapper.runs.e1 import INFRA_ERRORS, Spend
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
from evidence_mapper.runs.select import R6_GRID, Guard, Metric, OptionScores, load_selections
from evidence_mapper.split.manifest import GitInfo, git_info

PHASE = "phase5"
STAGES = ("w", "q")
VARIANTS = {"w": "B", "q": "C"}
EMBED_TEXT = "span text (multi-span quotes joined), as variant A"

# Output-token assumptions for the estimate, from the T16 smoke calls (largest single attempt
# across the three models): W 718 tokens for 73 items, Q 129 tokens for one pair.
W_OUTPUT_PER_ITEM = 10
W_OUTPUT_BASE = 50
Q_OUTPUT = 129


class CanonRefusal(Exception):
    """A rule's precondition doesn't hold (no R1 or R6 selection, wrong model). No call."""


# Inputs


@dataclass
class CanonInputs:
    items: list[StatementItem]  # sorted by occurrence ID
    primary: dict[str, str]
    issues: dict[str, frozenset[str]]
    gold_pairs: list[GoldPair]

    @property
    def ids(self) -> list[str]:
        return [it.item_id for it in self.items]


def canon_inputs(ctx: DevContext) -> CanonInputs:
    _no_equivalent_labels(ctx)
    gold = ctx.gold
    oids = sorted(gold.occurrences)
    occ = gold.occurrences
    groups = {g.group_id or "": g.members for g in gold.groups.groups}
    return CanonInputs(
        items=[gold.occurrence_item(o) for o in oids],
        primary={o: occ[o].issue_primary for o in oids},
        issues={
            o: frozenset(i for i in (occ[o].issue_primary, occ[o].issue_secondary) if i)
            for o in oids
        },
        gold_pairs=gold_equivalent_pairs(groups, [], {o: occ[o].comment_id for o in oids}),
    )


def embed_items(ctx: DevContext, inp: CanonInputs, embedder: Embedder) -> dict[str, Vector]:
    return dict(zip(inp.ids, embedder.embed([ctx.gold.quotes[i] for i in inp.ids]), strict=True))


def within_issue(inp: CanonInputs) -> list[GoldPair]:
    return [p for p in inp.gold_pairs if inp.issues[p.a] & inp.issues[p.b]]


def chosen(data_dir: Path, rule: str) -> str | None:
    """The choice of the latest selection under `rule`, or None."""
    sels = [s for s in load_selections(data_dir) if s.rule == rule]
    return sels[-1].choice if sels else None


def chosen_m(data_dir: Path) -> int:
    m = chosen(data_dir, "R6")
    if m is None:
        raise CanonRefusal(
            "Q needs M from R6: run `run canon-r6`, then `run select R6`; no call was made"
        )
    return int(m)


def check_model(data_dir: Path, model_id: str) -> None:
    model = chosen(data_dir, "R1")
    if model is None:
        raise CanonRefusal("No R1 selection: W and Q run on the chosen model; no call was made")
    if model != model_id:
        raise CanonRefusal(f"R1 chose {model}, not {model_id}; no call was made")


# R6


def r6_options(inp: CanonInputs, vectors: dict[str, Vector]) -> tuple[list[OptionScores], dict]:
    pairs = within_issue(inp)
    units = Counter(p.groups[0] for p in pairs)
    retrieval = [
        RetrievalItem(item_id=it.item_id, kind=it.kind, issues=inp.issues[it.item_id], vector=v)
        for it, v in zip(inp.items, (vectors[i] for i in inp.ids), strict=True)
    ]
    by_m = candidates_by_k(retrieval, "issue_filtered", ks=R6_GRID)
    options, detail = [], {}
    for m in R6_GRID:
        found = sum(1 for p in pairs if (p.a, p.b) in by_m[m])
        value = found / len(pairs) if pairs else None
        detail[str(m)] = {"candidates": len(by_m[m]), "found": found, "of": len(pairs)}
        options.append(
            OptionScores(
                name=str(m),
                deciding=Metric(value=value, n=len(pairs), units=dict(units), unit_kind="group"),
            )
        )
    return options, detail


def tune_r6(
    ctx: DevContext, embedder: Embedder, now: Callable[[], datetime] | None = None
) -> TuneResult:
    now = now or (lambda: datetime.now(UTC))
    started, t0 = now(), time.monotonic()
    inp = canon_inputs(ctx)
    vectors = embed_items(ctx, inp, embedder)
    options, detail = r6_options(inp, vectors)
    run_id = make_run_id("canon-r6", "m", started)
    hashes = _finish(
        ctx,
        run_id,
        "canon-r6",
        started,
        t0,
        now,
        versions={
            "embedder": f"{embedder.info.name}@{embedder.info.revision}",
            "embed_text": EMBED_TEXT,
        },
        counts={
            "gold_occurrences": len(inp.items),
            "gold_equivalent_pairs": len(inp.gold_pairs),
            "gold_within_issue_pairs": len(within_issue(inp)),
            **{f"candidates_m{m}": d["candidates"] for m, d in detail.items()},
        },
        scores={"selection": {"R6": [o.model_dump(mode="json") for o in options]}, "r6": detail},
        notes="R6 on gold dev30 occurrences: C's issue-filtered candidates at M in {5, 10, 20}",
        variant="C",
    )
    return TuneResult(run_id, hashes, [])


# Estimates


def _tokens_in(request: ModelRequest) -> int:
    user = render_user_message(request.instructions, request.data_blocks)
    return cost_mod.tokens_for(len(request.system_prompt) + len(user))


def plan_w(inp: CanonInputs, prompt: Prompt, model_id: str, cap: int) -> list[cost_mod.PlannedCall]:
    by_id = {it.item_id: it for it in inp.items}
    calls = []
    for b in whole_list.buckets(inp.items, inp.primary):
        if len(b.item_ids) < 2:
            continue
        request = whole_list.request_for(model_id, prompt, b, by_id, cap)
        out = min(cap, W_OUTPUT_BASE + W_OUTPUT_PER_ITEM * len(b.item_ids))
        calls.append(
            cost_mod.PlannedCall(stage="w", input_tokens=_tokens_in(request), output_tokens=out)
        )
    return calls


def plan_q(
    inp: CanonInputs, cands: Sequence[pairwise.Candidate], prompt: Prompt, model_id: str, cap: int
) -> list[cost_mod.PlannedCall]:
    by_id = {it.item_id: it for it in inp.items}
    return [
        cost_mod.PlannedCall(
            stage="q",
            input_tokens=_tokens_in(
                pairwise.request_for(model_id, prompt, by_id[c.a], by_id[c.b], cap)
            ),
            output_tokens=min(cap, Q_OUTPUT),
        )
        for c in cands
        if not c.vetoed_by
    ]


def assumptions(stage: str) -> dict[str, str]:
    out = {"retries": "not included (reserve)"}
    if stage == "w":
        out["w_output_tokens"] = (
            f"{W_OUTPUT_BASE} + {W_OUTPUT_PER_ITEM} x bucket items, capped (T16 smoke: largest "
            "attempt 718 tokens for 73 items); one call per bucket of 2 or more"
        )
    else:
        out["q_output_tokens"] = (
            f"{Q_OUTPUT} per call (T16 smoke: largest attempt across models); one call per "
            "candidate pair without a scope veto"
        )
    return out


# Runs


class Hooks:
    """`may_call` and `after_call` for T22's functions: the shared budget stop, and no call
    after an infrastructure error (as in `run e1`)."""

    def __init__(self, spend: Spend, model_id: str) -> None:
        self.spend = spend
        self.model_id = model_id
        self.aborted = False

    def may_call(self, request: ModelRequest) -> bool:
        if self.aborted:
            return False
        return self.spend.may_call(self.model_id, _tokens_in(request), request.max_output_tokens)

    def after_call(self, record: CallRecord) -> None:
        self.spend.add(record)
        if record.error in INFRA_ERRORS:
            self.aborted = True


def _predicted_units(groups: list[list[str]]) -> dict[str, int]:
    return {g[0]: math.comb(len(g), 2) for g in groups if len(g) > 1}


def options(
    prompt: Prompt,
    groups: list[list[str]],
    inp: CanonInputs,
    validity: float,
    measured: Decimal,
    format_only: bool,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    s = score_canon(groups, inp.gold_pairs, {i: i for i in inp.ids})
    r2 = OptionScores(
        name=prompt.prompt_id,
        deciding=Metric(
            value=s.precision.p,
            n=s.precision.n,
            units=_predicted_units(groups),
            unit_kind="group",
        ),
        guards={
            "pairwise_recall": Guard(value=s.recall.p or 0.0, n=s.recall.n, kind="margin"),
        },
        cost_usd=measured,
        format_only=format_only,
        schema_validity=validity,
    )
    return {"R2": [r2.model_dump(mode="json")]}, s.model_dump(mode="json")


@dataclass
class CanonRunResult:
    run_id: str
    stage: str
    model_id: str
    records: list[CallRecord]
    not_called: int
    measured_usd: Decimal
    report_hashes: dict[str, str]


def run_stage(
    *,
    ctx: DevContext,
    adapter: ModelAdapter,
    stage: str,
    model_id: str,
    cap: int,
    prompt: Prompt,
    prices: PriceFile,
    spend: Spend,
    estimated_usd: Decimal,
    inp: CanonInputs,
    cands: Sequence[pairwise.Candidate] = (),
    m: int | None = None,
    embedder: EmbedderInfo | None = None,
    format_only: bool = False,
    git: GitInfo | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> CanonRunResult:
    if stage not in STAGES or prompt.name != stage:
        raise ValueError(f"run_stage takes w or q with its own prompt, not {stage}/{prompt.name}")
    started, t0 = now(), time.monotonic()
    client = ModelClient(adapter)
    hooks = Hooks(spend, model_id)
    work_out: dict[str, Any]
    counts: dict[str, int]
    if stage == "w":
        w = whole_list.cluster(
            client,
            inp.items,
            inp.primary,
            model_id,
            prompt,
            cap,
            may_call=hooks.may_call,
            after_call=hooks.after_call,
        )
        groups, records, not_called = w.groups, w.records, w.not_called
        counts = {
            "buckets": w.buckets,
            "singleton_buckets": w.singleton_buckets,
            "failed_calls": w.failed,
        }
        work_out = {
            "groups": groups,
            "bucket_groups": w.bucket_groups,
            "attempts": {
                k: [n.model_dump(mode="json") for n in v]
                for k, v in sorted(w.attempt_notes.items())
            },
        }
    else:
        q = pairwise.judge_and_merge(
            client,
            inp.items,
            cands,
            model_id,
            prompt,
            cap,
            may_call=hooks.may_call,
            after_call=hooks.after_call,
        )
        groups, records, not_called = q.merged.groups, q.records, q.not_called
        judged = [j for j in q.judgments.values() if j is not None]
        counts = {
            "candidates": len(cands),
            "vetoed": q.vetoed,
            "failed_calls": q.failed,
            "judged_equivalent": sum(1 for j in judged if j.equivalent),
            "judged_not_equivalent": sum(1 for j in judged if not j.equivalent),
            "unions": q.merged.unions,
            "skipped_cannot_link": q.merged.skipped_cannot_link,
        }
        work_out = {
            "groups": groups,
            "judgments": {
                f"{a}|{b}": (j.model_dump(mode="json") if j is not None else None)
                for (a, b), j in sorted(q.judgments.items())
            },
            "vetoed": {f"{c.a}|{c.b}": list(c.vetoed_by) for c in cands if c.vetoed_by},
            "attempts": {
                f"{a}|{b}": [n.model_dump(mode="json") for n in v]
                for (a, b), v in sorted(q.attempt_notes.items())
            },
        }
    finished = now()
    label = f"{model_id.split('.', 1)[-1]}-{prompt.name}-v{prompt.version}"
    run_id = make_run_id("canon", label, started)
    work = run_work_dir(ctx.data_dir, run_id)
    work.mkdir(parents=True, exist_ok=True)
    (work / "canon-outputs.json").write_text(json.dumps(work_out, indent=1) + "\n", "utf-8")
    write_call_records(ctx.data_dir, run_id, records)

    measured = cost_mod.measured_cost(records, prices)
    infra = sum(1 for r in records if r.error in INFRA_ERRORS)
    complete = not_called == 0 and infra == 0
    validity = sum(1 for r in records if r.schema_valid) / len(records) if records else 1.0
    git = git or git_info()
    versions = {
        "items_view": stage,
        "whole_list" if stage == "w" else "pairwise": (
            whole_list.WHOLE_LIST_VERSION if stage == "w" else pairwise.PAIRWISE_VERSION
        ),
    }
    if stage == "q":
        versions["merge"] = merge_mod.MERGE_VERSION
        versions["embed_text"] = EMBED_TEXT
        if embedder is not None:
            versions["embedder"] = f"{embedder.name}@{embedder.revision}"
    manifest = RunManifest(
        run_id=run_id,
        phase=PHASE,
        stage=stage,
        variant=VARIANTS[stage],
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
        k=m,
        versions=versions,
        calls=call_stats(records),
        counts={
            "gold_occurrences": len(inp.items),
            "gold_equivalent_pairs": len(inp.gold_pairs),
            "not_called": not_called,
            "infrastructure_errors": infra,
            "predicted_groups": len(groups),
            "predicted_multi_member_groups": sum(1 for g in groups if len(g) > 1),
            **counts,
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
            f"{stage.upper()} on gold dev occurrences ({PHASE}); max output tokens {cap} (R8a)"
            + (f"; M = {m} (R6)" if m is not None else "")
            + (
                ""
                if complete
                else f"; INCOMPLETE: {infra} infrastructure errors, {not_called} calls not made "
                "(budget stop or infrastructure error)"
            )
        ),
    )
    write_manifest(ctx.data_dir, manifest)
    sel, canon = options(prompt, groups, inp, validity, measured, format_only)
    scores: dict[str, Any] = {
        "complete": complete,
        "schema_validity": validity,
        "canon": {k: v for k, v in canon.items() if k not in ("predicted_pairs", "found")},
    }
    if complete:
        scores["selection"] = sel
    hashes = write_report(ctx.data_dir, run_id, "report", scores)
    attach_reports(ctx.data_dir, run_id, hashes)
    return CanonRunResult(run_id, stage, model_id, records, not_called, measured, hashes)
