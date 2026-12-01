"""Command-line entry point: `evidence-mapper`."""

import logging
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from evidence_mapper import __version__
from evidence_mapper.acquisition import manual_pdfs, report
from evidence_mapper.acquisition.regulations_gov import ResponseCache
from evidence_mapper.acquisition.shortlist import DEFAULT_TITLE_EXCLUDES, ShortlistOptions
from evidence_mapper.config import REQUIRED_FIELDS, MissingSettingError, Settings
from evidence_mapper.log import configure_logging

logger = logging.getLogger(__name__)

app = typer.Typer(
    name="evidence-mapper",
    help="Regulatory Evidence Mapper: feasibility-spike pipeline.",
    no_args_is_help=True,
    add_completion=False,
)
config_app = typer.Typer(help="Inspect configuration.", no_args_is_help=True)
app.add_typer(config_app, name="config")


def _print_version(value: bool) -> None:
    if value:
        typer.echo(f"evidence-mapper {__version__}")
        raise typer.Exit()


@app.callback()
def root(
    ctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_print_version,
            is_eager=True,
            help="Show the package version and exit.",
        ),
    ] = False,
) -> None:
    """Regulatory Evidence Mapper: feasibility-spike pipeline."""
    settings = Settings()
    configure_logging(settings)
    ctx.obj = settings


@config_app.command("check")
def config_check(ctx: typer.Context) -> None:
    """List each setting as set or not set. Exit 1 if a required one is missing.

    Values are shown only for settings that aren't secret.
    """
    settings: Settings = ctx.obj
    width = max(len(name) for name in Settings.env_names())
    for field in Settings.model_fields:
        value = getattr(settings, field)
        if value is None:
            shown = "not set"
        elif Settings.is_secret(field):
            shown = "set"
        else:
            shown = str(value)
        typer.echo(f"{Settings.env_name(field):<{width}}  {shown}")

    missing = settings.missing(*REQUIRED_FIELDS)
    logger.info(
        "config check: %d settings, %d required missing", len(Settings.model_fields), len(missing)
    )
    if missing:
        typer.echo(f"Missing required setting(s): {', '.join(missing)}", err=True)
        raise typer.Exit(code=1)
    typer.echo("All required settings are set.")


class OnRateLimit(StrEnum):
    stop = "stop"
    wait = "wait"


DATE_FORMATS = ["%Y-%m-%d"]
DEFAULTS = ShortlistOptions()
DEFAULT_POSTED_FROM = datetime.combine(DEFAULTS.posted_from, datetime.min.time())
DEFAULT_POSTED_TO = datetime.combine(DEFAULTS.posted_to, datetime.min.time())
DEFAULT_ON_RATE_LIMIT = OnRateLimit(DEFAULTS.on_rate_limit)


