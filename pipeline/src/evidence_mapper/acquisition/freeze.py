"""Freeze a normalized docket record (spec 004, FR-3 to FR-8a; ADR 0007, ADR 0014).

Shared by every source adapter. One import writes a new version:

    data/raw/<docket-id>.v<n>/source/<metadata files>     as received, read-only
    data/raw/<docket-id>.v<n>/files/<attachment files>    as received, read-only
    data/extracted/<docket-id>.v<n>/items.jsonl           normalized record (holds comment bodies)
    data/extracted/<docket-id>.v<n>/pages.jsonl           normalized text per page, with locators
    data/manifests/freezes/<docket-id>.v<n>.jsonl         TRACKED: header + one row per item/file
    data/manifests/freezes/<docket-id>.v<n>.completeness.md

Raw and extracted folders are written under temporary names and renamed into place, so a failed
import leaves no half-written freeze. An existing freeze is never opened for writing.

Manifests and the report hold IDs, dates, subtypes, counts, hashes, sizes, formats and reasons.
Never comment bodies, titles, authors, submitter details or attachment text (AC-7).
"""

import hashlib
import json
import logging
import os
import re
import shutil
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from evidence_mapper import __version__
from evidence_mapper.acquisition.pdf_text import EXTRACTOR as PDF_EXTRACTOR
from evidence_mapper.acquisition.pdf_text import TEXT_MIN_CHARS
from evidence_mapper.acquisition.report import git_commit
from evidence_mapper.acquisition.sources.base import AttachmentRef, DocketRecord, Item
from evidence_mapper.acquisition.text import (
    BODY_EXTRACTOR,
    NORMALIZATION,
    PageRow,
    exclusion_reason,
    extract_file,
    normalize,
    page_row,
)

logger = logging.getLogger(__name__)

MB = 1024 * 1024
DEFAULT_MAX_FILE_MB = 100
READ_ONLY = 0o444
_VERSION = re.compile(r"\.v(\d+)(?:\.jsonl)?$")


class FreezeError(Exception):
    """The freeze can't be written (for example, the target already exists)."""


# Inputs


class PostedCount(BaseModel):
    value: int | None = None
    source: Literal["option", "shortlist", "unknown"] = "unknown"
    shortlist_run: str | None = None


def resolve_posted_count(option: int | None, data_dir: Path, docket_id: str) -> PostedCount:
    """`--posted-count`, then the docket's row in the latest complete shortlist run, else
    unknown (spec 004, Open questions)."""
    if option is not None:
        return PostedCount(value=option, source="option")
    shortlist_dir = data_dir / "manifests" / "shortlist"
    if shortlist_dir.is_dir():
        from evidence_mapper.acquisition.manual_pdfs import latest_complete_run, load_run

        try:
            run = load_run(latest_complete_run(shortlist_dir))
        except FileNotFoundError:
            return PostedCount()
        for row in run.rows:
            if row.docket_id == docket_id and row.posted_comment_count is not None:
                return PostedCount(
                    value=row.posted_comment_count,
                    source="shortlist",
                    shortlist_run=run.run_dir.name,
                )
    return PostedCount()


class Selection(BaseModel):
    """FR-8a: an import of some of a docket's comments, labeled as such."""

    comment_ids: list[str]
    note: str

    @property
    def ids_sha256(self) -> str:
        return hashlib.sha256("\n".join(sorted(self.comment_ids)).encode()).hexdigest()


def read_selection_file(path: Path) -> list[str]:
    ids = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    return sorted({i for i in ids if i and not i.startswith("#")})


# Manifest rows


class AttachmentEntry(BaseModel):
    kind: Literal["attachment"] = "attachment"
    attachment_id: str
    comment_id: str
    n: int
    format: str
    url: str | None
    file: str | None = None
    sha256: str | None = None
    size_bytes: int | None = None
    status: Literal["extracted", "excluded", "missing"]
    reason: str | None = None
    pages_total: int = 0
    pages_with_text: int = 0
    excluded_pages: list[int] = Field(default_factory=list)
    extractor: str | None = None
    encoding: str | None = None


