"""Hand-downloaded PDFs for the text-layer check (spec 003, FR-5a).

`downloads.regulations.gov` refuses scripted downloads (HTTP 403 from CloudFront, found in
T10), so the lead downloads the selected PDFs in a browser:

1. `list_pdfs` repeats a shortlist run's seeded PDF selection from the response cache, with no
   network requests and no key, and `render_pdf_list` writes the URLs as `pdf_urls.md`.
2. `measure_folder` measures the PDFs saved under `<folder>/<docket-id>/` and
   `write_measurements` adds the figures to the run folder.

Only URLs, file names, hashes and counts are written. Extracted text is never stored or logged.
"""

import hashlib
import json
import logging
from pathlib import Path

from pydantic import BaseModel, Field, computed_field

from evidence_mapper.acquisition.pdf_text import EXTRACTOR, PdfStatus, measure_pdf
from evidence_mapper.acquisition.regulations_gov import ResponseCache
from evidence_mapper.acquisition.shortlist import (
    MB,
    MOSTLY_TEXT_SHARE,
    DocketRow,
    PdfCandidate,
    SampleSummary,
    ShortlistOptions,
    TextLayerSummary,
    select_pdfs,
    tally_comment,
)

logger = logging.getLogger(__name__)

PDF_URLS_MD = "pdf_urls.md"
MANUAL_JSON = "manual_text_layer.json"
MANUAL_MD = "manual_text_layer.md"


class CacheMiss(Exception):
    """A sampled comment's response is not in the cache."""


class RunData(BaseModel):
    run_dir: Path
    options: ShortlistOptions
    rows: list[DocketRow]


def latest_complete_run(shortlist_dir: Path) -> Path:
    """The newest run folder whose run.json says it finished every phase."""
    runs = sorted((d for d in shortlist_dir.iterdir() if (d / "run.json").exists()), reverse=True)
    for run_dir in runs:
        record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        if not record.get("stopped_early"):
            return run_dir
    raise FileNotFoundError(f"no complete shortlist run under {shortlist_dir}")


