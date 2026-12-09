"""`evidence-mapper models …` (spec 007). Model access, shortlist and output schemas.

Terminal output holds IDs, counts, prices, costs and paths only (SP-01; ADR 0022 item 9).
`list` and `access-check` make read-only Bedrock control-plane calls: they never invoke a
model, cost nothing and change nothing in the account.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

import typer

from evidence_mapper.config import Settings
from evidence_mapper.models import output_schemas
from evidence_mapper.models.bedrock import CLOSED_WEIGHT_PROVIDERS, BedrockCatalog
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
