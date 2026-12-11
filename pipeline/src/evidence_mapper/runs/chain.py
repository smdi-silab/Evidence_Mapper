"""Step 7 on the holdout: the variants end to end on their own output (spec 008 FR-2; plan
008 §2; design §5.1, §5.2).

On dev every stage started from gold occurrences. Here each variant runs on what it
extracted itself:

- **C** (frozen Qwen3 32B, or a shortlisted model for ablation 4): E1, then items from E1's
  located occurrences, C's issue-filtered candidates at the frozen M with the scope veto, Q,
  the merge, canonical propositions, issue-filtered top-K over propositions, and P2 with the
  deterministic scope check on the frozen K.
- **B's W** runs on C run 1's E1 items (design §5.1: "same E1 outputs"). B's P1 runs on the
  drawn pool later (spec 008 Open question 1, plan 008 §2; T7).
- **A**: sentence rules, embedding clustering at τ_eq, embeddings-alone top-K over clusters,
  rule labels. No model.
- **Ablation 1**: P1 without the scope check on C run 1's K pairs. **Ablation 2**: both
  retrieval modes are recorded for every C run (no calls). **Ablation 3** is C run 1 against
  B's W (nothing extra).

**Readings fixed here (before any holdout run).**
- An item is one located E1 occurrence (exact, ambiguous or fuzzy; rejected quotes are
  dropped, as on dev). Its quote is its task text; its issues are its primary and secondary
  issue; its statement, scope and recommendation fields come from E1's output.
- A proposition is one merged group (singletons included). Its item for P1 and P2 takes the
  first member's fields and every member's quote, the rule `DevGold.group_item` uses on dev.
  Its vector is the normalized mean of its members' vectors and its issues are the union of
  theirs (variant A builds its cluster vectors the same way).
- Retrieval ranks: a proposition pair's rank is the better of the two directions' 1-based
  positions in the neighbour lists, up to K = 50. A pair is a candidate at K when its rank is
  ≤ K, the same union-of-top-K rule as `topk.candidate_pairs`.
- Budget: each model stage is estimated exactly just before it runs (E1 from the task text;
  Q and P2 once their inputs exist) and refused if it would pass what is left of the
  invocation's approved budget. Within a stage, `Spend` stops calls as on dev.

Outputs hold model text: they go only to the gitignored work dir. Manifests hold IDs, counts,
tokens and cost (SP-01).
"""

from __future__ import annotations

import hashlib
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

from pydantic import BaseModel

