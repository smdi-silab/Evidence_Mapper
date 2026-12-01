"""CSV source adapter: a Regulations.gov bulk-download CSV plus attachments downloaded by hand
(spec 004, plan "CSV adapter"; ADR 0014).

Source folder layout:

    <source>/<any-name>.csv                         exactly one CSV, one row per docket item
    <source>/attachments/<comment-id>_attachment_<n>.<ext>

The CSV's `Comment` column holds comment bodies as plain text (checked against the API in T1).
`Attachment Files` holds comma-separated `downloads.regulations.gov` URLs. Downloaded files are
matched to them by exact name; nothing is renamed or guessed. Columns are found by header name.
Unknown columns are ignored, and title, author and submitter columns are never read.

The CSV is untrusted data: it is parsed, never executed, and only named columns are used.
"""

import csv
import logging
import re
from pathlib import Path
from urllib.parse import urlparse

from evidence_mapper.acquisition.sources.base import (
    AttachmentRef,
    DocketRecord,
    Item,
    SourceError,
    SourceInfo,
    SourceProblem,
)

logger = logging.getLogger(__name__)

ADAPTER_NAME = "regulations-gov-csv"
ADAPTER_VERSION = "1"
OBTAINED = "Regulations.gov bulk download (CSV); attachments downloaded in a browser"
ATTACHMENTS_DIR = "attachments"
DOWNLOAD_HOST = "downloads.regulations.gov"
CSV_FIELD_LIMIT = 1_000_000

REQUIRED_COLUMNS: tuple[str, ...] = (
    "Document ID",
    "Docket ID",
    "Document Type",
    "Posted Date",
    "Comment",
    "Attachment Files",
)
COMMENT_TYPE = "Public Submission"

_URL_PATH = re.compile(
    r"^/(?P<comment>[A-Za-z0-9-]+)/attachment_(?P<n>\d+)\.(?P<ext>[A-Za-z0-9]+)$"
)
_BROWSER_DUPLICATE = re.compile(r" ?\(\d+\)(?=\.[^.]+$)")


def attachment_file_name(comment_id: str, n: int, ext: str) -> str:
    return f"{comment_id}_attachment_{n}.{ext.lower()}"


def find_csv(root: Path) -> Path:
    """The single regular CSV file directly in `root`."""
    if not root.is_dir():
        raise SourceError(f"source folder not found: {root}")
    csvs = sorted(
        p
        for p in root.iterdir()
        if p.suffix.lower() == ".csv" and not p.is_symlink() and p.is_file()
    )
    if len(csvs) != 1:
        raise SourceError(f"expected exactly one CSV in {root}, found {len(csvs)}")
    return csvs[0]


def _cell(row: dict[str, str], column: str) -> str | None:
    value = (row.get(column) or "").strip()
    return value or None


def _int(value: str | None) -> int | None:
    return int(value) if value is not None and value.isdigit() else None


def read_rows(csv_path: Path) -> list[dict[str, str]]:
    csv.field_size_limit(CSV_FIELD_LIMIT)
    with csv_path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        header = reader.fieldnames or []
        missing = [c for c in REQUIRED_COLUMNS if c not in header]
        if missing:
            raise SourceError(f"{csv_path.name}: missing required column(s): {', '.join(missing)}")
        return list(reader)


def parse_attachment_refs(
    comment_id: str, cell: str | None
) -> tuple[list[AttachmentRef], list[SourceProblem]]:
    refs: dict[str, AttachmentRef] = {}
    problems: list[SourceProblem] = []
    for url in filter(None, (u.strip() for u in (cell or "").split(","))):
        parsed = urlparse(url)
        match = _URL_PATH.match(parsed.path)
        if (
            parsed.scheme != "https"
            or parsed.hostname != DOWNLOAD_HOST
            or match is None
            or match["comment"] != comment_id
        ):
            problems.append(
                SourceProblem(kind="unparsable_reference", name=url[:200], item_id=comment_id)
            )
            continue
        n = int(match["n"])
        ext = match["ext"].lower()
        name = attachment_file_name(comment_id, n, ext)
        refs[name] = AttachmentRef(
            attachment_id=f"{comment_id}_attachment_{n}",
            comment_id=comment_id,
            n=n,
            url=url,
            format=ext,
        )
    return sorted(refs.values(), key=lambda r: r.n), problems


