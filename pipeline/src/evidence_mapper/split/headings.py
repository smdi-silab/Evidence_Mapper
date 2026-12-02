"""Long-attachment headings and section selection (spec 005, FR-10; DS-03).

For each attachment over 15 pages:
- with a text layer: its headings go to a local, gitignored file, with page numbers. Headings
  come from the PDF's table of contents; if it has none, from a font-size rule (lines at least
  1.2x the document's median font size, at most 120 characters, not mostly digits, and not
  repeated on 3 or more pages, which marks running headers).
- with no text layer: recorded as excluded (`no_text_layer`), with no headings.

The committed sections file holds one entry per long attachment. The lead fills `pages` with
inclusive page ranges, chosen from the headings only, before any split exists. Rerunning keeps
every entry the lead has filled in. `split make` refuses while any text-bearing long
attachment still has `pages: null`.
"""

import json
import logging
import statistics
from collections import Counter
from pathlib import Path

import pymupdf
from pydantic import BaseModel, field_validator

from evidence_mapper.split.text import Freeze, FreezeAttachment, SplitInputError

logger = logging.getLogger(__name__)

LONG_ATTACHMENT_PAGES = 15
HEADING_SIZE_RATIO = 1.2
HEADING_MAX_CHARS = 120
RUNNING_HEADER_PAGES = 3
MAX_HEADINGS = 300


class Heading(BaseModel):
    level: int
    page: int
    text: str


class SectionEntry(BaseModel):
    comment_id: str
    pages_total: int
    pages: list[tuple[int, int]] | None = None
    excluded: str | None = None
    note: str | None = None

    @field_validator("pages")
    @classmethod
    def _ranges(cls, v: list[tuple[int, int]] | None) -> list[tuple[int, int]] | None:
        for start, end in v or []:
            if start < 1 or end < start:
                raise ValueError(f"bad page range [{start}, {end}]")
        return v


class SectionsFile(BaseModel):
    freeze_id: str
    long_attachment_pages: int = LONG_ATTACHMENT_PAGES
    attachments: dict[str, SectionEntry]

    def unfilled(self) -> list[str]:
        return [k for k, e in self.attachments.items() if e.excluded is None and e.pages is None]


def is_long(att: FreezeAttachment) -> bool:
    return (att.pages_total or 0) > LONG_ATTACHMENT_PAGES


def long_attachments(freeze: Freeze) -> list[FreezeAttachment]:
    return sorted(
        (a for c in freeze.comments.values() for a in c.attachments if is_long(a)),
        key=lambda a: a.attachment_id,
    )


def _has_text(att: FreezeAttachment) -> bool:
    return att.status == "extracted" and (att.pages_with_text or 0) > 0


def _font_headings(doc: pymupdf.Document) -> list[Heading]:
    lines: list[tuple[int, float, str]] = []
    sizes: list[float] = []
    for page_no, page in enumerate(doc, start=1):
        for block in page.get_text("dict").get("blocks", []):
            for line in block.get("lines", []):
                spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
                if not spans:
                    continue
                text = " ".join(s["text"].strip() for s in spans)
                size = max(s["size"] for s in spans)
                for s in spans:  # weight each size by its characters
                    sizes.extend([s["size"]] * len(s["text"].strip()))
                lines.append((page_no, size, text))
    if not sizes:
        return []
    median = statistics.median(sizes)
    repeats = Counter(text for _, _, text in lines)
    out = []
    for page_no, size, text in lines:
        letters = sum(ch.isalpha() for ch in text)
        digits = sum(ch.isdigit() for ch in text)
        if (
            size >= HEADING_SIZE_RATIO * median
            and len(text) <= HEADING_MAX_CHARS
            and letters >= 3
            and digits <= letters
            and repeats[text] < RUNNING_HEADER_PAGES
        ):
            out.append(Heading(level=1, page=page_no, text=text))
    return out[:MAX_HEADINGS]


def read_headings(path: Path) -> tuple[str, list[Heading]]:
    """Return (source, headings), where source is `toc`, `font-size` or `none`."""
    with pymupdf.open(path) as doc:
        toc = doc.get_toc(simple=True)
        if toc:
            items = [Heading(level=lvl, page=page, text=title.strip()) for lvl, title, page in toc]
            return "toc", items[:MAX_HEADINGS]
        found = _font_headings(doc)
    return ("font-size" if found else "none"), found


def build_sections(freeze: Freeze, existing: SectionsFile | None) -> SectionsFile:
    if existing is not None and existing.freeze_id != freeze.freeze_id:
        raise SplitInputError(f"Sections file is for {existing.freeze_id}, not {freeze.freeze_id}")
    old = existing.attachments if existing else {}
    entries: dict[str, SectionEntry] = {}
    for att in long_attachments(freeze):
        base = SectionEntry(comment_id=att.comment_id, pages_total=att.pages_total or 0)
        if not _has_text(att):
            base.excluded = att.reason or "no_text_layer"
        elif att.attachment_id in old:
            prior = old[att.attachment_id]
            base.pages, base.note = prior.pages, prior.note
        entries[att.attachment_id] = base
    return SectionsFile(freeze_id=freeze.freeze_id, attachments=entries)


def sections_path(splits: Path, freeze_id: str) -> Path:
    return splits / f"{freeze_id}.sections.json"


def load_sections(path: Path) -> SectionsFile | None:
    if not path.is_file():
        return None
    try:
        return SectionsFile.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as err:
        raise SplitInputError(f"Sections file {path} is not valid: {err}") from None


def write_sections(path: Path, sections: SectionsFile) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = sections.model_dump(mode="json")
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def render_headings(freeze: Freeze) -> tuple[str, dict[str, str]]:
    """The local headings file (holds document text), and each attachment's heading source."""
    lines = [
        f"# Long-attachment headings: {freeze.freeze_id}",
        "",
        "Local only: headings are document text. Choose sections from these headings, then",
        "enter inclusive page ranges in the committed sections file.",
    ]
    sources: dict[str, str] = {}
    for att in long_attachments(freeze):
        lines += ["", f"## {att.attachment_id}", ""]
        lines.append(f"- Comment: {att.comment_id}")
        lines.append(f"- Pages: {att.pages_total}; with text: {att.pages_with_text or 0}")
        if att.excluded_pages:
            lines.append(f"- Pages without text (always excluded): {att.excluded_pages}")
        if not _has_text(att):
            sources[att.attachment_id] = "excluded"
            lines.append(f"- Excluded: {att.reason or 'no_text_layer'} (not annotated)")
            continue
        if att.file is None:
            raise SplitInputError(f"Attachment {att.attachment_id} has no frozen file")
        source, headings = read_headings(freeze.files_dir / att.file)
        sources[att.attachment_id] = source
        lines.append(f"- Headings from: {source}")
        if source == "none":
            lines.append("- No headings found: choose by page from the table-of-contents page.")
        lines.append("")
        for h in headings:
            lines.append(f"{'  ' * (h.level - 1)}- p. {h.page}: {h.text}")
        logger.info("headings %s: %s, %d found", att.attachment_id, source, len(headings))
    return "\n".join(lines) + "\n", sources
