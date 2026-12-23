"""Command-line entry point: `evidence-mapper`."""

import logging
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, cast

import typer
from pydantic import ValidationError

from evidence_mapper import __version__
from evidence_mapper.acquisition import downloads, freeze, manual_pdfs, report
from evidence_mapper.acquisition.regulations_gov import ResponseCache
from evidence_mapper.acquisition.shortlist import DEFAULT_TITLE_EXCLUDES, ShortlistOptions
from evidence_mapper.acquisition.sources.base import DocketRecord, SourceError
from evidence_mapper.acquisition.sources.csv_export import CsvExportAdapter
from evidence_mapper.annotate.cli import annotate_app
from evidence_mapper.config import REQUIRED_FIELDS, MissingSettingError, Settings
from evidence_mapper.log import configure_logging
from evidence_mapper.models.cli import models_app
from evidence_mapper.runs.cli import run_app
from evidence_mapper.split import headings as split_headings
from evidence_mapper.split import manifest as split_manifest
from evidence_mapper.split import review as split_review
from evidence_mapper.split import sweep as split_sweep
from evidence_mapper.split.cluster import DEFAULT_SEED, GroupIndex, MinHashParams
from evidence_mapper.split.minhash import SHINGLE_WORDS, SKETCH_SIZE
from evidence_mapper.split.text import (
    Freeze,
    SplitInputError,
    clustering_texts,
    load_freeze,
    splits_dir,
    work_dir,
)

logger = logging.getLogger(__name__)

app = typer.Typer(
    name="evidence-mapper",
    help="Regulatory Evidence Mapper: feasibility-spike pipeline.",
    no_args_is_help=True,
    add_completion=False,
)
config_app = typer.Typer(help="Inspect configuration.", no_args_is_help=True)
app.add_typer(config_app, name="config")
split_app = typer.Typer(
    help="Cluster near-duplicates and lock the development/holdout split (spec 005).",
    no_args_is_help=True,
)
app.add_typer(split_app, name="split")
app.add_typer(annotate_app, name="annotate")
app.add_typer(models_app, name="models")
app.add_typer(run_app, name="run")


def _register_gate() -> None:
    """Spec 009: `gate ...` (step 9), in its own module."""
    from evidence_mapper.evaluation.gate_cli import gate_app

    app.add_typer(gate_app, name="gate")


_register_gate()


def _register_g0() -> None:
    """Change g0-unit: `g0 ...` (the unit gate), in its own package."""
    from evidence_mapper.evaluation.g0.cli import g0_app

    app.add_typer(g0_app, name="g0")


_register_g0()


def _register_g0b() -> None:
    """Change g0b-acceptability: `g0b ...` (the acceptability anchor), in its own package."""
    from evidence_mapper.evaluation.g0b.cli import g0b_app

    app.add_typer(g0b_app, name="g0b")


_register_g0b()


def _register_g1r() -> None:
    """Change g1r-qwen-review: `g1r ...` (the lead's review of Qwen's output), in its own
    package."""
    from evidence_mapper.evaluation.g1r.cli import g1r_app

    app.add_typer(g1r_app, name="g1r")


_register_g1r()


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


def _source_dir(settings: Settings, docket_id: str, source: Path | None) -> Path:
    return source or settings.data_dir / "sources" / docket_id


DEFAULT_DOWNLOADS = Path.home() / "Downloads"


def _read_record(root: Path, docket_id: str) -> DocketRecord:
    try:
        return CsvExportAdapter(root, docket_id).read()
    except SourceError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(code=1) from None


def _comment_ids(path: Path | None) -> list[str] | None:
    if path is None:
        return None
    if not path.is_file():
        typer.echo(f"No comment ID file at {path}", err=True)
        raise typer.Exit(code=1)
    return freeze.read_selection_file(path)


