"""Shortlist outputs: shortlist.jsonl, summary.md, run.json (spec 003, FR-8).

Written to `data/manifests/shortlist/<run-id>/`, which is committed so the DS-01 decision can
be traced. Outputs hold metadata only: docket and document IDs, public docket and document
titles, comment IDs, counts, formats and shares. Never comment text, comment titles, submitter
details, attachment text or the API key (AC-7).

`run_and_report` wires the clients, runs every phase and writes the outputs. The CLI calls it;
tests call it with fake transports.
"""

import logging
import subprocess
import time
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

from evidence_mapper import __version__
from evidence_mapper.acquisition.pdf_text import EXTRACTOR, TextLayerStore
from evidence_mapper.acquisition.regulations_gov import (
    ClientStats,
    DownloadClient,
    RegulationsGovClient,
    RequestBudget,
    ResponseCache,
    Sleep,
    Throttle,
)
from evidence_mapper.acquisition.shortlist import (
    MOSTLY_TEXT_SHARE,
    DiscoveryStats,
    DocketRow,
    Exclusions,
    Phase,
    Progress,
    ShortlistOptions,
    ShortlistState,
    _no_progress,
    run_shortlist,
)
from evidence_mapper.config import REPO_ROOT

logger = logging.getLogger(__name__)

SHORTLIST_JSONL = "shortlist.jsonl"
SUMMARY_MD = "summary.md"
RUN_JSON = "run.json"

# Above this many incomplete dockets, the summary gives counts by phase instead of a list.
MAX_LISTED_INCOMPLETE = 50

CAVEATS: tuple[str, ...] = (
    "Comment counts are **posted** comments (`meta.totalElements`), before campaign collapse. "
    "They are not DS-01's unique submissions, which need the full comment set (spec 004).",
    "EPA sometimes posts one representative of a mass campaign, so comments received can be "
    "higher than comments posted. `duplicateComments` summed over the sample is a sample "
    "figure, not a count of unique submissions.",
    "RTC candidates are matched by document title for a person to confirm. "
    '"None found by title" does not mean there is no response: it may sit in the final '
    "rule's preamble.",
    "Every candidate has a final rule by construction: discovery starts from EPA `Rule` "
    "documents posted in the date range, so the date range is the final rule's posted date.",
    "Title and subtype exclusions can hide a relevant docket. The patterns and how many "
    "dockets each excluded are listed above.",
    "Attachment and text-layer figures come from a small seeded sample per docket and are "
    "indicative only. A page counts as text when it has at least the threshold of "
    "non-whitespace characters (an assumption).",
)


@dataclass(frozen=True)
class ReportPaths:
    out_dir: Path
    shortlist: Path
    summary: Path
    run: Path


class RequestUse(BaseModel):
    budget: int
    requests_used: int
    cache_hits: int
    downloads: int
    retries: int
    rate_limit_waits: int
    rate_limit_remaining: int | None
    status_counts: dict[str, int]


class PhaseCounts(BaseModel):
    """Dockets kept after exclusions, by outcome. Every kept docket is in exactly one bucket."""

    dockets: int
    errors: int
    not_counted: int
    out_of_comment_range: int
    in_range_documents_pending: int
    in_range_documents_listed: int
    sampled: int


class RunRecord(BaseModel):
    """Contents of run.json."""

    run_id: str
    run_date: str
    tool: str = "evidence-mapper shortlist"
    tool_version: str = __version__
    git_commit: str | None = None
    options: ShortlistOptions
    request_use: RequestUse
    stopped_early: bool
    stop_reason: str | None
    discovery: DiscoveryStats
    exclusions: Exclusions
    phase_counts: PhaseCounts
    shortlist_rows: int
    ranked: int
    text_layer_threshold_chars: int
    mostly_text_share: float = MOSTLY_TEXT_SHARE
    pdf_extractor: str = EXTRACTOR
    warnings: list[str] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=lambda: list(CAVEATS))
    outputs: list[str] = Field(default_factory=lambda: [SHORTLIST_JSONL, SUMMARY_MD, RUN_JSON])