class Completeness(BaseModel):
    complete: bool
    reasons: list[str]
    notes: list[str]
    posted: PostedCount
    is_selection: bool
    selection_note: str | None
    comments_in_source: int
    comments_in_freeze: int
    selection_ids_not_found: list[str]
    comments_with_body: int
    comment_body_rows: int
    duplicate_comments_total: int
    comments_with_duplicates: int
    documents: int
    restricted_documents: int
    attachments_referenced: int
    attachments_present: int
    attachments_missing: list[str]
    attachments_extracted: int
    attachments_excluded: dict[str, int]
    pages_total: int
    pages_with_text: int
    unmatched_files: list[str]
    near_misses: list[str]
    unparsable_references: int
    unsafe_files: list[str]


class FreezeResult(BaseModel):
    freeze_id: str
    raw_dir: Path
    extracted_dir: Path
    manifest: Path
    report: Path
    completeness: Completeness


# Helpers


def next_version(data_dir: Path, docket_id: str) -> int:
    """One more than the highest version in raw/ or manifests/freezes/, so a deleted raw folder
    can't reuse a published number."""
    versions = [0]
    for folder in (data_dir / "raw", data_dir / "manifests" / "freezes"):
        if not folder.is_dir():
            continue
        for path in folder.iterdir():
            if path.name.startswith(f"{docket_id}.v"):
                match = _VERSION.search(path.name.removesuffix(".completeness.md"))
                if match:
                    versions.append(int(match.group(1)))
    return max(versions) + 1


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve(strict=True).relative_to(root.resolve(strict=True))
    except (ValueError, OSError):
        return False
    return True


def copy_hashed(src: Path, dst: Path) -> tuple[str, int]:
    """Copy `src` to a new file `dst` (never overwriting), hashing as it goes; then read-only."""
    digest = hashlib.sha256()
    size = 0
    with src.open("rb") as fin, dst.open("xb") as fout:
        for chunk in iter(lambda: fin.read(1 << 20), b""):
            digest.update(chunk)
            size += len(chunk)
            fout.write(chunk)
    os.chmod(dst, READ_ONLY)
    return digest.hexdigest(), size


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _attachment_entry(
    ref: AttachmentRef,
    source_root: Path,
    files_dir: Path,
    max_file_bytes: int,
    min_chars: int,
    freeze_id: str,
    pages: list[PageRow],
) -> AttachmentEntry:
    entry = AttachmentEntry(
        attachment_id=ref.attachment_id,
        comment_id=ref.comment_id,
        n=ref.n,
        format=ref.format,
        url=ref.url,
        status="missing",
    )
    path = ref.file
    if path is None:
        entry.reason = "no_file"
        return entry
    entry.file = path.name
    if path.is_symlink():
        entry.status, entry.reason = "excluded", "symlink"
        return entry
    if not _inside(path, source_root):
        entry.status, entry.reason = "excluded", "outside_source"
        return entry
    size = path.stat().st_size
    if size > max_file_bytes:
        entry.status, entry.reason, entry.size_bytes = "excluded", "too_large", size
        return entry
    frozen = files_dir / path.name
    entry.sha256, entry.size_bytes = copy_hashed(path, frozen)
    extraction = extract_file(frozen, ref.format, min_chars)
    entry.pages_total = extraction.pages_total
    entry.pages_with_text = extraction.pages_with_text
    entry.excluded_pages = extraction.excluded_pages
    entry.extractor = extraction.extractor
    entry.encoding = extraction.encoding
    reason = exclusion_reason(extraction)
    if reason:
        entry.status, entry.reason = "excluded", reason
        return entry
    entry.status = "extracted"
    for number, text in extraction.pages:
        pages.append(
            page_row(
                freeze_id, ref.attachment_id, "attachment", number, text, entry.extractor or ""
            )
        )
    return entry


def _comment_row(item: Item) -> dict[str, Any]:
    body = item.body or ""
    return {
        "kind": "comment",
        "item_id": item.item_id,
        "document_type": item.document_type,
        "subtype": item.subtype,
        "posted_date": item.posted_date,
        "received_date": item.received_date,
        "comment_on": item.comment_on,
        "duplicate_comments": item.duplicate_comments,
        "has_body": bool(body),
        "body_chars": len(body),
        "body_sha256": _sha256_text(body) if body else None,
        "attachments_referenced": len(item.attachments),
    }


def _document_row(item: Item) -> dict[str, Any]:
    return {
        "kind": "document",
        "item_id": item.item_id,
        "document_type": item.document_type,
        "subtype": item.subtype,
        "posted_date": item.posted_date,
        "restricted": item.restricted,
    }


