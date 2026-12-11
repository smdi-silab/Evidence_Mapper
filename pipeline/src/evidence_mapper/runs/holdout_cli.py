"""`run holdout ...`: step 7 on the adopted holdout comments (spec 008 FR-1, FR-2; T5).

Every command runs the holdout checks first (AC-1, AC-2), prints its estimate, and refuses
over `--budget-usd`, the `holdout` phase or the ceiling (AC-3) before any call. Each variant
runs once: its entry in the committed `holdout-step7.json` (run IDs, output hashes, cost) is
written when it finishes, and a second run of the same variant is refused. Commit the new
manifests after each command: the next one refuses a dirty tree except for its own outputs.

The terminal shows run IDs, call counts, tokens and cost; never model output or scores.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import typer
from pydantic import BaseModel, ConfigDict

from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.config import REPO_ROOT, Settings
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.client import ModelAdapter
from evidence_mapper.models.prices import PriceError, runs_manifest_dir
from evidence_mapper.retrieval.embed import Embedder
from evidence_mapper.runs import chain
from evidence_mapper.runs import holdout as h
from evidence_mapper.runs.design import DesignRefusal
from evidence_mapper.runs.e1 import Spend

holdout_app = typer.Typer(
    help="Step 7 on the adopted holdout comments (spec 008). Bedrock costs money: every "
    "command prints its estimate and needs an approved --budget-usd.",
    no_args_is_help=True,
)

REFUSED = 2
SUMMARY_FILE = "holdout-step7.json"
C_RUNS = 3  # MI-07

SplitArg = Annotated[str, typer.Argument(help="Split ID, e.g. EPA-HQ-OW-2023-0222.v1.split1.")]
BudgetOption = Annotated[
    Decimal | None, typer.Option("--budget-usd", help="Approved budget for this run (no default).")
]
EstimateOnly = Annotated[
    bool, typer.Option("--estimate-only", help="Run every check and print the estimate only.")
]


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variant: str
    model_id: str | None
    run_ids: dict[str, str]
    chain_run: str  # the run ID whose work dir holds chain-outputs.json
    chain_sha256: str
    complete: bool
    calls: int
    measured_usd: Decimal
    budget_usd: Decimal | None
    finished_at: str


class Step7Summary(BaseModel):
    """Committed: IDs, hashes, counts and cost. No text, no scores."""

    model_config = ConfigDict(extra="forbid")

    frozen: str
    frozen_sha256: str
    set_id: str
    comment_ids: list[str]
    entries: dict[str, Entry] = {}


def summary_path(data_dir: Path) -> Path:
    return runs_manifest_dir(data_dir) / SUMMARY_FILE


def load_summary(data_dir: Path, ctx: h.HoldoutContext) -> Step7Summary:
    path = summary_path(data_dir)
    if path.is_file():
        s = Step7Summary.model_validate_json(path.read_text(encoding="utf-8"))
        if s.frozen_sha256 != ctx.checked.frozen_sha256 or s.comment_ids != list(
            ctx.selection.comment_ids
        ):
            raise h.HoldoutRefusal(
                f"{SUMMARY_FILE} was written for another freeze or other comments"
            )
        return s
    return Step7Summary(
        frozen=ctx.checked.frozen.name,
        frozen_sha256=ctx.checked.frozen_sha256,
        set_id=ctx.selection.set_id,
        comment_ids=list(ctx.selection.comment_ids),
    )


def record(data_dir: Path, s: Step7Summary, res: chain.ChainResult, budget: Decimal | None) -> None:
    out = res.output
    chain_run = res.output_path.parent.name
    s.entries[out.variant] = Entry(
        variant=out.variant,
        model_id=out.model_id,
        run_ids=out.run_ids,
        chain_run=chain_run,
        chain_sha256=res.output_sha256,
        complete=out.complete,
        calls=sum(x.calls for x in res.stages),
        measured_usd=sum((x.measured_usd for x in res.stages), Decimal(0)),
        budget_usd=budget,
        finished_at=datetime.now(UTC).isoformat(),
    )
    summary_path(data_dir).write_text(
        json.dumps(s.model_dump(mode="json"), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def _fail(err: Exception | str, code: int = 1) -> typer.Exit:
    typer.echo(str(err), err=True)
    return typer.Exit(code=code)


def _prepare(settings: Settings, split_id: str) -> h.HoldoutContext:
    try:
        return h.prepare(settings.data_dir, REPO_ROOT, split_id)
    except (AnnotateError, DesignRefusal) as err:
        raise _fail(err, REFUSED) from None


def _once(s: Step7Summary, variant: str) -> None:
    if variant in s.entries:
        raise _fail(
            f"{variant} has already run ({s.entries[variant].chain_run}); a second run is the "
            "lead's decision",
            REFUSED,
        )


def _c1(data_dir: Path, s: Step7Summary) -> chain.ChainOutput:
    if "C" not in s.entries:
        raise _fail("C run 1 hasn't run: `run holdout c --run 1` first", REFUSED)
    return chain.load_chain(data_dir, s.entries["C"].chain_run)


def _gate(data_dir: Path, est: cost_mod.Estimate, budget: Decimal | None, only: bool) -> bool:
    """Print the estimate; refuse over budget. True when calls may go ahead."""
    typer.echo(cost_mod.format_estimate(est))
    if only and budget is None:
        return False
    try:
        h.gate_budget(data_dir, est, budget)
    except (cost_mod.BudgetRefusal, PriceError) as err:
        raise _fail(err, REFUSED) from None
    typer.echo(f"within budget: ${est.total_usd} <= ${budget} (phase {h.PHASE})")
    return not only


def _report(res: chain.ChainResult, s: Step7Summary) -> None:
    for st in res.stages:
        typer.echo(
            f"{st.stage:<4} run={st.run_id} calls={st.calls} not_called={st.not_called} "
            f"in={st.input_tokens} out={st.output_tokens} cost=${st.measured_usd}"
        )
    e = s.entries[res.output.variant]
    typer.echo(
        f"{e.variant}: complete={e.complete} measured ${e.measured_usd}; chain output sha256 "
        f"{e.chain_sha256[:12]}; wrote {SUMMARY_FILE} (commit it with the run manifests)"
    )


def _adapter(settings: Settings) -> ModelAdapter:
    from evidence_mapper.runs.cli import CredentialsRefusal, _model_adapter

    try:
        return _model_adapter(settings)
    except CredentialsRefusal as err:
        raise _fail(err, REFUSED) from None


def _embedder(settings: Settings) -> Embedder:
    from evidence_mapper.runs.cli import _embedder as make

    return make(settings)


def _run_c(
    settings: Settings,
    split_id: str,
    variant: str,
    model_id: str | None,
    budget_usd: Decimal | None,
    estimate_only: bool,
) -> None:
    data_dir = settings.data_dir
    ctx = _prepare(settings, split_id)
    try:
        s = load_summary(data_dir, ctx)
        model = (
            h.ablation_model(data_dir, model_id, ctx.checked) if model_id else ctx.checked.model_id
        )
    except AnnotateError as err:
        raise _fail(err, REFUSED) from None
    _once(s, variant)
    draft = ctx.checked.frozen.draft
    k, m = int(draft.settings["k"].value), int(draft.settings["m"].value)
    typer.echo(
        f"variant {variant}  model {model}  comments {len(ctx.selection.comment_ids)}  "
        f"frozen {ctx.checked.frozen.name} ({ctx.checked.frozen_sha256[:12]})  K {k}  M {m}"
    )
    if not _gate(data_dir, chain.project_c(ctx, model, k, m), budget_usd, estimate_only):
        return
    assert budget_usd is not None
    spend = Spend(budget_usd=budget_usd, prices=ctx.checked.prices)
    try:
        res = chain.run_c(
            ctx=ctx,
            adapter=_adapter(settings),
            embedder=_embedder(settings),
            model_id=model,
            variant=variant,
            spend=spend,
            log=typer.echo,
        )
    except chain.ChainRefusal as err:
        raise _fail(err, REFUSED) from None
    record(data_dir, s, res, budget_usd)
    _report(res, s)


@holdout_app.command("c")
def c_command(
    ctx: typer.Context,
    split_id: SplitArg,
    run: Annotated[int, typer.Option("--run", help="1, 2 or 3 (MI-07).")] = 1,
    budget_usd: BudgetOption = None,
    estimate_only: EstimateOnly = False,
) -> None:
    """Variant C end to end with the frozen model (E1, Q and merge, retrieval, P2)."""
    if run not in range(1, C_RUNS + 1):
        raise _fail(f"--run is 1 to {C_RUNS}", REFUSED)
    variant = "C" if run == 1 else f"C-run{run}"
    _run_c(ctx.obj, split_id, variant, None, budget_usd, estimate_only)


@holdout_app.command("ablation-4")
def ablation_4_command(
    ctx: typer.Context,
    split_id: SplitArg,
    model: Annotated[str, typer.Option("--model", help="A shortlisted model, not the frozen one.")],
    budget_usd: BudgetOption = None,
    estimate_only: EstimateOnly = False,
) -> None:
    """Ablation 4: C end to end with another shortlisted model, at the frozen prompts."""
    _run_c(ctx.obj, split_id, f"ablation-4:{model}", model, budget_usd, estimate_only)


@holdout_app.command("b-w")
def b_w_command(
    ctx: typer.Context,
    split_id: SplitArg,
    budget_usd: BudgetOption = None,
    estimate_only: EstimateOnly = False,
) -> None:
    """Variant B's whole-list canonicalization (W) on C run 1's E1 items."""
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    hc = _prepare(settings, split_id)
    s = load_summary(data_dir, hc)
    _once(s, "B-W")
    c1 = _c1(data_dir, s)
    model = hc.checked.model_id
    items = chain.c_run_items(hc, c1)
    cap = hc.checked.limits.cap("w", model)
    est = cost_mod.estimate(
        {model: chain.plan_w(items, model, hc.checked.prompts["w"], cap)}, hc.checked.prices
    )
    if not _gate(data_dir, est, budget_usd, estimate_only):
        return
    assert budget_usd is not None
    try:
        res = chain.run_b_w(
            ctx=hc,
            adapter=_adapter(settings),
            c1=c1,
            spend=Spend(budget_usd=budget_usd, prices=hc.checked.prices),
        )
    except chain.ChainRefusal as err:
        raise _fail(err, REFUSED) from None
    record(data_dir, s, res, budget_usd)
    _report(res, s)


@holdout_app.command("ablation-1")
def ablation_1_command(
    ctx: typer.Context,
    split_id: SplitArg,
    budget_usd: BudgetOption = None,
    estimate_only: EstimateOnly = False,
) -> None:
    """Ablation 1: P1 without the scope check on C run 1's pairs at the frozen K."""
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    hc = _prepare(settings, split_id)
    s = load_summary(data_dir, hc)
    _once(s, "ablation-1")
    c1 = _c1(data_dir, s)
    model = hc.checked.model_id
    items = chain.c_run_items(hc, c1)
    by_id = items.by_id
    k = int(hc.checked.frozen.draft.settings["k"].value)
    pairs = [
        chain.pair_prompt.PairInput(
            chain.pair_key(a, b),
            chain.proposition_item(a, c1.propositions[a], by_id),
            chain.proposition_item(b, c1.propositions[b], by_id),
        )
        for a, b in chain.at_k(c1.ranks["issue_filtered"], k)
    ]
    cap = hc.checked.limits.cap("p1", model)
    est = cost_mod.estimate(
        {model: chain.plan_pairs(pairs, model, hc.checked.prompts["p1"], cap)}, hc.checked.prices
    )
    if not _gate(data_dir, est, budget_usd, estimate_only):
        return
    assert budget_usd is not None
    try:
        res = chain.run_ablation_1(
            ctx=hc,
            adapter=_adapter(settings),
            c1=c1,
            spend=Spend(budget_usd=budget_usd, prices=hc.checked.prices),
        )
    except chain.ChainRefusal as err:
        raise _fail(err, REFUSED) from None
    record(data_dir, s, res, budget_usd)
    _report(res, s)


