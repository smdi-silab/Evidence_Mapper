"""`evidence-mapper models …` (spec 007). Model access, shortlist and output schemas.

Terminal output holds IDs, counts, prices, costs and paths only (SP-01; ADR 0022 item 9).
`list` and `access-check` make read-only Bedrock control-plane calls: they never invoke a
model, cost nothing and change nothing in the account.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated

import typer

from evidence_mapper.config import Settings
from evidence_mapper.models import output_schemas
from evidence_mapper.models.bedrock import CLOSED_WEIGHT_PROVIDERS, BedrockAdapter, BedrockCatalog
from evidence_mapper.models.client import ModelAdapter
from evidence_mapper.models.prices import PriceError, load_prices, runs_manifest_dir
from evidence_mapper.models.shortlist import (
    SHORTLIST_FILE,
    AccessRecord,
    AccessResult,
    ShortlistError,
    access_record_name,
    load_shortlist,
)

models_app = typer.Typer(
    help="Model output schemas, shortlist, access checks and smoke test (spec 007).",
    no_args_is_help=True,
)

ACCESS_CALLS = ["bedrock:GetFoundationModel", "bedrock:GetFoundationModelAvailability"]
NOT_CHECKED = [
    "IAM permission for bedrock:InvokeModel / bedrock:Converse: no read-only check is "
    "available to this user; the first approved smoke test (T15) shows it",
]


def _fail(err: Exception | str, code: int = 1) -> typer.Exit:
    typer.echo(str(err), err=True)
    return typer.Exit(code=code)


def _aws_error(err: Exception) -> typer.Exit:
    """The error code or class only: AWS messages can carry account details."""
    from botocore.exceptions import ClientError

    if isinstance(err, ClientError):
        code = err.response.get("Error", {}).get("Code", "Unknown")
        return _fail(f"Bedrock refused the read-only call: {code}")
    return _fail(f"Bedrock call failed: {type(err).__name__}")


def _catalog(settings: Settings) -> BedrockCatalog:
    return BedrockCatalog.from_settings(settings.aws_profile, settings.aws_region)


def _shortlist_ids(settings: Settings) -> list[str]:
    path = runs_manifest_dir(settings.data_dir) / SHORTLIST_FILE
    try:
        return load_shortlist(path).model_ids
    except ShortlistError:
        return []


@models_app.command("embed-download")
def embed_download_command(ctx: typer.Context) -> None:
    """Fetch the pinned embedding model once (FR-10): a public Hugging Face download, no
    comment data sent. Every run after this loads it offline. Needs the `embed` extra."""
    from evidence_mapper.retrieval import embed as embed_mod

    settings: Settings = ctx.obj
    try:
        path = embed_mod.download(settings.hf_cache)
        embedder = embed_mod.BgeEmbedder(settings.hf_cache)
    except embed_mod.EmbedError as err:
        raise _fail(err) from None
    info = embedder.info
    typer.echo(f"{info.name}@{info.revision[:12]}: {info.dimensions} dimensions, at {path}")


@models_app.command("schemas")
def schemas_command() -> None:
    """Export the model output JSON Schemas to pipeline/schemas/ (ADR 0009)."""
    for path in output_schemas.export_schemas():
        typer.echo(f"wrote {path.relative_to(output_schemas.REPO_ROOT)}")


@models_app.command("list")
def list_command(
    ctx: typer.Context,
    show_all: Annotated[
        bool, typer.Option("--all", help="Include providers with no published weights.")
    ] = False,
) -> None:
    """Text models offered on demand in the region (read-only). IDs only, no prices.

    Providers with no published weights are left out unless --all. The rest are candidates
    for open weights: the shortlist records each model's license and weights as checked.
    """
    from botocore.exceptions import BotoCoreError, ClientError

    settings: Settings = ctx.obj
    try:
        models = _catalog(settings).text_models_on_demand()
    except (BotoCoreError, ClientError) as err:
        raise _aws_error(err) from None
    shortlisted = set(_shortlist_ids(settings))
    shown = [m for m in models if show_all or m.provider not in CLOSED_WEIGHT_PROVIDERS]
    typer.echo(f"{'':2}{'model ID':<44} {'provider':<14} {'lifecycle':<9} name")
    for m in shown:
        mark = "* " if m.model_id in shortlisted else "  "
        typer.echo(f"{mark}{m.model_id:<44} {m.provider:<14} {m.lifecycle:<9} {m.name}")
    typer.echo(
        f"{len(shown)} of {len(models)} on-demand text models in {settings.aws_region}"
        + ("" if show_all else f"; left out: {', '.join(sorted(CLOSED_WEIGHT_PROVIDERS))}")
        + ("; * shortlisted" if shortlisted else "")
    )


@models_app.command("access-check")
def access_check_command(
    ctx: typer.Context,
    model_ids: Annotated[
        list[str] | None, typer.Argument(help="Bedrock model IDs (default: the shortlist).")
    ] = None,
    write: Annotated[
        bool,
        typer.Option("--write", help="Record the result in data/manifests/runs/ (committed)."),
    ] = False,
) -> None:
    """Whether each model can be invoked on demand, without invoking it (read-only).

    Exit code 0 when every model is invocable, 3 when any needs enabling: enabling changes
    the account and needs the lead's approval in the session (T14).
    """
    from botocore.exceptions import BotoCoreError, ClientError

    settings: Settings = ctx.obj
    ids = model_ids or _shortlist_ids(settings)
    if not ids:
        raise _fail("No model IDs given and no shortlist file to take them from")
    catalog = _catalog(settings)
    results = []
    for model_id in ids:
        try:
            status = catalog.access(model_id)
        except (BotoCoreError, ClientError) as err:
            raise _aws_error(err) from None
        results.append(
            AccessResult(
                model_id=model_id,
                found=status.found,
                on_demand=status.on_demand,
                fields=status.fields,
                invocable=status.invocable,
                blockers=status.blockers,
            )
        )
        verdict = (
            "invocable" if status.invocable else "needs enabling: " + "; ".join(status.blockers)
        )
        typer.echo(f"{model_id:<44} {verdict}")
    typer.echo(f"not checked: {NOT_CHECKED[0]}")
    if write:
        record = AccessRecord(
            checked_on=date.today(),
            region=settings.aws_region,
            calls=ACCESS_CALLS,
            not_checked=NOT_CHECKED,
            results=results,
        )
        path = runs_manifest_dir(settings.data_dir) / access_record_name(record.checked_on)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(record.model_dump_json(indent=2) + "\n", encoding="utf-8")
        typer.echo(f"wrote {path}")
    if not all(r.invocable for r in results):
        raise typer.Exit(code=3)


@models_app.command("shortlist")
def shortlist_command(ctx: typer.Context) -> None:
    """Validate the committed shortlist against the price file and print it."""
    settings: Settings = ctx.obj
    runs = runs_manifest_dir(settings.data_dir)
    try:
        shortlist = load_shortlist(runs / SHORTLIST_FILE)
        prices = load_prices(runs / shortlist.price_file)
        shortlist.check_priced(prices)
    except (ShortlistError, PriceError, ValueError) as err:
        raise _fail(err) from None
    approved = (
        f"approved by {shortlist.approved_by} on {shortlist.approved_on}"
        if shortlist.approved_by
        else "NOT APPROVED"
    )
    typer.echo(
        f"shortlist {shortlist.version} ({shortlist.sha256[:12]}), {shortlist.region}, "
        f"checked {shortlist.checked_on}, {approved}"
    )
    typer.echo(f"price file {prices.version} ({prices.sha256[:12]})")
    for c in shortlist.candidates:
        p = prices.price(c.model_id)
        typer.echo(
            f"  {c.model_id:<26} {c.parameters:<44} {c.license:<11} "
            f"ctx {c.context_tokens:>7,} out {c.max_output_tokens:>6,} "
            f"${p.input_usd_per_million}/${p.output_usd_per_million} per M "
            f"weights {'yes' if c.weights_published else 'no'}"
        )


def _adapter(settings: Settings) -> ModelAdapter:
    return BedrockAdapter.from_settings(settings.aws_profile, settings.aws_region)


@models_app.command("smoke")
def smoke_command(
    ctx: typer.Context,
    split_id: Annotated[str, typer.Argument(help="Split ID, e.g. EPA-HQ-OW-2023-0222.v1.split1.")],
    budget_usd: Annotated[
        Decimal, typer.Option("--budget-usd", help="Approved budget for the whole smoke test.")
    ],
    models: Annotated[
        list[str] | None,
        typer.Option("--model", help="Shortlisted model ID (repeatable; default: all)."),
    ] = None,
    sets: Annotated[
        list[str] | None, typer.Option("--set", help="Dev set to pick the comment from.")
    ] = None,
    comment_id: Annotated[
        str | None,
        typer.Option("--comment", help="Dev comment ID (default: by rule from the set)."),
    ] = None,
    prompt_id: Annotated[str, typer.Option("--prompt", help="E1 prompt ID.")] = "e1@v1",
) -> None:
    """E1 on one dev comment's first chunk, once per model (T15). Calls Bedrock.

    Runs the dev guard, the design check and the budget gate (phase smoke) first, and calls
    nothing if any fails. Prints validity, tokens and cost only; output goes to data/work/.
    """
    from evidence_mapper.annotate.inputs import AnnotateError, load_issue_list, rubric_info
    from evidence_mapper.models import cost as cost_mod
    from evidence_mapper.models.prompts import PromptError, load_prompt
    from evidence_mapper.runs import smoke
    from evidence_mapper.runs.cli import REFUSED, gate_budget, prepare_dev_run
    from evidence_mapper.runs.design import DesignRefusal, check_design
    from evidence_mapper.split.text import SplitInputError

    settings: Settings = ctx.obj
    runs = runs_manifest_dir(settings.data_dir)
    try:
        if sets or comment_id is None:
            run = prepare_dev_run(settings.data_dir, split_id, sets or ["dev30"], None)
        else:
            run = prepare_dev_run(settings.data_dir, split_id, None, [comment_id])
    except AnnotateError as err:  # the guard's refusals
        raise _fail(err, REFUSED) from None
    except SplitInputError as err:
        raise _fail(err) from None
    try:
        design = check_design()
    except DesignRefusal as err:
        raise _fail(err, REFUSED) from None
    try:
        shortlist = load_shortlist(runs / SHORTLIST_FILE)
        prices = load_prices(runs / shortlist.price_file)
        prompt = load_prompt(prompt_id)
        issues = load_issue_list(settings.data_dir / "manifests" / "issues" / "issues.v1.json")
        rubric = rubric_info()
        item = smoke.pick_input(run.tasks, comment_id)
    except (ShortlistError, PriceError, PromptError, AnnotateError, ValueError) as err:
        raise _fail(err) from None
    by_id = {c.model_id: c for c in shortlist.candidates}
    chosen = models or shortlist.model_ids
    unknown = [m for m in chosen if m not in by_id]
    if unknown:
        raise _fail(f"Not on the shortlist: {', '.join(unknown)}", REFUSED)
    limits = {m: by_id[m].max_output_tokens for m in chosen}

    est = cost_mod.estimate(smoke.plan(limits, prompt, item), prices, smoke.assumptions())
    typer.echo(
        f"input: {item.chunk.chunk_id} ({item.chunk.length} chars; rule: {item.rule})  "
        f"prompt: {prompt.prompt_id} ({prompt.sha256[:12]})"
    )
    typer.echo(cost_mod.format_estimate(est))
    try:
        gate_budget(settings.data_dir, est, smoke.PHASE, budget_usd)
    except (cost_mod.BudgetRefusal, PriceError) as err:
        raise _fail(err, REFUSED) from None
    typer.echo(f"within budget: ${est.total_usd} <= ${budget_usd} (phase {smoke.PHASE})")

    adapter = _adapter(settings)
    by_line = {line.model_id: line.cost_usd for line in est.lines}
    total = Decimal(0)
    for model_id in chosen:
        result = smoke.run_one(
            data_dir=settings.data_dir,
            adapter=adapter,
            adapter_name=adapter.name,
            model_id=model_id,
            max_tokens=limits[model_id],
            prompt=prompt,
            item=item,
            freeze=run.freeze,
            index=run.index,
            selection=run.selection,
            rubric=rubric,
            issues=issues,
            design=design,
            prices=prices,
            budget_usd=budget_usd,
            estimated_usd=by_line[model_id],
        )
        r = result.record
        total += result.measured_usd
        typer.echo(
            f"{model_id:<26} valid={r.schema_valid} attempts={r.attempts} "
            f"error={r.error or '-'} in={r.input_tokens} out={r.output_tokens} "
            f"max_out={limits[model_id]} ms={r.latency_ms} cost=${result.measured_usd} "
            f"run={result.run_id}"
        )
    typer.echo(f"measured total: ${cost_mod.usd(total)} of ${budget_usd} approved")


@models_app.command("smoke-stages")
def smoke_stages_command(
    ctx: typer.Context,
    split_id: Annotated[str, typer.Argument(help="Split ID, e.g. EPA-HQ-OW-2023-0222.v1.split1.")],
    budget_usd: Annotated[
        Decimal | None,
        typer.Option("--budget-usd", help="Approved budget for all the calls (no default)."),
    ] = None,
    estimate_only: Annotated[
        bool, typer.Option("--estimate-only", help="Print the estimate; call nothing.")
    ] = False,
    set_name: Annotated[str, typer.Option("--set", help="Dev set with gold targets.")] = "dev30",
) -> None:
    """W, Q, P1 and P2 v1 smoke calls, one per stage per model (T16), then their R8a caps.

    Inputs by the fixed rule in `runs.stage_smoke`. Runs the dev guard, the design check and
    the budget gate (phase smoke) first, and calls nothing if any fails. Prints validity,
    tokens and cost only; output goes to data/work/. Caps go to output-limits.v1.json.
    """
    import json as json_mod

    from evidence_mapper.annotate.inputs import AnnotateError, load_issue_list, rubric_info
    from evidence_mapper.annotate.inputs import set_id as make_set_id
    from evidence_mapper.evaluation.challenge import ChallengeError, load_challenge
    from evidence_mapper.models import cost as cost_mod
    from evidence_mapper.models.limits import LIMITS_FILE, LimitsError, load_limits
    from evidence_mapper.models.prompts import PromptError, load_prompt
    from evidence_mapper.runs import stage_smoke as ss
    from evidence_mapper.runs.cli import REFUSED, gate_budget
    from evidence_mapper.runs.design import DesignRefusal, check_design
    from evidence_mapper.runs.dev_items import load_dev_gold
    from evidence_mapper.runs.guard import check_dev_only
    from evidence_mapper.split.lookup import SplitIndex
    from evidence_mapper.split.manifest import split_path
    from evidence_mapper.split.text import SplitInputError, load_freeze, splits_dir

    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    runs = runs_manifest_dir(data_dir)
    try:
        index = SplitIndex.load(split_path(splits_dir(data_dir), split_id))
        freeze = load_freeze(data_dir, index.manifest.freeze_id)
        selection = check_dev_only(data_dir, index, freeze.freeze_id, set_names=[set_name])
        gold = load_dev_gold(data_dir, freeze, index, make_set_id(freeze.freeze_id, set_name))
        challenge = load_challenge(data_dir, freeze, index, [set_name])
    except (AnnotateError, ChallengeError) as err:
        raise _fail(err, REFUSED) from None
    except SplitInputError as err:
        raise _fail(err) from None
    try:
        design = check_design()
    except DesignRefusal as err:
        raise _fail(err, REFUSED) from None
    try:
        shortlist = load_shortlist(runs / SHORTLIST_FILE)
        prices = load_prices(runs / shortlist.price_file)
        limits = load_limits(runs / LIMITS_FILE)
        prompts = {s: load_prompt(f"{s}@v1") for s in ss.STAGES}
        issues = load_issue_list(data_dir / "manifests" / "issues" / "issues.v1.json")
        rubric = rubric_info()
    except (ShortlistError, PriceError, LimitsError, PromptError, AnnotateError) as err:
        raise _fail(err) from None
    done = [s for s in ss.STAGES if s in limits.stages]
    if done:
        raise _fail(f"Caps already set for {', '.join(done)} (R8: fixed once set)", REFUSED)
    by_id = {c.model_id: c for c in shortlist.candidates}
    model_limits = {m: by_id[m].max_output_tokens for m in shortlist.model_ids}
    inputs = ss.pick_inputs(gold, challenge)
    for stage, inp in inputs.items():
        typer.echo(
            f"{stage}: {prompts[stage].prompt_id} ({prompts[stage].sha256[:12]}) "
            f"{inp.chars} chars, {len(inp.blocks)} blocks; rule: {inp.rule}"
        )
    est = cost_mod.estimate(ss.plan(model_limits, prompts, inputs), prices, ss.assumptions())
    typer.echo(cost_mod.format_estimate(est))
    if estimate_only:
        return
    try:
        gate_budget(data_dir, est, ss.PHASE, budget_usd)
    except (cost_mod.BudgetRefusal, PriceError) as err:
        raise _fail(err, REFUSED) from None
    typer.echo(f"within budget: ${est.total_usd} <= ${budget_usd} (phase {ss.PHASE})")
    assert budget_usd is not None

    adapter = _adapter(settings)
    per_call = {(line.model_id, line.stage): line.cost_usd for line in est.lines}
    total = Decimal(0)
    results: dict[str, list[ss.StageSmokeResult]] = {s: [] for s in ss.STAGES}
    for model_id in shortlist.model_ids:
        for stage in ss.STAGES:
            r = ss.run_one(
                data_dir=data_dir,
                adapter=adapter,
                adapter_name=adapter.name,
                model_id=model_id,
                max_tokens=model_limits[model_id],
                prompt=prompts[stage],
                inp=inputs[stage],
                freeze=freeze,
                index=index,
                selection=selection,
                rubric=rubric,
                issues=issues,
                challenge=challenge,
                design=design,
                prices=prices,
                budget_usd=budget_usd,
                estimated_usd=per_call.get((model_id, stage), Decimal(0)),
            )
            results[stage].append(r)
            total += r.measured_usd
            rec = r.record
            typer.echo(
                f"{stage:<3} {model_id:<26} valid={rec.schema_valid} attempts={rec.attempts} "
                f"error={rec.error or '-'} in={rec.input_tokens} out={rec.output_tokens} "
                f"largest_attempt={r.largest_attempt} cost=${r.measured_usd} run={r.run_id}"
            )
    typer.echo(f"measured total: ${cost_mod.usd(total)} of ${budget_usd} approved")

    stages = dict(limits.stages)
    for stage in ss.STAGES:
        stages[stage] = ss.stage_limits(limits, stage, inputs[stage], results[stage])
        typer.echo(f"{stage} caps (R8a): {stages[stage].caps}")
    updated = limits.model_copy(update={"stages": stages})
    updated.check()
    path = runs / LIMITS_FILE
    path.write_text(
        json_mod.dumps(updated.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8"
    )
    typer.echo(f"wrote {path}")