def _items_jsonl(items: list[Item], entries: dict[str, AttachmentEntry]) -> list[dict[str, Any]]:
    rows = []
    for item in items:
        row = item.model_dump(mode="json")
        for att in row["attachments"]:
            entry = entries.get(att["attachment_id"])
            att["file"] = entry.file if entry and entry.sha256 else None
        rows.append(row)
    return rows


def assess(
    record: DocketRecord,
    comments: list[Item],
    selection: Selection | None,
    not_found: list[str],
    posted: PostedCount,
    entries: list[AttachmentEntry],
    body_rows: int,
) -> Completeness:
    problems = record.problems
    missing = [e.attachment_id for e in entries if e.status == "missing"]
    unsafe = [
        e.file or e.attachment_id for e in entries if e.reason in ("symlink", "outside_source")
    ] + [p.name for p in problems if p.kind == "symlink"]
    unparsable = sum(1 for p in problems if p.kind == "unparsable_reference")
    excluded = Counter(e.reason or "" for e in entries if e.status == "excluded")
    reasons: list[str] = []
    notes: list[str] = []
    if missing:
        reasons.append(f"{len(missing)} referenced attachment(s) have no file")
    if unparsable:
        reasons.append(f"{unparsable} attachment reference(s) could not be parsed")
    if unsafe:
        reasons.append(f"{len(unsafe)} file(s) excluded as symbolic links or outside the source")
    if not_found:
        reasons.append(f"{len(not_found)} selected comment ID(s) are not in the source")
    if selection is None and posted.value is not None and len(comments) != posted.value:
        reasons.append(f"{len(comments)} comments in the source, {posted.value} posted")
    if posted.value is None:
        notes.append("Posted comment count unknown: only internal consistency was checked.")
    if selection is not None:
        notes.append(
            f"Selection of {len(comments)} comments"
            + (f" of {posted.value} posted" if posted.value is not None else "")
            + f": {selection.note}"
        )
    near = [p.name for p in problems if p.kind == "near_miss"]
    if near:
        notes.append(f"{len(near)} file(s) look like browser duplicates and were not used")
    return Completeness(
        complete=not reasons,
        reasons=reasons,
        notes=notes,
        posted=posted,
        is_selection=selection is not None,
        selection_note=selection.note if selection else None,
        comments_in_source=len(record.comments()),
        comments_in_freeze=len(comments),
        selection_ids_not_found=not_found,
        comments_with_body=sum(1 for c in comments if c.body),
        comment_body_rows=body_rows,
        duplicate_comments_total=sum(c.duplicate_comments or 0 for c in comments),
        comments_with_duplicates=sum(1 for c in comments if (c.duplicate_comments or 0) > 1),
        documents=len(record.documents()),
        restricted_documents=sum(1 for d in record.documents() if d.restricted),
        attachments_referenced=len(entries),
        attachments_present=sum(1 for e in entries if e.sha256),
        attachments_missing=missing,
        attachments_extracted=sum(1 for e in entries if e.status == "extracted"),
        attachments_excluded=dict(sorted(excluded.items())),
        pages_total=sum(e.pages_total for e in entries),
        pages_with_text=sum(e.pages_with_text for e in entries),
        unmatched_files=[p.name[:120] for p in problems if p.kind == "unmatched_file"],
        near_misses=[n[:120] for n in near],
        unparsable_references=unparsable,
        unsafe_files=[u[:120] for u in unsafe],
    )


def _ratio(n: int, d: int) -> str:
    """`n/d (p%)`, with one decimal when rounding would show 100% for less than all."""
    if not d:
        return f"{n}/{d}"
    share = n / d
    pct = f"{share:.1%}" if n < d and round(share * 100) >= 100 else f"{share:.0%}"
    return f"{n}/{d} ({pct})"