def load_run(run_dir: Path) -> RunData:
    record = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    rows = [
        DocketRow.model_validate(json.loads(line))
        for line in (run_dir / "shortlist.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return RunData(
        run_dir=run_dir, options=ShortlistOptions.model_validate(record["options"]), rows=rows
    )


class DocketPdfs(BaseModel):
    docket_id: str
    docket_title: str | None
    rank: int | None
    pdf_attachments: int
    over_size_cap: int
    selected: list[PdfCandidate]


def list_pdfs(row: DocketRow, options: ShortlistOptions, cache: ResponseCache) -> DocketPdfs:
    """The PDFs phase 4 selected for `row`, rebuilt from cached comment responses only."""
    if row.sample is None:
        raise ValueError(f"{row.docket_id} was not sampled")
    scratch = SampleSummary(
        comment_ids_listed=0,
        sampled_comment_ids=[],
        text_layer=TextLayerSummary(text_min_chars=options.text_min_chars),
    )
    pdfs: list[PdfCandidate] = []
    missing = []
    for comment_id in row.sample.sampled_comment_ids:
        body = cache.get(f"/comments/{comment_id}", {"include": "attachments"})
        if body is None:
            missing.append(comment_id)
            continue
        tally_comment(body, scratch, pdfs)
    # A comment that failed in the run was never cached or tallied; any other miss is an error.
    if len(missing) > row.sample.comments_failed:
        raise CacheMiss(f"{row.docket_id}: {len(missing)} sampled comments not in the cache")
    selection = select_pdfs(pdfs, row.docket_id, options)
    return DocketPdfs(
        docket_id=row.docket_id,
        docket_title=row.docket_title,
        rank=row.rank,
        pdf_attachments=len(selection.candidates),
        over_size_cap=selection.over_size_cap,
        selected=selection.selected,
    )


def _size(size: int | None) -> str:
    if size is None:
        return "size unknown"
    return f"{size / MB:.1f} MB" if size >= MB else f"{max(1, round(size / 1024))} KB"


def render_pdf_list(run_id: str, dockets: list[DocketPdfs], folder: str) -> str:
    lines = [
        f"# PDFs to download by hand: {run_id}",
        "",
        "`downloads.regulations.gov` refuses scripted downloads (HTTP 403), so these PDFs are "
        "downloaded in a browser (spec 003, FR-5a). They are the run's seeded selection: up to "
        "the per-docket PDF count, from the sampled comments, under the size cap.",
        "",
        f"Save each docket's files into `{folder}/<docket-id>/` (gitignored), then run "
        "`uv run evidence-mapper measure-pdfs`. File names don't matter; the folder does.",
        "",
    ]
    for d in dockets:
        lines += [f"## {d.rank}. {d.docket_id}: {d.docket_title or ''}", ""]
        lines.append(f"Save to `{folder}/{d.docket_id}/`")
        lines.append("")
        if not d.selected:
            lines += ["No downloadable PDFs in the sample.", ""]
            continue
        lines += [f"{i}. <{p.url}> ({_size(p.size)})" for i, p in enumerate(d.selected, 1)]
        lines += [
            "",
            f"{len(d.selected)} selected of {d.pdf_attachments} PDFs in the sample "
            f"({d.over_size_cap} over the size cap).",
            "",
        ]
    return "\n".join(lines)


class ManualPdf(BaseModel):
    file: str
    sha256: str
    size_bytes: int
    status: PdfStatus
    pages: int
    pages_with_text: int


class ManualDocket(BaseModel):
    docket_id: str
    files: list[ManualPdf] = Field(default_factory=list)
    text_min_chars: int
    mostly_text_share: float = MOSTLY_TEXT_SHARE

    @computed_field  # type: ignore[prop-decorator]
    @property
    def pdfs_measured(self) -> int:
        return sum(1 for f in self.files if f.status == PdfStatus.MEASURED)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def pages(self) -> int:
        return sum(f.pages for f in self.files)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def pages_with_text(self) -> int:
        return sum(f.pages_with_text for f in self.files)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def pdfs_mostly_text(self) -> int:
        return sum(
            1
            for f in self.files
            if f.status == PdfStatus.MEASURED
            and f.pages
            and f.pages_with_text / f.pages >= self.mostly_text_share
        )


class ManualMeasurement(BaseModel):
    run_id: str
    folder: str
    extractor: str = EXTRACTOR
    text_min_chars: int
    dockets: list[ManualDocket]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def measure_folder(folder: Path, min_chars: int) -> list[ManualDocket]:
    """Measure every PDF under `folder/<docket-id>/`. Files are read, never changed or deleted."""
    dockets = []
    for docket_dir in sorted(d for d in folder.iterdir() if d.is_dir()):
        docket = ManualDocket(docket_id=docket_dir.name, text_min_chars=min_chars)
        for path in sorted(docket_dir.iterdir()):
            if not path.is_file() or path.suffix.lower() != ".pdf":
                continue
            result = measure_pdf(path, min_chars)
            docket.files.append(
                ManualPdf(
                    file=path.name,
                    sha256=_sha256(path),
                    size_bytes=path.stat().st_size,
                    status=result.status,
                    pages=result.pages,
                    pages_with_text=result.pages_with_text,
                )
            )
        logger.info(
            "measured %s: %d PDFs, %d/%d pages with text",
            docket.docket_id,
            docket.pdfs_measured,
            docket.pages_with_text,
            docket.pages,
        )
        dockets.append(docket)
    return dockets


def _ratio(n: int, d: int) -> str:
    return f"{n}/{d} ({n / d:.0%})" if d else f"{n}/{d}"


def render_measurement(m: ManualMeasurement) -> str:
    lines = [
        f"# Text layer of hand-downloaded PDFs: {m.run_id}",
        "",
        f"Measured with {m.extractor}. A page has a text layer when it has at least "
        f"{m.text_min_chars} non-whitespace characters (an assumption). Small sample; "
        "indicative only.",
        "",
        "| Docket | PDFs measured | Not measured | Pages with text | PDFs with ≥80% text pages |",
        "|---|---|---|---|---|",
    ]
    for d in m.dockets:
        not_measured = len(d.files) - d.pdfs_measured
        lines.append(
            f"| {d.docket_id} | {d.pdfs_measured} | {not_measured} "
            f"| {_ratio(d.pages_with_text, d.pages)} "
            f"| {_ratio(d.pdfs_mostly_text, d.pdfs_measured)} |"
        )
    lines += ["", "Per-file figures and SHA-256 hashes are in `manual_text_layer.json`.", ""]
    return "\n".join(lines)


def write_measurements(run_dir: Path, measurement: ManualMeasurement) -> tuple[Path, Path]:
    json_path = run_dir / MANUAL_JSON
    md_path = run_dir / MANUAL_MD
    json_path.write_text(measurement.model_dump_json(indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_measurement(measurement), encoding="utf-8")
    return json_path, md_path