def new_run_id(now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    return f"shortlist-{now.astimezone(UTC):%Y%m%dT%H%M%SZ}"


def git_commit(repo: Path = REPO_ROOT) -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def shortlist_rows(state: ShortlistState) -> list[DocketRow]:
    """Rows for shortlist.jsonl: ranked dockets first, then incomplete ones.

    A docket is left out only when its count put it outside the comment range. Dockets not yet
    counted, dockets with an error, and in-range dockets whose documents weren't listed are
    kept, so a stopped run shows what is incomplete and at which phase.
    """
    ranked = state.ranked()
    ranked_ids = {r.docket_id for r in ranked}
    rest = [
        r
        for docket_id, r in sorted(state.rows.items())
        if docket_id not in ranked_ids and r.in_comment_range is not False
    ]
    return ranked + rest


def phase_counts(state: ShortlistState) -> PhaseCounts:
    rows = list(state.rows.values())
    ok = [r for r in rows if not r.error]
    in_range = [r for r in ok if r.in_comment_range]
    return PhaseCounts(
        dockets=len(rows),
        errors=len(rows) - len(ok),
        not_counted=sum(1 for r in ok if r.phase_completed < Phase.COUNTED),
        out_of_comment_range=sum(1 for r in ok if r.in_comment_range is False),
        in_range_documents_pending=sum(1 for r in in_range if r.phase_completed < Phase.DOCUMENTS),
        in_range_documents_listed=sum(1 for r in in_range if r.phase_completed == Phase.DOCUMENTS),
        sampled=sum(1 for r in in_range if r.phase_completed >= Phase.SAMPLED),
    )


def request_use(stats: ClientStats, budget: RequestBudget, downloads: int) -> RequestUse:
    return RequestUse(
        budget=budget.limit,
        requests_used=budget.used,
        cache_hits=stats.cache_hits,
        downloads=downloads,
        retries=stats.retries,
        rate_limit_waits=stats.rate_limit_waits,
        rate_limit_remaining=stats.rate_limit_remaining,
        status_counts={str(k): v for k, v in sorted(stats.status_counts.items())},
    )


def build_run_record(
    state: ShortlistState,
    run_id: str,
    run_date: datetime,
    use: RequestUse,
    commit: str | None,
) -> RunRecord:
    return RunRecord(
        run_id=run_id,
        run_date=run_date.astimezone(UTC).isoformat(timespec="seconds"),
        git_commit=commit,
        options=state.options,
        request_use=use,
        stopped_early=state.stopped_early,
        stop_reason=state.stop_reason,
        discovery=state.discovery,
        exclusions=state.exclusions,
        phase_counts=phase_counts(state),
        shortlist_rows=len(shortlist_rows(state)),
        ranked=len(state.ranked()),
        text_layer_threshold_chars=state.options.text_min_chars,
        warnings=list(state.warnings),
    )


# summary.md


def _cell(value: object) -> str:
    """A Markdown table cell: no pipes or line breaks."""
    text = "" if value is None else str(value)
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def _ratio(numerator: int, denominator: int) -> str:
    if not denominator:
        return f"{numerator}/{denominator}"
    return f"{numerator}/{denominator} ({numerator / denominator:.0%})"


def _final_rule_cell(row: DocketRow) -> str:
    if row.final_rule_present is None:
        return "?"
    if not row.final_rule_present:
        return "no"
    date = row.latest_final_rule_date[:10]
    return f"yes ({date})" if date else "yes"


def _rtc_cell(row: DocketRow) -> str:
    if row.phase_completed < Phase.DOCUMENTS:
        return "?"
    if not row.rtc_candidates:
        return "none found by title"
    return ", ".join(c.document_id for c in row.rtc_candidates)


def _sample_cells(row: DocketRow) -> tuple[str, str, str]:
    s = row.sample
    if s is None:
        return ("", "", "")
    tl = s.text_layer
    return (
        _ratio(s.comments_with_attachments, s.comments_fetched),
        _ratio(s.comments_with_download_links, s.comments_fetched),
        _ratio(tl.pages_with_text, tl.pages) if tl.pdfs_measured else "no PDFs measured",
    )


def _summary_header(record: RunRecord) -> list[str]:
    o = record.options
    use = record.request_use
    status = (
        f"**Stopped early:** {record.stop_reason}. Rerun the same command to continue from "
        "the cache; finished requests are not repeated."
        if record.stopped_early
        else "**Complete:** every phase finished."
    )
    return [
        f"# Docket shortlist: {record.run_id}",
        "",
        f"- **Run date (UTC):** {record.run_date}",
        f"- **Tool:** {record.tool} {record.tool_version}, "
        f"commit `{record.git_commit or 'unknown'}`",
        f"- {status}",
        "",
        "Metadata only: docket and document IDs and titles, counts, formats and shares. "
        "No comment text, comment titles or submitter details.",
        "",
        "## Query",
        "",
        "| Option | Value |",
        "|---|---|",
        f"| Final rule posted | {o.posted_from} to {o.posted_to} |",
        f"| Posted comments | {o.min_comments} to {o.max_comments} |",
        f"| Top N sampled | {o.top} |",
        f"| Comments sampled per docket | {o.sample_comments} |",
        f"| PDFs checked per docket | {o.sample_pdfs} (max {o.max_pdf_mb:g} MB each) |",
        f"| Seed | {o.seed} |",
        f"| Text-layer threshold | {o.text_min_chars} non-whitespace characters per page |",
        "",
        "## Request use",
        "",
        f"- API requests: **{use.requests_used} of {use.budget}** budget"
        f" ({use.cache_hits} served from the cache)",
        f"- Attachment downloads: {use.downloads}",
        f"- Retries: {use.retries}; rate-limit waits: {use.rate_limit_waits}; "
        f"`X-Ratelimit-Remaining` at the end: {use.rate_limit_remaining}",
        "- HTTP status counts: "
        + (", ".join(f"{k}: {v}" for k, v in use.status_counts.items()) or "none"),
        f"- Stopped early: **{'yes' if record.stopped_early else 'no'}**"
        + (f" ({record.stop_reason})" if record.stop_reason else ""),
        "",
    ]


def _summary_discovery(record: RunRecord) -> list[str]:
    d = record.discovery
    x = record.exclusions
    p = record.phase_counts
    lines = [
        "## Discovery and progress",
        "",
        f"- EPA `Rule` documents found: {d.rule_documents}"
        + (f" of {d.total_elements} reported" if d.total_elements is not None else "")
        + f", in {d.pages} page(s)",
        f"- Dockets found: {d.dockets_found}; excluded: {x.dockets_excluded}; "
        f"kept: {d.dockets_kept}",
        "",
        "| Exclusion | Dockets excluded |",
        "|---|---|",
    ]
    lines += [f"| title `{_cell(k)}` | {v} |" for k, v in x.by_title_pattern.items()]
    lines += [f"| subtype `{_cell(k)}` | {v} |" for k, v in x.by_subtype.items()]
    lines += [
        "",
        "A docket is excluded only when all of its `Rule` documents match. It is counted under "
        "every pattern that matched, so the rows can add up to more than the total.",
        "",
        "| Kept dockets by outcome | Count |",
        "|---|---|",
        f"| Not yet counted | {p.not_counted} |",
        f"| Outside the comment range | {p.out_of_comment_range} |",
        f"| In range, documents not yet listed | {p.in_range_documents_pending} |",
        f"| In range, documents listed (not sampled) | {p.in_range_documents_listed} |",
        f"| In range, sampled | {p.sampled} |",
        f"| Failed (see `error` in shortlist.jsonl) | {p.errors} |",
        "",
    ]
    return lines


def _summary_table(ranked: list[DocketRow]) -> list[str]:
    lines = [
        "## Ranked dockets",
        "",
        "Ranking: dockets with an RTC candidate first, then the most recent final rule, then "
        "docket ID. Sample columns are filled for the top N only.",
        "",
    ]
    if not ranked:
        return [*lines, "No docket completed phase 3 in the comment range.", ""]
    lines += [
        "| Rank | Docket | Title | Posted comments | Final rule | RTC candidates "
        "| With attachments | With download links | Pages with text |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in ranked:
        att, links, pages = _sample_cells(r)
        lines.append(
            f"| {r.rank} | {r.docket_id} | {_cell(r.docket_title)} | {r.posted_comment_count} "
            f"| {_final_rule_cell(r)} | {_cell(_rtc_cell(r))} | {att} | {links} | {pages} |"
        )
    return [*lines, ""]


def _summary_detail(row: DocketRow) -> list[str]:
    lines = [f"### {row.rank}. {row.docket_id}: {_cell(row.docket_title)}", ""]
    lines.append(
        f"- Posted comments: {row.posted_comment_count}; documents in docket: {row.document_count}"
    )
    rules = "; ".join(
        f"{f.document_id} ({(f.posted_date or '')[:10]}, {f.subtype or 'no subtype'})"
        for f in row.final_rules
    )
    lines.append(f"- Final rule documents: {rules or 'none'}")
    if row.rtc_candidates:
        lines.append("- RTC candidates (confirm by reading the document):")
        lines += [
            f"  - {c.document_id} ({c.document_type}): {_cell(c.title)} "
            f"[matched `{_cell(c.matched_pattern)}`]"
            for c in row.rtc_candidates
        ]
    else:
        lines.append("- RTC candidates: none found by title")
    s = row.sample
    if s is None:
        if row.error:
            lines.append(f"- Sample: not taken ({row.error})")
        else:
            lines.append("- Sample: not taken (run stopped before phase 4 reached this docket)")
        return [*lines, ""]
    tl = s.text_layer
    formats = ", ".join(f"{k} {v}" for k, v in s.attachment_formats.items()) or "none"
    not_measured = ", ".join(f"{k} {v}" for k, v in tl.pdfs_not_measured.items()) or "none"
    lines += [
        f"- Comments: {s.comment_ids_listed} IDs listed, {s.sampled_comments} sampled, "
        f"{s.comments_fetched} fetched, {s.comments_failed} failed",
        f"- With attachments: {_ratio(s.comments_with_attachments, s.comments_fetched)}; "
        f"with download links: {_ratio(s.comments_with_download_links, s.comments_fetched)}",
        f"- Attachments: {s.attachments} ({s.downloadable_attachments} downloadable, "
        f"{s.restricted_attachments} restricted); formats: {formats}",
        f"- `duplicateComments` summed over the sample: {s.sampled_duplicate_comments}",
        f"- PDFs: {tl.pdf_attachments} in the sample, {tl.pdfs_over_size_cap} over the size cap, "
        f"{tl.pdfs_selected} selected, {tl.pdfs_measured} measured; not measured: {not_measured}",
        f"- Pages with text: {_ratio(tl.pages_with_text, tl.pages)}; PDFs with at least "
        f"{tl.mostly_text_share:.0%} text pages: {_ratio(tl.pdfs_mostly_text, tl.pdfs_measured)}",
        "",
    ]
    return lines


def _summary_incomplete(rows: list[DocketRow]) -> list[str]:
    incomplete = [r for r in rows if r.rank is None]
    if not incomplete:
        return []
    lines = ["## Incomplete or failed dockets", ""]
    if len(incomplete) > MAX_LISTED_INCOMPLETE:
        by_phase = Counter(
            "failed" if r.error else f"after phase {r.phase_completed.label}" for r in incomplete
        )
        lines.append(
            f"{len(incomplete)} dockets are incomplete; each row in shortlist.jsonl "
            "has `phase_completed` and `error`."
        )
        lines.append("")
        lines += [f"- {k}: {v}" for k, v in sorted(by_phase.items())]
        return [*lines, ""]
    lines += ["| Docket | Phase completed | Error |", "|---|---|---|"]
    lines += [
        f"| {r.docket_id} | {r.phase_completed.label} | {_cell(r.error)} |" for r in incomplete
    ]
    return [*lines, ""]


def render_summary(record: RunRecord, state: ShortlistState) -> str:
    rows = shortlist_rows(state)
    ranked = [r for r in rows if r.rank is not None]
    lines = _summary_header(record) + _summary_discovery(record) + _summary_table(ranked)
    top = [r for r in ranked if r.rank is not None and r.rank <= record.options.top]
    if top:
        lines += ["## Top candidates", ""]
        for row in top:
            lines += _summary_detail(row)
    lines += _summary_incomplete(rows)
    if record.warnings:
        lines += ["## Warnings", ""] + [f"- {w}" for w in record.warnings] + [""]
    lines += ["## Caveats", ""] + [f"- {c}" for c in record.caveats] + [""]
    lines += [
        "## Patterns",
        "",
        "- Title exclusions: " + ", ".join(f"`{p}`" for p in record.options.exclude_title_patterns),
        "- Subtype exclusions: " + ", ".join(f"`{s}`" for s in record.options.exclude_subtypes),
        "- RTC title patterns (case-insensitive): "
        + ", ".join(f"`{p}`" for p in record.options.rtc_patterns),
        "",
    ]
    return "\n".join(lines)


def write_report(
    state: ShortlistState,
    out_dir: Path,
    run_id: str,
    run_date: datetime,
    use: RequestUse,
    commit: str | None = None,
) -> ReportPaths:
    """Write shortlist.jsonl, summary.md and run.json to `out_dir` (created if missing)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = ReportPaths(
        out_dir=out_dir,
        shortlist=out_dir / SHORTLIST_JSONL,
        summary=out_dir / SUMMARY_MD,
        run=out_dir / RUN_JSON,
    )
    record = build_run_record(state, run_id, run_date, use, commit)
    with paths.shortlist.open("w", encoding="utf-8") as f:
        for row in shortlist_rows(state):
            f.write(row.model_dump_json() + "\n")
    paths.summary.write_text(render_summary(record, state), encoding="utf-8")
    paths.run.write_text(record.model_dump_json(indent=2) + "\n", encoding="utf-8")
    logger.info(
        "report %s: %d rows, %d ranked, %d requests, stopped_early=%s",
        run_id,
        record.shortlist_rows,
        record.ranked,
        use.requests_used,
        record.stopped_early,
    )
    return paths


def run_and_report(
    api_key: str,
    options: ShortlistOptions,
    data_dir: Path,
    *,
    run_id: str | None = None,
    now: datetime | None = None,
    api_transport: httpx.BaseTransport | None = None,
    download_transport: httpx.BaseTransport | None = None,
    sleep: Sleep = time.sleep,
    progress: Progress = _no_progress,
) -> tuple[ShortlistState, ReportPaths, RunRecord]:
    """Run every phase against the API and write the outputs.

    The cache lives under `data_dir/cache/` and the outputs under
    `data_dir/manifests/shortlist/<run-id>/`. Stops caused by the budget or the rate limit end
    the run cleanly; the outputs are written either way.
    """
    run_date = now or datetime.now(UTC)
    run_id = run_id or new_run_id(run_date)
    budget = RequestBudget(options.budget)
    throttle = Throttle(options.min_interval, sleep=sleep)
    state = ShortlistState(options=options)
    work_dir = data_dir / "cache" / "attachments"
    with (
        RegulationsGovClient(
            api_key,
            ResponseCache(data_dir / "cache" / "regulations_gov"),
            budget,
            throttle,
            on_rate_limit=options.on_rate_limit,
            rate_limit_reserve=options.rate_limit_reserve,
            transport=api_transport,
        ) as client,
        DownloadClient(
            Throttle(options.min_interval, sleep=sleep), transport=download_transport
        ) as downloader,
    ):
        run_shortlist(
            client,
            downloader,
            TextLayerStore(work_dir / "results.json"),
            work_dir,
            state,
            progress=progress,
        )
        use = request_use(client.stats, budget, downloader.count)
    out_dir = data_dir / "manifests" / "shortlist" / run_id
    paths = write_report(state, out_dir, run_id, run_date, use, git_commit())
    record = RunRecord.model_validate_json(paths.run.read_text(encoding="utf-8"))
    return state, paths, record