@app.command("shortlist")
def shortlist(
    ctx: typer.Context,
    posted_from: Annotated[
        datetime,
        typer.Option(
            formats=DATE_FORMATS,
            show_default=str(DEFAULTS.posted_from),
            help="Earliest final-rule posted date (YYYY-MM-DD).",
        ),
    ] = DEFAULT_POSTED_FROM,
    posted_to: Annotated[
        datetime,
        typer.Option(
            formats=DATE_FORMATS,
            show_default=str(DEFAULTS.posted_to),
            help="Latest final-rule posted date (YYYY-MM-DD).",
        ),
    ] = DEFAULT_POSTED_TO,
    min_comments: Annotated[
        int, typer.Option(min=0, help="Fewest posted comments for a candidate.")
    ] = DEFAULTS.min_comments,
    max_comments: Annotated[
        int, typer.Option(min=0, help="Most posted comments for a candidate.")
    ] = DEFAULTS.max_comments,
    top: Annotated[
        int, typer.Option(min=0, help="How many ranked dockets get the comment sample.")
    ] = DEFAULTS.top,
    sample_comments: Annotated[
        int, typer.Option(min=0, help="Comments sampled per top docket.")
    ] = DEFAULTS.sample_comments,
    sample_pdfs: Annotated[
        int, typer.Option(min=0, help="PDFs checked for a text layer per top docket.")
    ] = DEFAULTS.sample_pdfs,
    max_pdf_mb: Annotated[
        float, typer.Option(min=0.001, help="Skip PDFs larger than this (MB).")
    ] = DEFAULTS.max_pdf_mb,
    budget: Annotated[
        int, typer.Option(min=0, help="Most API requests this run may make.")
    ] = DEFAULTS.budget,
    min_interval: Annotated[
        float, typer.Option(min=0, help="Seconds between API requests.")
    ] = DEFAULTS.min_interval,
    rate_limit_reserve: Annotated[
        int, typer.Option(min=0, help="Stop when X-RateLimit-Remaining falls to this.")
    ] = DEFAULTS.rate_limit_reserve,
    on_rate_limit: Annotated[
        OnRateLimit, typer.Option(help="On HTTP 429: stop the run, or wait and retry.")
    ] = DEFAULT_ON_RATE_LIMIT,
    seed: Annotated[int, typer.Option(help="Seed for the comment and PDF samples.")] = (
        DEFAULTS.seed
    ),
    exclude_title: Annotated[
        list[str] | None,
        typer.Option(
            help="Extra title pattern (regular expression) to exclude. Repeatable.",
        ),
    ] = None,
    no_default_excludes: Annotated[
        bool,
        typer.Option(
            "--no-default-excludes",
            help="Drop the built-in title exclusions: " + ", ".join(DEFAULT_TITLE_EXCLUDES),
        ),
    ] = False,
) -> None:
    """Shortlist candidate EPA dockets from Regulations.gov (read-only, spec 003).

    Writes shortlist.jsonl, summary.md and run.json under
    data/manifests/shortlist/<run-id>/. API responses are cached under data/cache/, so a
    rerun continues where a stopped run left off without repeating requests.
    """
    settings: Settings = ctx.obj
    try:
        settings.require("regulations_gov_api_key")
    except MissingSettingError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(code=1) from None
    assert settings.regulations_gov_api_key is not None

    patterns = ([] if no_default_excludes else list(DEFAULT_TITLE_EXCLUDES)) + list(
        exclude_title or []
    )
    try:
        options = ShortlistOptions(
            posted_from=posted_from.date(),
            posted_to=posted_to.date(),
            min_comments=min_comments,
            max_comments=max_comments,
            top=top,
            sample_comments=sample_comments,
            sample_pdfs=sample_pdfs,
            max_pdf_mb=max_pdf_mb,
            seed=seed,
            budget=budget,
            min_interval=min_interval,
            rate_limit_reserve=rate_limit_reserve,
            on_rate_limit=on_rate_limit.value,
            exclude_title_patterns=patterns,
        )
    except ValidationError as err:
        typer.echo(f"Invalid options: {err.error_count()} error(s)", err=True)
        raise typer.Exit(code=2) from None
    if options.posted_from > options.posted_to or options.min_comments > options.max_comments:
        typer.echo("Invalid options: a range has its lower bound above its upper bound", err=True)
        raise typer.Exit(code=2)

    # httpx logs every request URL at INFO; the client already logs path, status and timing.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        _, paths, record = report.run_and_report(
            settings.regulations_gov_api_key.get_secret_value(),
            options,
            settings.data_dir,
            progress=typer.echo,
        )
    except Exception as err:
        logger.exception("shortlist failed: %s", type(err).__name__)
        typer.echo(f"shortlist failed: {type(err).__name__}", err=True)
        raise typer.Exit(code=1) from None

    use = record.request_use
    typer.echo(f"API requests: {use.requests_used} of {use.budget} ({use.cache_hits} cached)")
    typer.echo(f"Attachment downloads: {use.downloads}")
    typer.echo(f"Ranked dockets: {record.ranked}")
    if record.stopped_early:
        typer.echo(
            f"Stopped early: {record.stop_reason}. "
            "Rerun the same command later to continue from the cache."
        )
    else:
        typer.echo("Complete: every phase finished.")
    for path in (paths.summary, paths.shortlist, paths.run):
        typer.echo(f"Wrote {path}")


def _run_dir(settings: Settings, run: str | None) -> Path:
    shortlist_dir = settings.data_dir / "manifests" / "shortlist"
    try:
        run_dir = shortlist_dir / run if run else manual_pdfs.latest_complete_run(shortlist_dir)
    except FileNotFoundError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(code=1) from None
    if not (run_dir / "run.json").exists():
        typer.echo(f"No shortlist run at {run_dir}", err=True)
        raise typer.Exit(code=1)
    return run_dir