SourceOption = Annotated[
    Path | None, typer.Option(help="Source folder (default: data/sources/<docket-id>).")
]
CommentsOption = Annotated[
    Path | None,
    typer.Option(help="File of comment IDs, one per line: only these comments (a selection)."),
]


@app.command("attachment-links")
def attachment_links(
    ctx: typer.Context,
    docket_id: Annotated[str, typer.Argument(help="Docket ID, e.g. EPA-HQ-OW-2017-0010.")],
    source: SourceOption = None,
    comments: CommentsOption = None,
) -> None:
    """Write links.html: a page of attachment links to click in a browser (spec 004).

    Reads the bulk-download CSV only; no network. Files already in attachments/ are greyed out.
    """
    settings: Settings = ctx.obj
    root = _source_dir(settings, docket_id, source)
    record = _read_record(root, docket_id)
    ids = _comment_ids(comments)
    refs = downloads.wanted_refs(record, ids)
    note = " (selected comments only)" if ids is not None else ""
    path = root / "links.html"
    path.write_text(downloads.render_links_html(record, refs, note), encoding="utf-8")
    present = sum(1 for r in refs if r.file is not None)
    typer.echo(f"{len(refs)} attachment links ({present} already downloaded)")
    typer.echo(f"Wrote {path}")


@app.command("collect-attachments")
def collect_attachments(
    ctx: typer.Context,
    docket_id: Annotated[str, typer.Argument(help="Docket ID, e.g. EPA-HQ-OW-2017-0010.")],
    from_dir: Annotated[
        Path, typer.Option("--from", help="Folder the browser saved files to.")
    ] = DEFAULT_DOWNLOADS,
    source: SourceOption = None,
    comments: CommentsOption = None,
) -> None:
    """Move downloaded attachments into the source folder, matched by exact file name.

    Never overwrites, renames or guesses. Lists what is still missing and any browser
    duplicates such as "... (1).pdf" for a person to check.
    """
    settings: Settings = ctx.obj
    root = _source_dir(settings, docket_id, source)
    record = _read_record(root, docket_id)
    refs = downloads.wanted_refs(record, _comment_ids(comments))
    result = downloads.collect(record, refs, from_dir)
    typer.echo(f"Moved {len(result.moved)} file(s) into {root / 'attachments'}")
    if result.already_present:
        typer.echo(f"Already present, left in place: {len(result.already_present)}")
    for name in result.near_misses:
        typer.echo(f"Not moved (looks like a browser duplicate): {name}")
    typer.echo(f"Still missing: {len(result.still_missing)} of {len(refs)}")
    for name in result.still_missing:
        typer.echo(f"  {name}")