def render_report(header: dict[str, Any], c: Completeness) -> str:
    verdict = "**Complete.**" if c.complete else "**Incomplete:** " + "; ".join(c.reasons) + "."
    posted = (
        f"{c.posted.value} (from {c.posted.source}"
        + (f", run {c.posted.shortlist_run}" if c.posted.shortlist_run else "")
        + ")"
        if c.posted.value is not None
        else "unknown"
    )
    lines = [
        f"# Freeze {header['freeze_id']}: completeness",
        "",
        f"- **Docket:** {header['docket_id']}",
        f"- **Created (UTC):** {header['created_at']}",
        f"- **Source:** {header['source']['obtained']} (adapter {header['source']['adapter']} "
        f"v{header['source']['adapter_version']})",
        f"- **Tool:** {header['tool']} {header['tool_version']}, "
        f"commit `{header['git_commit'] or 'unknown'}`",
        f"- {verdict}",
        "",
        "Metadata only: IDs, counts, hashes, formats and reasons. No comment text, titles or "
        "submitter details.",
        "",
        "## Comments",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Posted comments | {posted} |",
        f"| Comments in the source | {c.comments_in_source} |",
        f"| Comments in this freeze | {c.comments_in_freeze}"
        + (" (selection)" if c.is_selection else "")
        + " |",
        f"| With a body | {_ratio(c.comments_with_body, c.comments_in_freeze)} |",
        f"| `Duplicate Comments` summed | {c.duplicate_comments_total} |",
        f"| Comments standing for more than one submission | {c.comments_with_duplicates} |",
        f"| Documents (rules, supporting material; metadata only) | {c.documents} |",
        f"| Restricted documents | {c.restricted_documents} |",
        "",
        "## Attachments",
        "",
        "| Measure | Value |",
        "|---|---|",
        f"| Referenced by comments | {c.attachments_referenced} |",
        f"| Present and frozen | {_ratio(c.attachments_present, c.attachments_referenced)} |",
        f"| Missing | {len(c.attachments_missing)} |",
        f"| Text extracted | {_ratio(c.attachments_extracted, c.attachments_referenced)} |",
        f"| Pages with text | {_ratio(c.pages_with_text, c.pages_total)} |",
        f"| Unparsable references | {c.unparsable_references} |",
        "",
    ]
    if c.attachments_excluded:
        lines += ["| Excluded, by reason | Attachments |", "|---|---|"]
        lines += [f"| `{k}` | {v} |" for k, v in c.attachments_excluded.items()]
        lines.append("")
    for title, values in (
        ("Missing attachments", c.attachments_missing),
        ("Selected comment IDs not in the source", c.selection_ids_not_found),
        ("Unmatched files (not used)", c.unmatched_files),
        ("Possible browser duplicates (not used)", c.near_misses),
        ("Unsafe files (not read)", c.unsafe_files),
    ):
        if values:
            lines += [f"## {title}", ""] + [f"- `{v}`" for v in values] + [""]
    if c.notes:
        lines += ["## Notes", ""] + [f"- {n}" for n in c.notes] + [""]
    lines += [
        "## Method",
        "",
        f"- Text extraction: PDF with {header['pdf_extractor']} (a page needs at least "
        f"{header['text_min_chars']} non-whitespace characters), TXT as one page, comment "
        "bodies from the CSV. Other formats are frozen but not extracted.",
        f"- Normalization {header['normalization']}: line endings, Unicode NFC, soft hyphens and "
        "non-breaking spaces, de-hyphenation at line ends, collapsed whitespace "
        "(`pipeline/src/evidence_mapper/acquisition/text.py`).",
        "",
    ]
    return "\n".join(lines)


# The freeze