MANUAL_PDF_DIR = "manual_pdfs"


@app.command("shortlist-pdfs")
def shortlist_pdfs(
    ctx: typer.Context,
    run: Annotated[
        str | None, typer.Option(help="Run ID (default: the latest complete run).")
    ] = None,
    docket: Annotated[
        list[str] | None,
        typer.Option(help="Docket ID to list. Repeatable (default: every sampled docket)."),
    ] = None,
) -> None:
    """List the URLs of the PDFs a shortlist run selected, for download in a browser.

    Reads the response cache only: no API key and no network requests (spec 003, FR-5a).
    Writes pdf_urls.md to the run folder.
    """
    settings: Settings = ctx.obj
    run_dir = _run_dir(settings, run)
    data = manual_pdfs.load_run(run_dir)
    rows = [r for r in data.rows if r.sample is not None]
    if docket:
        unknown = sorted(set(docket) - {r.docket_id for r in rows})
        if unknown:
            typer.echo(f"Not sampled in {run_dir.name}: {', '.join(unknown)}", err=True)
            raise typer.Exit(code=1)
        rows = [r for r in rows if r.docket_id in docket]
    cache = ResponseCache(settings.data_dir / "cache" / "regulations_gov")
    try:
        listed = [manual_pdfs.list_pdfs(r, data.options, cache) for r in rows]
    except manual_pdfs.CacheMiss as err:
        typer.echo(f"Cache incomplete for {err}; rerun `shortlist` first.", err=True)
        raise typer.Exit(code=1) from None
    folder = settings.data_dir / MANUAL_PDF_DIR
    try:
        shown = str(folder.relative_to(settings.data_dir.parent))
    except ValueError:
        shown = str(folder)
    path = run_dir / manual_pdfs.PDF_URLS_MD
    path.write_text(manual_pdfs.render_pdf_list(run_dir.name, listed, shown), encoding="utf-8")
    total = sum(len(d.selected) for d in listed)
    typer.echo(f"{total} PDFs from {len(listed)} dockets")
    typer.echo(f"Wrote {path}")


@app.command("measure-pdfs")
def measure_pdfs(
    ctx: typer.Context,
    run: Annotated[
        str | None, typer.Option(help="Run ID (default: the latest complete run).")
    ] = None,
    folder: Annotated[
        Path | None,
        typer.Option(help="Folder with one sub-folder per docket (default: data/manual_pdfs)."),
    ] = None,
) -> None:
    """Measure the text layer of hand-downloaded PDFs and add the figures to a shortlist run.

    Expects <folder>/<docket-id>/*.pdf. Files are only read. Writes manual_text_layer.json and
    manual_text_layer.md to the run folder (spec 003, FR-5a).
    """
    settings: Settings = ctx.obj
    run_dir = _run_dir(settings, run)
    data = manual_pdfs.load_run(run_dir)
    folder = folder or settings.data_dir / MANUAL_PDF_DIR
    if not folder.is_dir():
        typer.echo(f"No folder at {folder}", err=True)
        raise typer.Exit(code=1)
    min_chars = data.options.text_min_chars
    dockets = manual_pdfs.measure_folder(folder, min_chars)
    known = {r.docket_id for r in data.rows}
    for d in dockets:
        if d.docket_id not in known:
            typer.echo(f"Warning: {d.docket_id} is not in {run_dir.name}", err=True)
    measurement = manual_pdfs.ManualMeasurement(
        run_id=run_dir.name, folder=folder.name, text_min_chars=min_chars, dockets=dockets
    )
    json_path, md_path = manual_pdfs.write_measurements(run_dir, measurement)
    for d in dockets:
        typer.echo(
            f"{d.docket_id}: {d.pdfs_measured} PDFs measured, "
            f"{d.pages_with_text}/{d.pages} pages with text, "
            f"{d.pdfs_mostly_text}/{d.pdfs_measured} PDFs mostly text"
        )
    typer.echo(f"Wrote {md_path}")
    typer.echo(f"Wrote {json_path}")


def main() -> None:
    app()