@app.command("import")
def import_docket(
    ctx: typer.Context,
    docket_id: Annotated[str, typer.Argument(help="Docket ID, e.g. EPA-HQ-OW-2017-0010.")],
    source: SourceOption = None,
    posted_count: Annotated[
        int | None,
        typer.Option(min=0, help="Posted comment count to check against (default: shortlist)."),
    ] = None,
    comments: CommentsOption = None,
    selection_note: Annotated[
        str | None, typer.Option(help="How the --comments selection was made (required with it).")
    ] = None,
    obtained_on: Annotated[
        datetime | None,
        typer.Option(formats=DATE_FORMATS, help="Date the bulk download was received."),
    ] = None,
    max_file_mb: Annotated[
        float, typer.Option(min=0.001, help="Skip attachment files larger than this (MB).")
    ] = freeze.DEFAULT_MAX_FILE_MB,
) -> None:
    """Import a docket from its source folder and freeze it (spec 004).

    Copies the CSV and attachments as received into data/raw/<docket-id>.v<n>/, extracts
    per-page text into data/extracted/, and writes a metadata-only manifest and completeness
    report to data/manifests/freezes/. No network, no API key.
    """
    settings: Settings = ctx.obj
    ids = _comment_ids(comments)
    if ids is not None and not selection_note:
        typer.echo("--selection-note is required with --comments", err=True)
        raise typer.Exit(code=2)
    root = _source_dir(settings, docket_id, source)
    record = _read_record(root, docket_id)
    posted = freeze.resolve_posted_count(posted_count, settings.data_dir, docket_id)
    selection = (
        freeze.Selection(comment_ids=ids, note=selection_note or "") if ids is not None else None
    )
    try:
        result = freeze.freeze_record(
            record,
            settings.data_dir,
            posted=posted,
            selection=selection,
            obtained_on=obtained_on.date().isoformat() if obtained_on else None,
            max_file_mb=max_file_mb,
            commit=freeze.default_commit(),
        )
    except freeze.FreezeError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(code=1) from None
    c = result.completeness
    typer.echo(f"Freeze {result.freeze_id}")
    typer.echo(
        f"Comments: {c.comments_in_freeze}"
        + (" (selection)" if c.is_selection else "")
        + f"; posted: {c.posted.value if c.posted.value is not None else 'unknown'}"
        + f" ({c.posted.source})"
    )
    typer.echo(
        f"Attachments: {c.attachments_present}/{c.attachments_referenced} frozen, "
        f"{c.attachments_extracted} extracted; pages with text {c.pages_with_text}/{c.pages_total}"
    )
    typer.echo("Complete." if c.complete else "Incomplete: " + "; ".join(c.reasons))
    typer.echo(f"Wrote {result.report}")
    typer.echo(f"Wrote {result.manifest}")


# Spec 005: clustering and the split

FreezeIdArg = Annotated[str, typer.Argument(help="Freeze ID, e.g. EPA-HQ-OW-2023-0222.v1.")]
ShingleOption = Annotated[int, typer.Option(min=1, help="Words per shingle.")]
SketchOption = Annotated[int, typer.Option(min=16, help="MinHash sketch size (bottom-k).")]
SeedOption = Annotated[int, typer.Option(help="Master seed (fixed by plan 005).")]


def _parse_thresholds(value: str) -> list[float]:
    try:
        out = [float(v) for v in value.split(",") if v.strip()]
    except ValueError:
        raise typer.BadParameter("thresholds must be numbers, comma-separated") from None
    if not out or any(not 0 < t <= 1 for t in out):
        raise typer.BadParameter("thresholds must be in (0, 1]")
    return out


def _load_index(
    settings: Settings, freeze_id: str, params: MinHashParams
) -> tuple[Freeze, GroupIndex]:
    try:
        frozen = load_freeze(settings.data_dir, freeze_id)
        texts = clustering_texts(frozen)
    except SplitInputError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(code=1) from None
    logger.info("loaded %s: %d comments", freeze_id, len(texts))
    return frozen, GroupIndex(texts, params)


@split_app.command("sweep")
def split_sweep_command(
    ctx: typer.Context,
    freeze_id: FreezeIdArg,
    thresholds: Annotated[str, typer.Option(help="Comma-separated thresholds.")] = ",".join(
        f"{t:.2f}" for t in split_sweep.DEFAULT_THRESHOLDS
    ),
    shingle_words: ShingleOption = SHINGLE_WORDS,
    sketch_size: SketchOption = SKETCH_SIZE,
    seed: SeedOption = DEFAULT_SEED,
) -> None:
    """Report clusters at each threshold, by IDs and scores only (FR-4).

    Writes data/manifests/splits/<freeze-id>.sweep.md (committed). Offline.
    """
    settings: Settings = ctx.obj
    taus = _parse_thresholds(thresholds)
    params = MinHashParams(seed=seed, shingle_words=shingle_words, sketch_size=sketch_size)
    frozen, index = _load_index(settings, freeze_id, params)
    rows = split_sweep.run_sweep(index, frozen, taus)
    out = splits_dir(settings.data_dir) / f"{freeze_id}.sweep.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(split_sweep.render_sweep(frozen, index, rows), encoding="utf-8")
    typer.echo(f"Comments {len(index.group_of)}; exact groups {len(index.groups)}")
    typer.echo("threshold  clusters  largest  merges_added")
    for r in rows:
        typer.echo(f"{r.threshold:9.2f}  {r.clusters:8d}  {max(r.sizes):7d}  {len(r.added):12d}")
    typer.echo(f"Wrote {out}")