def freeze_record(
    record: DocketRecord,
    data_dir: Path,
    *,
    posted: PostedCount,
    selection: Selection | None = None,
    obtained_on: str | None = None,
    max_file_mb: float = DEFAULT_MAX_FILE_MB,
    min_chars: int = TEXT_MIN_CHARS,
    now: datetime | None = None,
    commit: str | None = None,
) -> FreezeResult:
    now = now or datetime.now(UTC)
    version = next_version(data_dir, record.docket_id)
    freeze_id = f"{record.docket_id}.v{version}"
    raw_dir = data_dir / "raw" / freeze_id
    extracted_dir = data_dir / "extracted" / freeze_id
    manifest_dir = data_dir / "manifests" / "freezes"
    for target in (raw_dir, extracted_dir):
        if target.exists():
            raise FreezeError(f"{target} already exists")

    all_comments = record.comments()
    not_found: list[str] = []
    if selection is not None:
        wanted = set(selection.comment_ids)
        present = {c.item_id for c in all_comments}
        not_found = sorted(wanted - present)
        comments = [c for c in all_comments if c.item_id in wanted]
    else:
        comments = all_comments

    tag = uuid.uuid4().hex[:8]
    tmp_raw = data_dir / "raw" / f".tmp-{freeze_id}-{tag}"
    tmp_extracted = data_dir / "extracted" / f".tmp-{freeze_id}-{tag}"
    try:
        (tmp_raw / "source").mkdir(parents=True)
        (tmp_raw / "files").mkdir()
        tmp_extracted.mkdir(parents=True)

        source_rows: list[dict[str, Any]] = []
        for meta in record.metadata_files:
            if meta.is_symlink() or not _inside(meta, record.source_root):
                raise FreezeError(f"metadata file {meta.name} is a link or outside the source")
            sha, size = copy_hashed(meta, tmp_raw / "source" / meta.name)
            source_rows.append(
                {"kind": "source_file", "file": f"source/{meta.name}", "sha256": sha,
                 "size_bytes": size}
            )  # fmt: skip

        pages: list[PageRow] = []
        entries: list[AttachmentEntry] = []
        max_bytes = int(max_file_mb * MB)
        for comment in comments:
            body = normalize(comment.body or "")
            if body:
                pages.append(
                    page_row(freeze_id, comment.item_id, "comment_body", 1, body, BODY_EXTRACTOR)
                )
            for ref in comment.attachments:
                entries.append(
                    _attachment_entry(
                        ref,
                        record.source_root,
                        tmp_raw / "files",
                        max_bytes,
                        min_chars,
                        freeze_id,
                        pages,
                    )  # fmt: skip
                )
        body_rows = sum(1 for p in pages if p.source == "comment_body")
        by_id = {e.attachment_id: e for e in entries}
        items = record.documents() + comments
        _write_jsonl(tmp_extracted / "items.jsonl", _items_jsonl(items, by_id))
        _write_jsonl(tmp_extracted / "pages.jsonl", [p.model_dump() for p in pages])

        completeness = assess(record, comments, selection, not_found, posted, entries, body_rows)
        header = {
            "kind": "header",
            "freeze_id": freeze_id,
            "docket_id": record.docket_id,
            "version": version,
            "created_at": now.astimezone(UTC).isoformat(timespec="seconds"),
            "source": {
                **record.source.model_dump(mode="json"),
                "obtained_on": obtained_on,
            },
            "posted": posted.model_dump(),
            "selection": {
                "is_selection": selection is not None,
                "note": selection.note if selection else None,
                "comment_count": len(comments),
                "comment_ids_sha256": selection.ids_sha256 if selection else None,
            },
            "tool": "evidence-mapper import",
            "tool_version": __version__,
            "git_commit": commit,
            "pdf_extractor": PDF_EXTRACTOR,
            "normalization": NORMALIZATION,
            "text_min_chars": min_chars,
            "max_file_mb": max_file_mb,
            "complete": completeness.complete,
            "reasons": completeness.reasons,
            "counts": {
                "items": len(items),
                "comments": len(comments),
                "documents": len(record.documents()),
                "attachments_referenced": len(entries),
                "attachments_present": completeness.attachments_present,
                "page_rows": len(pages),
            },
        }
        problem_rows = [
            {"kind": "problem", "problem": p.kind, "name": p.name[:200], "item_id": p.item_id}
            for p in record.problems
        ]
        rows = (
            [header]
            + source_rows
            + [_document_row(d) for d in record.documents()]
            + [_comment_row(c) for c in comments]
            + [e.model_dump() for e in entries]
            + problem_rows
        )
        os.replace(tmp_raw, raw_dir)
        os.replace(tmp_extracted, extracted_dir)
    except BaseException:
        for tmp in (tmp_raw, tmp_extracted):
            if tmp.exists():
                for f in tmp.rglob("*"):
                    if f.is_file():
                        os.chmod(f, 0o644)
                shutil.rmtree(tmp, ignore_errors=True)
        raise

    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest = manifest_dir / f"{freeze_id}.jsonl"
    report = manifest_dir / f"{freeze_id}.completeness.md"
    _write_jsonl(manifest, rows)
    report.write_text(render_report(header, completeness), encoding="utf-8")
    logger.info(
        "freeze %s: %d comments, %d/%d attachments frozen, %d page rows, complete=%s",
        freeze_id,
        len(comments),
        completeness.attachments_present,
        len(entries),
        len(pages),
        completeness.complete,
    )
    return FreezeResult(
        freeze_id=freeze_id,
        raw_dir=raw_dir,
        extracted_dir=extracted_dir,
        manifest=manifest,
        report=report,
        completeness=completeness,
    )


def default_commit() -> str | None:
    return git_commit()