@holdout_app.command("a")
def a_command(ctx: typer.Context, split_id: SplitArg) -> None:
    """Variant A end to end (no model calls, no cost)."""
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    hc = _prepare(settings, split_id)
    s = load_summary(data_dir, hc)
    _once(s, "A")
    res = chain.run_a(ctx=hc, embedder=_embedder(settings))
    record(data_dir, s, res, None)
    _report(res, s)


@holdout_app.command("b-p1")
def b_p1_command(
    ctx: typer.Context,
    split_id: SplitArg,
    budget_usd: BudgetOption = None,
    estimate_only: EstimateOnly = False,
) -> None:
    """Variant B's P1 on every drawn pool pair (spec 008 Open question 1). Needs the pool."""
    _pool_pairs(ctx, split_id, budget_usd, estimate_only, "B-P1", "p1", chain.run_b_p1)


@holdout_app.command("c-p2")
def c_p2_command(
    ctx: typer.Context,
    split_id: SplitArg,
    budget_usd: BudgetOption = None,
    estimate_only: EstimateOnly = False,
) -> None:
    """C's P2, with the scope check, on every drawn pool pair, gold text in (spec 009 plan
    decision 4: conditional classification). Needs the pool. Runs once."""
    _pool_pairs(ctx, split_id, budget_usd, estimate_only, "C-P2", "p2", chain.run_c_p2)