ThresholdOption = Annotated[
    float, typer.Option(min=0.01, max=1.0, help="The chosen similarity threshold (required).")
]


@split_app.command("review")
def split_review_command(
    ctx: typer.Context,
    freeze_id: FreezeIdArg,
    threshold: ThresholdOption,
    band: Annotated[
        float, typer.Option(min=0.0, max=0.5, help="Review pairs within this of the threshold.")
    ] = split_review.REVIEW_BAND,
    shingle_words: ShingleOption = SHINGLE_WORDS,
    sketch_size: SketchOption = SKETCH_SIZE,
    seed: SeedOption = DEFAULT_SEED,
) -> None:
    """Put borderline pairs up for review at a threshold (FR-5).

    Lists the merges that would join two clusters and the closest near-miss between
    clusters, at the current decisions. Writes the side-by-side texts to
    data/work/splits/<freeze-id>/ (local, gitignored) and the items to
    data/manifests/splits/<freeze-id>.review.json (committed), keeping earlier decisions.
    Mark each item "same" (merge) or "different" (keep apart), then rerun until nothing is
    undecided.
    """
    settings: Settings = ctx.obj
    params = MinHashParams(seed=seed, shingle_words=shingle_words, sketch_size=sketch_size)
    frozen, index = _load_index(settings, freeze_id, params)
    path = split_review.review_path(splits_dir(settings.data_dir), freeze_id)
    try:
        existing = split_review.load_review(path)
        review = split_review.update_review(
            existing,
            freeze_id,
            threshold,
            band,
            params,
            split_review.review_items(index, frozen, threshold, band, existing),
        )
    except SplitInputError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(code=1) from None
    split_review.write_review(path, review)
    page = work_dir(settings.data_dir, freeze_id) / f"review-{threshold:.2f}.html"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(split_review.render_html(index, review), encoding="utf-8")
    items = [p for p in review.pairs if p.in_band]
    merges = sum(p.kind == "merge" for p in items)
    typer.echo(
        f"Review items at {threshold:.2f} (band ±{band:.2f}): {len(items)} "
        f"({merges} merges, {len(items) - merges} near-misses); "
        f"undecided: {len(review.undecided())}"
    )
    decided = [p for p in review.pairs if p.decision]
    typer.echo(
        f"Decisions kept: {sum(p.decision == 'same' for p in decided)} same (merge), "
        f"{sum(p.decision == 'different' for p in decided)} different (keep apart)"
    )
    if not review.undecided():
        typer.echo("Nothing undecided: ready for `split make`.")
    typer.echo(f"Wrote {path} (committed: IDs, scores and decisions)")
    typer.echo(f"Wrote {page} (local only: holds comment text)")