def list_attachment_files(root: Path) -> tuple[dict[str, Path], list[SourceProblem]]:
    """Entries in `root/attachments/`, keyed by lower-cased name. A symbolic link is returned as
    the link itself, never followed; the freeze excludes it with reason `symlink`. A symlinked
    attachments folder is reported and not listed."""
    folder = root / ATTACHMENTS_DIR
    problems: list[SourceProblem] = []
    if folder.is_symlink():
        return {}, [SourceProblem(kind="symlink", name=ATTACHMENTS_DIR)]
    if not folder.is_dir():
        return {}, []
    files: dict[str, Path] = {}
    for path in sorted(folder.iterdir()):
        if path.is_symlink() or path.is_file():
            files[path.name.lower()] = path
        else:
            problems.append(SourceProblem(kind="unmatched_file", name=path.name))
    return files, problems


class CsvExportAdapter:
    """Reads `<root>/<one>.csv` and `<root>/attachments/` into a `DocketRecord`."""

    name = ADAPTER_NAME
    version = ADAPTER_VERSION

    def __init__(self, root: Path, docket_id: str) -> None:
        self.root = root
        self.docket_id = docket_id

    def read(self) -> DocketRecord:
        csv_path = find_csv(self.root)
        rows = read_rows(csv_path)
        wrong = {r.get("Docket ID", "").strip() for r in rows} - {self.docket_id}
        if wrong:
            raise SourceError(
                f"{csv_path.name}: rows for other dockets ({len(wrong)} distinct docket IDs); "
                f"expected only {self.docket_id}"
            )
        files, problems = list_attachment_files(self.root)
        matched: set[str] = set()
        items: list[Item] = []
        seen: set[str] = set()
        for row in rows:
            item_id = _cell(row, "Document ID")
            if item_id is None or item_id in seen:
                continue
            seen.add(item_id)
            is_comment = _cell(row, "Document Type") == COMMENT_TYPE
            refs: list[AttachmentRef] = []
            if is_comment:
                refs, ref_problems = parse_attachment_refs(item_id, _cell(row, "Attachment Files"))
                problems += ref_problems
                for ref in refs:
                    key = attachment_file_name(ref.comment_id, ref.n, ref.format).lower()
                    if key in files:
                        ref.file = files[key]
                        matched.add(key)
            items.append(
                Item(
                    item_id=item_id,
                    kind="comment" if is_comment else "document",
                    document_type=_cell(row, "Document Type"),
                    subtype=_cell(row, "Document Subtype"),
                    posted_date=_cell(row, "Posted Date"),
                    received_date=_cell(row, "Received Date"),
                    comment_on=_cell(row, "Comment on Document ID"),
                    duplicate_comments=_int(_cell(row, "Duplicate Comments")),
                    restricted=_cell(row, "Restrict Reason Type"),
                    body=(row.get("Comment") or None) if is_comment else None,
                    attachments=refs,
                )
            )
        expected = {
            attachment_file_name(r.comment_id, r.n, r.format).lower()
            for i in items
            for r in i.attachments
        }
        for key, path in files.items():
            if key in matched:
                continue
            if path.is_symlink():
                problems.append(SourceProblem(kind="symlink", name=path.name))
                continue
            base = _BROWSER_DUPLICATE.sub("", key)
            kind = "near_miss" if base in expected else "unmatched_file"
            problems.append(SourceProblem(kind=kind, name=path.name))
        logger.info(
            "csv source %s: %d items, %d comments, %d attachment files matched, %d problems",
            self.docket_id,
            len(items),
            sum(1 for i in items if i.kind == "comment"),
            len(matched),
            len(problems),
        )
        return DocketRecord(
            docket_id=self.docket_id,
            source=SourceInfo(adapter=self.name, adapter_version=self.version, obtained=OBTAINED),
            source_root=self.root,
            metadata_files=[csv_path],
            items=items,
            problems=problems,
        )


def expected_attachments(record: DocketRecord) -> list[AttachmentRef]:
    return [r for i in record.comments() for r in i.attachments]