from evidence_mapper import __version__
from evidence_mapper.annotate.models import Kind, Locator
from evidence_mapper.canonicalization import embed_cluster, pairwise, whole_list
from evidence_mapper.classification import pair_prompt, rules
from evidence_mapper.extraction import baseline as base
from evidence_mapper.extraction.schemas import E1Occurrence
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.client import CallRecord, ModelAdapter, ModelClient, ModelRequest
from evidence_mapper.models.items import FieldValue, StatementItem
from evidence_mapper.models.prompts import Prompt
from evidence_mapper.retrieval.embed import Embedder, Vector
from evidence_mapper.retrieval.topk import K_GRID, Mode, RetrievalItem, neighbours
from evidence_mapper.runs import e1 as e1_mod
from evidence_mapper.runs import plan as plan_mod
from evidence_mapper.runs.canon import EMBED_TEXT, Q_OUTPUT, W_OUTPUT_BASE, W_OUTPUT_PER_ITEM, Hooks
from evidence_mapper.runs.holdout import PHASE, HoldoutContext
from evidence_mapper.runs.manifest import (
    CallStats,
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
from evidence_mapper.runs.pairs import OUTPUT_TOKENS
from evidence_mapper.split.manifest import GitInfo, git_info

MODES: tuple[Mode, ...] = ("issue_filtered", "embeddings")
K_MAX = max(K_GRID)
CHAIN_FILE = "chain-outputs.json"

# Projection before E1 (an assumption, printed with the estimate): per-call measured cost of
# the dev runs on dev30 with Qwen3 32B (Q 1,625 calls $0.5556; P2 429 calls $0.2626), and
# E1's dev yield (190 located predictions from 98,437 characters of task text).
DEV_PREDICTIONS_PER_CHAR = 190 / 98_437
DEV_Q_CANDIDATES_PER_ITEM = 2_162 / 362
DEV_Q_VETO_SHARE = 537 / 2_162


class ChainRefusal(Exception):
    """A stage would pass the approved budget, or its input is missing. No call was made."""


# Outputs


class PredOcc(BaseModel):
    occurrence_id: str
    comment_id: str
    kind: Kind
    spans: list[Locator]


class ChainOutput(BaseModel):
    """One variant run on the holdout. Holds no text, but sits in the work dir with the
    model outputs it summarizes."""

    variant: str  # C, C-run2, C-run3, A, B-W, ablation-1, ablation-4:<model>
    model_id: str | None
    run_ids: dict[str, str]  # stage -> run ID
    complete: bool
    occurrences: list[PredOcc]
    propositions: dict[str, list[str]]  # proposition ID -> member occurrence IDs
    kinds: dict[str, Kind]  # proposition ID -> kind
    ranks: dict[str, dict[str, int]]  # mode -> "pa|pb" -> best rank (<= 50)
    k: int | None  # the K the labels were made at
    labels: dict[str, str | None]  # "pa|pb" -> label after any check; None: no label
    raw_labels: dict[str, str | None] = {}


def pair_key(a: str, b: str) -> str:
    return f"{a}|{b}" if a < b else f"{b}|{a}"


def write_chain(data_dir: Path, run_id: str, out: ChainOutput) -> tuple[Path, str]:
    work = run_work_dir(data_dir, run_id)
    work.mkdir(parents=True, exist_ok=True)
    path = work / CHAIN_FILE
    text = json.dumps(out.model_dump(mode="json"), indent=1, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8")
    return path, hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_chain(data_dir: Path, run_id: str) -> ChainOutput:
    path = run_work_dir(data_dir, run_id) / CHAIN_FILE
    if not path.is_file():
        raise ChainRefusal(f"No chain output for {run_id}")
    return ChainOutput.model_validate_json(path.read_text(encoding="utf-8"))


# Items and propositions


@dataclass
class Items:
    items: list[StatementItem]  # sorted by occurrence ID
    primary: dict[str, str]
    issues: dict[str, frozenset[str]]
    occurrences: list[PredOcc]

    @property
    def by_id(self) -> dict[str, StatementItem]:
        return {it.item_id: it for it in self.items}


def _fv(v: Any) -> FieldValue:
    return FieldValue(value=v.value, status=v.status.value)


def items_from_e1(ctx: HoldoutContext, preds: Sequence[e1_mod.E1Prediction]) -> Items:
    text = {t.record.comment_id: t.text for t in ctx.tasks}
    seen: set[str] = set()
    items: list[StatementItem] = []
    primary: dict[str, str] = {}
    issues: dict[str, frozenset[str]] = {}
    occs: list[PredOcc] = []
    for p in sorted(preds, key=lambda x: x.occurrence_id):
        if p.occurrence_id in seen:  # the same span from two chunks: one item
            continue
        seen.add(p.occurrence_id)
        o = E1Occurrence.model_validate(p.output)
        rec = {n: _fv(getattr(o, n)) for n in ("action", "target", "actor") if getattr(o, n)}
        items.append(
            StatementItem(
                item_id=p.occurrence_id,
                kind=o.kind,
                quotes=[text[p.comment_id][p.task_start : p.task_end]],
                statement=o.normalized_statement,
                scope={name: _fv(v) for name, v in o.scope},
                rec=rec,
            )
        )
        primary[p.occurrence_id] = o.issue_primary
        issues[p.occurrence_id] = frozenset(i for i in (o.issue_primary, o.issue_secondary) if i)
        occs.append(
            PredOcc(**p.model_dump(include={"occurrence_id", "comment_id", "kind", "spans"}))
        )
    return Items(items, primary, issues, occs)


def propositions(groups: Sequence[Sequence[str]], all_ids: Sequence[str]) -> dict[str, list[str]]:
    """Every item in exactly one proposition, singletons included; IDs by first member."""
    seen: set[str] = set()
    out: list[list[str]] = []
    for g in groups:
        members = sorted(m for m in g if m not in seen)
        seen.update(members)
        if members:
            out.append(members)
    out += [[i] for i in all_ids if i not in seen]
    out.sort(key=lambda ms: ms[0])
    return {f"p{n:04d}": ms for n, ms in enumerate(out, start=1)}


def proposition_item(
    pid: str, members: Sequence[str], by_id: dict[str, StatementItem]
) -> StatementItem:
    first = by_id[members[0]]
    return first.model_copy(
        update={"item_id": pid, "quotes": [by_id[m].quotes[0] for m in members]}
    )


def _mean(vs: Sequence[Vector]) -> Vector:
    total = [sum(x) for x in zip(*vs, strict=True)]
    norm = math.sqrt(sum(x * x for x in total)) or 1.0
    return [x / norm for x in total]


def proposition_ranks(
    props: dict[str, list[str]],
    kinds: dict[str, Kind],
    issues: dict[str, frozenset[str]],
    vectors: dict[str, Vector],
    mode: Mode,
) -> dict[str, int]:
    """'pa|pb' -> best 1-based rank over both directions, up to K_MAX."""
    items = [
        RetrievalItem(
            item_id=pid,
            kind=kinds[pid],
            issues=frozenset().union(*(issues[m] for m in ms)),
            vector=_mean([vectors[m] for m in ms]),
        )
        for pid, ms in props.items()
    ]
    nbrs = neighbours(items, mode, K_MAX)
    ranks: dict[str, int] = {}
    for a, ranked in nbrs.items():
        for r, (b, _) in enumerate(ranked, start=1):
            key = pair_key(a, b)
            ranks[key] = min(r, ranks.get(key, r))
    return ranks


def at_k(ranks: dict[str, int], k: int) -> list[tuple[str, str]]:
    out = []
    for key, r in sorted(ranks.items()):
        if r <= k:
            a, b = key.split("|")
            out.append((a, b))
    return out


# Manifests


@dataclass
class StageRun:
    stage: str
    run_id: str
    calls: int
    not_called: int
    infra_errors: int
    input_tokens: int
    output_tokens: int
    measured_usd: Decimal

    @property
    def complete(self) -> bool:
        return self.not_called == 0 and self.infra_errors == 0


def _manifest(
    ctx: HoldoutContext,
    *,
    run_id: str,
    stage: str,
    variant: str,
    model_id: str | None,
    adapter: str | None,
    prompt: Prompt | None,
    records: list[CallRecord],
    counts: dict[str, int],
    budget_usd: Decimal | None,
    estimated_usd: Decimal | None,
    started: datetime,
    t0: float,
    git: GitInfo,
    versions: dict[str, str],
    notes: str,
    thresholds: dict[str, float] | None = None,
    k: int | None = None,
) -> None:
    prices = ctx.checked.prices
    frozen = ctx.checked.frozen
    manifest = RunManifest(
        run_id=run_id,
        phase=PHASE,
        stage=stage,
        variant=variant,
        inputs=inputs_for(
            ctx.data_dir,
            ctx.freeze,
            ctx.index,
            ctx.selection.as_dev_selection(),
            ctx.checked.rubric,
            ctx.checked.issues,
        ),
        design=ctx.checked.design,
        code=CodeInfo(
            commit=git.code_commit, worktree_clean=git.worktree_clean, tool_version=__version__
        ),
        prompts=[Hashed(id=prompt.prompt_id, sha256=prompt.sha256)] if prompt else [],
        model=ModelInfo(
            model_id=model_id,
            adapter=adapter,
            parameters=dict(records[0].parameters) if records else {},
        ),
        thresholds=thresholds or {},
        k=k,
        versions={
            "frozen_config": frozen.name,
            "frozen_sha256": ctx.checked.frozen_sha256,
            **versions,
        },
        calls=call_stats(records) if records else CallStats(),
        counts=counts,
        cost=CostInfo(
            price_file_sha256=prices.sha256 if model_id else None,
            budget_usd=budget_usd,
            estimated_usd=estimated_usd,
            measured_usd=cost_mod.measured_cost(records, prices) if model_id else None,
        ),
        timings=Timings(
            started_at=started.isoformat(),
            finished_at=datetime.now(UTC).isoformat(),
            wall_ms=int(round((time.monotonic() - t0) * 1000)),
        ),
        notes=f"Holdout step 7 (spec 008; ADR 0026, design v1.1): {notes}",
    )
    write_manifest(ctx.data_dir, manifest)
    if records:
        write_call_records(ctx.data_dir, run_id, records)


def _stage_run(
    stage: str, run_id: str, records: list[CallRecord], not_called: int, prices: Any
) -> StageRun:
    return StageRun(
        stage=stage,
        run_id=run_id,
        calls=len(records),
        not_called=not_called,
        infra_errors=sum(1 for r in records if r.error in e1_mod.INFRA_ERRORS),
        input_tokens=sum(r.input_tokens for r in records),
        output_tokens=sum(r.output_tokens for r in records),
        measured_usd=cost_mod.measured_cost(records, prices),
    )


# Estimates


def _tokens_in(request: ModelRequest) -> int:
    from evidence_mapper.models.client import render_user_message

    user = render_user_message(request.instructions, request.data_blocks)
    return cost_mod.tokens_for(len(request.system_prompt) + len(user))


def plan_e1(ctx: HoldoutContext, prompt: Prompt, cap: int) -> list[cost_mod.PlannedCall]:
    return plan_mod.plan_e1(ctx.tasks, prompt, cap)


def plan_q(
    items: Items, cands: Sequence[pairwise.Candidate], model_id: str, prompt: Prompt, cap: int
) -> list[cost_mod.PlannedCall]:
    by_id = items.by_id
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


def plan_pairs(
    pairs: Sequence[pair_prompt.PairInput], model_id: str, prompt: Prompt, cap: int
) -> list[cost_mod.PlannedCall]:
    stage = pair_prompt.view_of(prompt)
    return [
        cost_mod.PlannedCall(
            stage=stage,
            input_tokens=_tokens_in(pair_prompt.request_for(model_id, prompt, p.a, p.b, cap)),
            output_tokens=min(cap, OUTPUT_TOKENS[stage]),
        )
        for p in pairs
    ]


def plan_w(items: Items, model_id: str, prompt: Prompt, cap: int) -> list[cost_mod.PlannedCall]:
    by_id = items.by_id
    calls = []
    for b in whole_list.buckets(items.items, items.primary):
        if len(b.item_ids) < 2:
            continue
        request = whole_list.request_for(model_id, prompt, b, by_id, cap)
        out = min(cap, W_OUTPUT_BASE + W_OUTPUT_PER_ITEM * len(b.item_ids))
        calls.append(
            cost_mod.PlannedCall(stage="w", input_tokens=_tokens_in(request), output_tokens=out)
        )
    return calls


def project_c(ctx: HoldoutContext, model_id: str, k: int, m: int) -> cost_mod.Estimate:
    """Before E1: E1 exactly; Q and P2 projected from dev yields (an assumption)."""
    checked = ctx.checked
    caps = {s: checked.limits.cap(s, model_id) for s in ("e1", "q", "p2")}
    calls = plan_e1(ctx, checked.prompts["e1"], caps["e1"])
    chars = sum(len(t.text) for t in ctx.tasks)
    n_items = round(chars * DEV_PREDICTIONS_PER_CHAR)
    n_q = round(n_items * DEV_Q_CANDIDATES_PER_ITEM * (1 - DEV_Q_VETO_SHARE) * (m / 10))
    n_p2 = round(n_items * k / 2)
    q_in = 2_153  # dev30 Q: 3,499,123 input tokens over 1,625 calls
    p2_in = 3_963  # dev30 P2: 1,699,938 input tokens over 429 calls
    calls += [cost_mod.PlannedCall(stage="q", input_tokens=q_in, output_tokens=Q_OUTPUT)] * n_q
    calls += [
        cost_mod.PlannedCall(stage="p2", input_tokens=p2_in, output_tokens=OUTPUT_TOKENS["p2"])
    ] * n_p2
    return cost_mod.estimate(
        {model_id: calls},
        checked.prices,
        {
            **plan_mod.e1_assumptions(),
            "projection": (
                f"Q and P2 projected, not planned: {n_items} items (dev yield 190 per 98,437 "
                f"characters), {n_q} Q calls (dev: 5.97 candidates per item at M = 10, 24.8% "
                f"vetoed), {n_p2} P2 calls (items x K / 2, an upper bound before merging), "
                "at dev30's mean input tokens per call. Each stage is estimated exactly "
                "before it runs and refused over what is left of the budget."
            ),
        },
    )


def _gate(est: cost_mod.Estimate, spend: e1_mod.Spend, stage: str) -> None:
    left = spend.budget_usd - spend.spent
    if est.total_usd > left:
        raise ChainRefusal(
            f"{stage}: estimate ${est.total_usd} exceeds what is left of the approved budget "
            f"(${cost_mod.usd(left)}); no call was made for this stage"
        )


# C (and ablation 4)


@dataclass
class ChainResult:
    output: ChainOutput
    output_path: Path
    output_sha256: str
    stages: list[StageRun]
    estimates: list[cost_mod.Estimate]


def run_c(
    *,
    ctx: HoldoutContext,
    adapter: ModelAdapter,
    embedder: Embedder,
    model_id: str,
    variant: str,
    spend: e1_mod.Spend,
    git: GitInfo | None = None,
    log: Callable[[str], None] = lambda s: None,
) -> ChainResult:
    """C end to end. Frozen prompts, M, K, caps and parameters; `model_id` is the frozen
    model, or a shortlisted one for ablation 4 (checked by the caller)."""
    checked = ctx.checked
    settings = checked.frozen.draft.settings
    k = int(settings["k"].value)
    m = int(settings["m"].value)
    prompts = checked.prompts
    caps = {s: checked.limits.cap(s, model_id) for s in ("e1", "q", "p2")}
    git = git or git_info()
    client = ModelClient(adapter)
    stages: list[StageRun] = []
    estimates: list[cost_mod.Estimate] = []
    label = model_id.split(".", 1)[-1]

    # E1
    est = cost_mod.estimate({model_id: plan_e1(ctx, prompts["e1"], caps["e1"])}, checked.prices)
    _gate(est, spend, "e1")
    estimates.append(est)
    started, t0 = datetime.now(UTC), time.monotonic()
    results = e1_mod.call_chunks(
        client, ctx.tasks, model_id, prompts["e1"], caps["e1"], checked.issues.choices(), spend
    )
    located = e1_mod.locate_outputs(ctx.tasks, results)
    e1_id = make_run_id("e1", f"holdout-{variant}-{label}", started)
    records = [r.record for r in results if r.record is not None]
    not_called = sum(1 for r in results if r.record is None)
    work = run_work_dir(ctx.data_dir, e1_id)
    work.mkdir(parents=True, exist_ok=True)
    (work / "e1-outputs.json").write_text(
        json.dumps(
            {"predictions": [p.model_dump(mode="json") for p in located.predictions]}, indent=1
        )
        + "\n",
        encoding="utf-8",
    )
    _manifest(
        ctx,
        run_id=e1_id,
        stage="e1",
        variant=variant,
        model_id=model_id,
        adapter=adapter.name,
        prompt=prompts["e1"],
        records=records,
        counts={
            "chunks": len(results),
            "chunks_not_called": not_called,
            "predictions": len(located.predictions),
            **{f"spans_{s}": n for s, n in sorted(located.statuses.items())},
        },
        budget_usd=spend.budget_usd,
        estimated_usd=est.total_usd,
        started=started,
        t0=t0,
        git=git,
        versions={"chunker": e1_mod.CHUNKER_VERSION, "span_verifier": e1_mod.SPAN_VERIFIER_VERSION},
        notes=f"E1, variant {variant}, model {model_id}",
    )
    stages.append(_stage_run("e1", e1_id, records, not_called, checked.prices))
    log(f"e1 run={e1_id} calls={len(records)} not_called={not_called}")

    items = items_from_e1(ctx, located.predictions)
    vectors = dict(
        zip(
            [it.item_id for it in items.items],
            embedder.embed([it.quotes[0] for it in items.items]),
            strict=True,
        )
    )

    # Q and the merge
    cands = pairwise.candidates(items.items, items.issues, vectors, m)
    est = cost_mod.estimate(
        {model_id: plan_q(items, cands, model_id, prompts["q"], caps["q"])}, checked.prices
    )
    _gate(est, spend, "q")
    estimates.append(est)
    started, t0 = datetime.now(UTC), time.monotonic()
    hooks = Hooks(spend, model_id)
    q = pairwise.judge_and_merge(
        client,
        items.items,
        cands,
        model_id,
        prompts["q"],
        caps["q"],
        may_call=hooks.may_call,
        after_call=hooks.after_call,
    )
    q_id = make_run_id("canon", f"holdout-{variant}-{label}-q", started)
    _manifest(
        ctx,
        run_id=q_id,
        stage="q",
        variant=variant,
        model_id=model_id,
        adapter=adapter.name,
        prompt=prompts["q"],
        records=q.records,
        counts={
            "items": len(items.items),
            "candidates": len(cands),
            "vetoed": q.vetoed,
            "failed_calls": q.failed,
            "not_called": q.not_called,
            "unions": q.merged.unions,
        },
        budget_usd=spend.budget_usd,
        estimated_usd=est.total_usd,
        started=started,
        t0=t0,
        git=git,
        versions={
            "embed_text": EMBED_TEXT,
            "embedder": f"{embedder.info.name}@{embedder.info.revision}",
        },
        notes=f"Q and merge on E1 {e1_id}, M = {m}",
    )
    stages.append(_stage_run("q", q_id, q.records, q.not_called, checked.prices))
    log(f"q   run={q_id} calls={len(q.records)} not_called={q.not_called}")

    props = propositions(q.merged.groups, [it.item_id for it in items.items])
    by_id = items.by_id
    kinds = {pid: by_id[ms[0]].kind for pid, ms in props.items()}
    ranks = {mode: proposition_ranks(props, kinds, items.issues, vectors, mode) for mode in MODES}

    # P2 on the frozen K, issue-filtered (C's retrieval)
    pairs = [
        pair_prompt.PairInput(
            pair_key(a, b),
            proposition_item(a, props[a], by_id),
            proposition_item(b, props[b], by_id),
        )
        for a, b in at_k(ranks["issue_filtered"], k)
    ]
    est = cost_mod.estimate(
        {model_id: plan_pairs(pairs, model_id, prompts["p2"], caps["p2"])}, checked.prices
    )
    _gate(est, spend, "p2")
    estimates.append(est)
    started, t0 = datetime.now(UTC), time.monotonic()
    hooks = Hooks(spend, model_id)
    c = pair_prompt.classify(
        client,
        pairs,
        model_id,
        prompts["p2"],
        caps["p2"],
        apply_scope_check=True,
        may_call=hooks.may_call,
        after_call=hooks.after_call,
    )
    p2_id = make_run_id("pairs", f"holdout-{variant}-{label}-p2", started)
    labels = {r.pair_id: (r.checked.label.value if r.checked else None) for r in c.results}
    _manifest(
        ctx,
        run_id=p2_id,
        stage="p2",
        variant=variant,
        model_id=model_id,
        adapter=adapter.name,
        prompt=prompts["p2"],
        records=c.records,
        counts={
            "propositions": len(props),
            "pairs": len(pairs),
            "failed_calls": c.failed,
            "not_called": c.not_called,
            "downgraded": c.downgraded,
            **{
                f"label_{lab}": n
                for lab, n in sorted(Counter(v for v in labels.values() if v).items())
            },
        },
        budget_usd=spend.budget_usd,
        estimated_usd=est.total_usd,
        started=started,
        t0=t0,
        git=git,
        versions={},
        notes=f"P2 with the scope check on C's issue-filtered proposition pairs at K = {k}",
        k=k,
    )
    stages.append(_stage_run("p2", p2_id, c.records, c.not_called, checked.prices))
    log(f"p2  run={p2_id} calls={len(c.records)} not_called={c.not_called}")

    out = ChainOutput(
        variant=variant,
        model_id=model_id,
        run_ids={"e1": e1_id, "q": q_id, "p2": p2_id},
        complete=all(s.complete for s in stages),
        occurrences=items.occurrences,
        propositions=props,
        kinds=kinds,
        ranks=ranks,
        k=k,
        labels=labels,
        raw_labels={r.pair_id: (r.raw.label.value if r.raw else None) for r in c.results},
    )
    path, sha = write_chain(ctx.data_dir, p2_id, out)
    return ChainResult(out, path, sha, stages, estimates)


# Ablation 1: P1 without the scope check on C run 1's pairs


def c_run_items(ctx: HoldoutContext, c1: ChainOutput) -> Items:
    """C run 1's E1 items, rebuilt from its E1 outputs (for B's W and ablation 1)."""
    path = run_work_dir(ctx.data_dir, c1.run_ids["e1"]) / "e1-outputs.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    preds = [e1_mod.E1Prediction.model_validate(p) for p in data["predictions"]]
    return items_from_e1(ctx, preds)


def run_ablation_1(
    *,
    ctx: HoldoutContext,
    adapter: ModelAdapter,
    c1: ChainOutput,
    spend: e1_mod.Spend,
    git: GitInfo | None = None,
) -> ChainResult:
    checked = ctx.checked
    model_id = checked.model_id
    k = int(checked.frozen.draft.settings["k"].value)
    prompt = checked.prompts["p1"]
    cap = checked.limits.cap("p1", model_id)
    items = c_run_items(ctx, c1)
    by_id = items.by_id
    pairs = [
        pair_prompt.PairInput(
            pair_key(a, b),
            proposition_item(a, c1.propositions[a], by_id),
            proposition_item(b, c1.propositions[b], by_id),
        )
        for a, b in at_k(c1.ranks["issue_filtered"], k)
    ]
    est = cost_mod.estimate({model_id: plan_pairs(pairs, model_id, prompt, cap)}, checked.prices)
    _gate(est, spend, "p1")
    git = git or git_info()
    started, t0 = datetime.now(UTC), time.monotonic()
    hooks = Hooks(spend, model_id)
    c = pair_prompt.classify(
        ModelClient(adapter),
        pairs,
        model_id,
        prompt,
        cap,
        apply_scope_check=False,
        may_call=hooks.may_call,
        after_call=hooks.after_call,
    )
    run_id = make_run_id("pairs", "holdout-ablation-1-p1", started)
    labels = {r.pair_id: (r.raw.label.value if r.raw else None) for r in c.results}
    _manifest(
        ctx,
        run_id=run_id,
        stage="p1",
        variant="ablation-1",
        model_id=model_id,
        adapter=adapter.name,
        prompt=prompt,
        records=c.records,
        counts={"pairs": len(pairs), "failed_calls": c.failed, "not_called": c.not_called},
        budget_usd=spend.budget_usd,
        estimated_usd=est.total_usd,
        started=started,
        t0=t0,
        git=git,
        versions={"c_run_1": c1.run_ids["p2"]},
        notes=f"Ablation 1: P1, no scope check, on C run 1's pairs at K = {k}",
        k=k,
    )
    stage = _stage_run("p1", run_id, c.records, c.not_called, checked.prices)
    out = c1.model_copy(
        update={
            "variant": "ablation-1",
            "run_ids": {**c1.run_ids, "p1": run_id},
            "complete": c1.complete and stage.complete,
            "labels": labels,
            "raw_labels": labels,
        }
    )
    path, sha = write_chain(ctx.data_dir, run_id, out)
    return ChainResult(out, path, sha, [stage], [est])


# B's W on C run 1's E1


def run_b_w(
    *,
    ctx: HoldoutContext,
    adapter: ModelAdapter,
    c1: ChainOutput,
    spend: e1_mod.Spend,
    git: GitInfo | None = None,
) -> ChainResult:
    checked = ctx.checked
    model_id = checked.model_id
    prompt = checked.prompts["w"]
    cap = checked.limits.cap("w", model_id)
    items = c_run_items(ctx, c1)
    est = cost_mod.estimate({model_id: plan_w(items, model_id, prompt, cap)}, checked.prices)
    _gate(est, spend, "w")
    git = git or git_info()
    started, t0 = datetime.now(UTC), time.monotonic()
    hooks = Hooks(spend, model_id)
    w = whole_list.cluster(
        ModelClient(adapter),
        items.items,
        items.primary,
        model_id,
        prompt,
        cap,
        may_call=hooks.may_call,
        after_call=hooks.after_call,
    )
    run_id = make_run_id("canon", "holdout-b-w", started)
    _manifest(
        ctx,
        run_id=run_id,
        stage="w",
        variant="B",
        model_id=model_id,
        adapter=adapter.name,
        prompt=prompt,
        records=w.records,
        counts={
            "items": len(items.items),
            "buckets": w.buckets,
            "singleton_buckets": w.singleton_buckets,
            "failed_calls": w.failed,
            "not_called": w.not_called,
        },
        budget_usd=spend.budget_usd,
        estimated_usd=est.total_usd,
        started=started,
        t0=t0,
        git=git,
        versions={"c_run_1_e1": c1.run_ids["e1"]},
        notes="B: W within each primary issue on C run 1's E1 items (design §5.1)",
    )
    stage = _stage_run("w", run_id, w.records, w.not_called, checked.prices)
    props = propositions(w.groups, [it.item_id for it in items.items])
    by_id = items.by_id
    out = ChainOutput(
        variant="B-W",
        model_id=model_id,
        run_ids={"e1": c1.run_ids["e1"], "w": run_id},
        complete=stage.complete,
        occurrences=items.occurrences,
        propositions=props,
        kinds={pid: by_id[ms[0]].kind for pid, ms in props.items()},
        ranks={},
        k=None,
        labels={},
    )
    path, sha = write_chain(ctx.data_dir, run_id, out)
    return ChainResult(out, path, sha, [stage], [est])


# A (no model)


def run_a(*, ctx: HoldoutContext, embedder: Embedder, git: GitInfo | None = None) -> ChainResult:
    checked = ctx.checked
    settings = checked.frozen.draft.settings
    tau_eq = float(settings["tau_eq"].value)
    tau_r = float(settings["tau_r"].value)
    lexicon = base.load_lexicon(str(settings["lexicon"].value))
    git = git or git_info()
    started, t0 = datetime.now(UTC), time.monotonic()
    preds: list[base.BaselineOccurrence] = []
    counts = base.SentenceCounts()
    for task in ctx.tasks:
        found, c = base.extract(task, lexicon)
        preds += found
        counts = counts.add(c)
    text = {t.record.comment_id: t.text for t in ctx.tasks}
    texts = {p.occurrence_id: text[p.comment_id][p.task_start : p.task_end] for p in preds}
    vectors = dict(zip(texts, embedder.embed(list(texts.values())), strict=True))
    clusters = embed_cluster.cluster(
        [(p.occurrence_id, p.kind, vectors[p.occurrence_id]) for p in preds], tau_eq
    )
    kind_of = {p.occurrence_id: p.kind for p in preds}
    props = propositions(clusters, sorted(texts))
    kinds = {pid: kind_of[ms[0]] for pid, ms in props.items()}
    no_issues = {o: frozenset() for o in texts}
    ranks = {"embeddings": proposition_ranks(props, kinds, no_issues, vectors, "embeddings")}
    pvec = {pid: _mean([vectors[m] for m in ms]) for pid, ms in props.items()}
    ptext = {pid: " ".join(texts[m] for m in ms) for pid, ms in props.items()}
    labels: dict[str, str | None] = {}
    for a, b in at_k(ranks["embeddings"], K_MAX):
        cos = sum(x * y for x, y in zip(pvec[a], pvec[b], strict=True))
        labels[pair_key(a, b)] = rules.label(cos, ptext[a], ptext[b], tau_eq, tau_r).value
    run_id = make_run_id("baseline", "holdout-a", started)
    k = int(settings["k"].value)
    _manifest(
        ctx,
        run_id=run_id,
        stage="baseline",
        variant="A",
        model_id=None,
        adapter=None,
        prompt=None,
        records=[],
        counts={
            **{key: int(v) for key, v in counts.model_dump().items()},
            "predictions": len(preds),
            "clusters": len(props),
            "candidate_pairs_k50": len(labels),
        },
        budget_usd=None,
        estimated_usd=None,
        started=started,
        t0=t0,
        git=git,
        versions={
            **base.versions(),
            "lexicon": str(settings["lexicon"].value),
            "embedder": f"{embedder.info.name}@{embedder.info.revision}",
            "linkage": embed_cluster.LINKAGE,
            "rules": rules.RULES_VERSION,
        },
        thresholds={"tau_eq": tau_eq, "tau_r": tau_r},
        k=k,
        notes="Variant A end to end; labels on every pair at K <= 50 (the frozen K is 20)",
    )
    out = ChainOutput(
        variant="A",
        model_id=None,
        run_ids={"baseline": run_id},
        complete=True,
        occurrences=[
            PredOcc(
                occurrence_id=p.occurrence_id, comment_id=p.comment_id, kind=p.kind, spans=p.spans
            )
            for p in preds
        ],
        propositions=props,
        kinds=kinds,
        ranks=ranks,
        k=k,
        labels=labels,
        raw_labels=labels,
    )
    path, sha = write_chain(ctx.data_dir, run_id, out)
    return ChainResult(out, path, sha, [], [])


# B's P1 on the drawn pool (spec 008 Open question 1; T7)


def gold_group_items(
    ctx: HoldoutContext, groups: Sequence[Any], occurrences: Sequence[Any]
) -> dict[str, StatementItem]:
    """Each gold group as P1 sees it on dev (`DevGold.group_item`): the first member's
    fields, every member's quote from the frozen text."""
    from evidence_mapper.runs.dev_items import SPAN_JOIN, _item

    pages = ctx.pages
    occ = {o.occurrence_id: o for o in occurrences}

    def quote(o: Any) -> str:
        return SPAN_JOIN.join(pages[(s.doc_id, s.page)][s.start : s.end] for s in o.spans)

    return {
        g.group_id: _item(g.group_id, occ[g.members[0]], [quote(occ[m]) for m in g.members])
        for g in groups
    }


def b_p1_pairs(
    pool_pairs: Sequence[Any], items: dict[str, StatementItem]
) -> list[pair_prompt.PairInput]:
    return [pair_prompt.PairInput(p.pair_id, items[p.a], items[p.b]) for p in pool_pairs]


def run_b_p1(
    *,
    ctx: HoldoutContext,
    adapter: ModelAdapter,
    pairs: Sequence[pair_prompt.PairInput],
    pool_sha256: str,
    spend: e1_mod.Spend,
    git: GitInfo | None = None,
) -> ChainResult:
    return run_pool_pairs(
        ctx=ctx,
        adapter=adapter,
        pairs=pairs,
        pool_sha256=pool_sha256,
        spend=spend,
        git=git,
        entry="B-P1",
        variant="B",
        stage="p1",
        scope_check=False,
        notes="B: P1 on every drawn pool pair, from the adopted reference's group text",
    )


def run_c_p2(
    *,
    ctx: HoldoutContext,
    adapter: ModelAdapter,
    pairs: Sequence[pair_prompt.PairInput],
    pool_sha256: str,
    spend: e1_mod.Spend,
    git: GitInfo | None = None,
) -> ChainResult:
    """Spec 009 plan decision 4: C's classifier (P2 with the deterministic scope check) on
    every drawn pool pair, gold text in, for conditional classification (design §6.2)."""
    return run_pool_pairs(
        ctx=ctx,
        adapter=adapter,
        pairs=pairs,
        pool_sha256=pool_sha256,
        spend=spend,
        git=git,
        entry="C-P2",
        variant="C",
        stage="p2",
        scope_check=True,
        notes=(
            "C: P2 with the scope check on every drawn pool pair, from the adopted reference's "
            "group text (spec 009, plan decision 4)"
        ),
    )


def run_pool_pairs(
    *,
    ctx: HoldoutContext,
    adapter: ModelAdapter,
    pairs: Sequence[pair_prompt.PairInput],
    pool_sha256: str,
    spend: e1_mod.Spend,
    git: GitInfo | None,
    entry: str,
    variant: str,
    stage: str,
    scope_check: bool,
    notes: str,
) -> ChainResult:
    """A frozen pair prompt on every drawn pool pair (B's P1; C's P2). Labels are after any
    scope check; with no check they equal the raw labels."""
    checked = ctx.checked
    model_id = checked.model_id
    prompt = checked.prompts[stage]
    cap = checked.limits.cap(stage, model_id)
    est = cost_mod.estimate({model_id: plan_pairs(pairs, model_id, prompt, cap)}, checked.prices)
    _gate(est, spend, stage)
    git = git or git_info()
    started, t0 = datetime.now(UTC), time.monotonic()
    hooks = Hooks(spend, model_id)
    c = pair_prompt.classify(
        ModelClient(adapter),
        pairs,
        model_id,
        prompt,
        cap,
        apply_scope_check=scope_check,
        may_call=hooks.may_call,
        after_call=hooks.after_call,
    )
    run_id = make_run_id("pairs", f"holdout-{entry.lower()}", started)
    labels = {r.pair_id: (r.checked.label.value if r.checked else None) for r in c.results}
    raw = {r.pair_id: (r.raw.label.value if r.raw else None) for r in c.results}
    _manifest(
        ctx,
        run_id=run_id,
        stage=stage,
        variant=variant,
        model_id=model_id,
        adapter=adapter.name,
        prompt=prompt,
        records=c.records,
        counts={
            "pairs": len(pairs),
            "failed_calls": c.failed,
            "not_called": c.not_called,
            **({"downgraded": c.downgraded} if scope_check else {}),
        },
        budget_usd=spend.budget_usd,
        estimated_usd=est.total_usd,
        started=started,
        t0=t0,
        git=git,
        versions={"pool_sha256": pool_sha256},
        notes=notes,
    )
    st = _stage_run(stage, run_id, c.records, c.not_called, checked.prices)
    out = ChainOutput(
        variant=entry,
        model_id=model_id,
        run_ids={stage: run_id},
        complete=st.complete,
        occurrences=[],
        propositions={},
        kinds={},
        ranks={},
        k=None,
        labels=labels,
        raw_labels=raw,
    )
    path, sha = write_chain(ctx.data_dir, run_id, out)
    return ChainResult(out, path, sha, [st], [est])