@split_app.command("headings")
def split_headings_command(ctx: typer.Context, freeze_id: FreezeIdArg) -> None:
    """List headings of attachments over 15 pages, for choosing sections (FR-10, DS-03).

    Writes the headings to data/work/splits/<freeze-id>/headings.md (local, gitignored) and
    adds each long attachment to data/manifests/splits/<freeze-id>.sections.json (committed),
    keeping page ranges already entered. Enter "pages" as inclusive ranges, e.g. [[3, 7]].
    """
    settings: Settings = ctx.obj
    try:
        frozen = load_freeze(settings.data_dir, freeze_id)
        path = split_headings.sections_path(splits_dir(settings.data_dir), freeze_id)
        sections = split_headings.build_sections(frozen, split_headings.load_sections(path))
        text, sources = split_headings.render_headings(frozen)
    except SplitInputError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(code=1) from None
    split_headings.write_sections(path, sections)
    local = work_dir(settings.data_dir, freeze_id) / "headings.md"
    local.parent.mkdir(parents=True, exist_ok=True)
    local.write_text(text, encoding="utf-8")
    for att_id, source in sources.items():
        entry = sections.attachments[att_id]
        state = "excluded" if entry.excluded else ("filled" if entry.pages else "to fill")
        contents = {"toc": "table of contents listed", "none": "no table of contents"}.get(
            source, source
        )
        typer.echo(f"{att_id}: {entry.pages_total} pages, {contents}, {state}")
    typer.echo(
        f"Long attachments: {len(sections.attachments)}; to fill: {len(sections.unfilled())}"
    )
    typer.echo(f"Wrote {path} (committed: page numbers only)")
    typer.echo(f"Wrote {local} (local only: holds headings)")


@split_app.command("make")
def split_make_command(
    ctx: typer.Context,
    freeze_id: FreezeIdArg,
    threshold: ThresholdOption,
    split_id: Annotated[
        str | None, typer.Option(help="Split ID (default: <freeze-id>.split<next n>).")
    ] = None,
    notes: Annotated[str | None, typer.Option(help="Recorded in the manifest.")] = None,
    shingle_words: ShingleOption = SHINGLE_WORDS,
    sketch_size: SketchOption = SKETCH_SIZE,
    seed: SeedOption = DEFAULT_SEED,
) -> None:
    """Build clusters, split them 40/60 within strata and write the split manifest (FR-6 to FR-11).

    Needs the reviewed review file at this threshold and, for attachments over 15 pages, the
    sections file. Never overwrites a split. Commit the manifest: that commit is the lock.
    """
    settings: Settings = ctx.obj
    params = MinHashParams(seed=seed, shingle_words=shingle_words, sketch_size=sketch_size)
    try:
        path, m = split_manifest.make_split(
            settings.data_dir,
            freeze_id,
            threshold=threshold,
            params=params,
            git=split_manifest.git_info(),
            split_id=split_id,
            notes=notes,
        )
    except SplitInputError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(code=1) from None
    sides = cast(dict[str, dict[str, int]], m.counts["sides"])
    typer.echo(f"Split {m.split_id}: {m.counts['comments']} comments, {len(m.clusters)} clusters")
    for side in ("dev", "holdout"):
        s = sides[side]
        typer.echo(
            f"  {side}: {s['clusters']} clusters ({s['comments']} comments), "
            f"{s['annotate']} marked for annotation"
        )
    typer.echo(
        f"Forced merges (same): {len(m.forced_merges)}; "
        f"skipped merges (different): {len(m.skipped_merges)}"
    )
    if not m.git.worktree_clean:
        typer.echo("Note: the working tree had uncommitted changes (recorded in the manifest).")
    typer.echo(f"Wrote {path}. Commit it: that commit is the lock.")


@split_app.command("verify")
def split_verify_command(
    ctx: typer.Context,
    split_id: Annotated[str, typer.Argument(help="Split ID, e.g. EPA-HQ-OW-2023-0222.v1.split1.")],
) -> None:
    """Check a split manifest against the freeze, by hashes only (FR-12). Exit 1 if any differ."""
    settings: Settings = ctx.obj
    try:
        report = split_manifest.verify_split(settings.data_dir, split_id)
    except SplitInputError as err:
        typer.echo(str(err), err=True)
        raise typer.Exit(code=1) from None
    if report.ok:
        typer.echo(f"Split {split_id}: OK ({report.checked_comments} comments checked)")
        return
    typer.echo(f"Split {split_id}: {len(report.problems)} problems", err=True)
    for problem in report.problems:
        typer.echo(f"  {problem}", err=True)
    raise typer.Exit(code=1)


def main() -> None:
    app()