def _pool_pairs(
    ctx: typer.Context,
    split_id: str,
    budget_usd: Decimal | None,
    estimate_only: bool,
    entry: str,
    stage: str,
    runner: Callable[..., chain.ChainResult],
) -> None:
    from evidence_mapper.annotate import adjudicate as adj_mod
    from evidence_mapper.annotate import groups as groups_mod
    from evidence_mapper.annotate import pool as pool_mod
    from evidence_mapper.split.text import sha256_file

    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    hc = _prepare(settings, split_id)
    set_id = hc.selection.set_id
    try:
        s = load_summary(data_dir, hc)
        _once(s, entry)
        pf = pool_mod.load_pool(data_dir, set_id)
        gf = groups_mod.load_groups(data_dir, set_id)
        if gf is None:
            raise h.HoldoutRefusal("No pass 2 groups for the holdout")
        occurrences = adj_mod.load_adjudicated_occurrences(data_dir, set_id)
    except AnnotateError as err:
        raise _fail(err, REFUSED) from None
    items = chain.gold_group_items(hc, gf.groups, occurrences)
    pairs = chain.b_p1_pairs(pf.pairs, items)
    model = hc.checked.model_id
    cap = hc.checked.limits.cap(stage, model)
    est = cost_mod.estimate(
        {model: chain.plan_pairs(pairs, model, hc.checked.prompts[stage], cap)}, hc.checked.prices
    )
    if not _gate(data_dir, est, budget_usd, estimate_only):
        return
    assert budget_usd is not None
    try:
        res = runner(
            ctx=hc,
            adapter=_adapter(settings),
            pairs=pairs,
            pool_sha256=sha256_file(pool_mod.pool_path(data_dir, set_id)),
            spend=Spend(budget_usd=budget_usd, prices=hc.checked.prices),
        )
    except chain.ChainRefusal as err:
        raise _fail(err, REFUSED) from None
    record(data_dir, s, res, budget_usd)
    _report(res, s)
