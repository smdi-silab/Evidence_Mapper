"""Text extraction and normalization (spec 004, FR-6, FR-7; AM-09, DS-04).

Normalization v1, applied in this order:
1. Line endings `\\r\\n` and `\\r` become `\\n`.
2. Unicode NFC.
3. Soft hyphens (U+00AD) are removed; non-breaking spaces (U+00A0) become spaces.
4. De-hyphenation: a letter, a hyphen, a line break and a lowercase letter become the two letters
   joined (`exam-\\nple` -> `example`). Real compounds split at a line end are joined too
   (`well-\\nknown` -> `wellknown`), a documented cost.
5. Every run of whitespace, line breaks included, becomes one space; the ends are stripped.

A page row's locator is `item_id` + `page` + character offsets into that row's normalized `text`.
Extracted text is written only to the gitignored `data/extracted/`, never to logs.
"""

import hashlib
import logging
import re
import unicodedata
from enum import StrEnum
from pathlib import Path
from typing import Literal

import pymupdf
from pydantic import BaseModel, Field

from evidence_mapper.acquisition.pdf_text import EXTRACTOR as PDF_EXTRACTOR
from evidence_mapper.acquisition.pdf_text import TEXT_MIN_CHARS

logger = logging.getLogger(__name__)

NORMALIZATION = "v1"
TXT_EXTRACTOR = "txt"
BODY_EXTRACTOR = "csv"
EXTRACTED_FORMATS = frozenset({"pdf", "txt"})
PDF_SIGNATURE = b"%PDF-"

_DEHYPHENATE = re.compile(r"(?<=[^\W\d_])-[ \t]*\n[ \t]*(?=[^\W\d_])")
_WHITESPACE = re.compile(r"\s+")


def _join_if_lowercase(match: re.Match[str]) -> str:
    following = match.string[match.end()]
    return "" if following.islower() else match.group(0)


def normalize(text: str) -> str:
    """Normalization v1 (see the module docstring)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = unicodedata.normalize("NFC", text)
    text = text.replace("­", "").replace(" ", " ")
    text = _DEHYPHENATE.sub(_join_if_lowercase, text)
    return _WHITESPACE.sub(" ", text).strip()


def non_whitespace_chars(text: str) -> int:
    return sum(1 for ch in text if not ch.isspace())


class Exclusion(StrEnum):
    NO_TEXT_LAYER = "no_text_layer"
    NOT_PDF = "not_pdf"
    ENCRYPTED = "encrypted"
    UNREADABLE = "unreadable"
    EMPTY = "empty"
    FORMAT_NOT_EXTRACTED = "format_not_extracted"


class PageRow(BaseModel):
    """One row of pages.jsonl."""

    freeze_id: str
    item_id: str
    source: Literal["comment_body", "attachment"]
    page: int
    char_start: int = 0
    char_end: int
    text: str
    text_sha256: str
    extractor: str
    normalization: str = NORMALIZATION


def page_row(
    freeze_id: str,
    item_id: str,
    source: Literal["comment_body", "attachment"],
    page: int,
    text: str,
    extractor: str,
) -> PageRow:
    return PageRow(
        freeze_id=freeze_id,
        item_id=item_id,
        source=source,
        page=page,
        char_end=len(text),
        text=text,
        text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        extractor=extractor,
    )


class FileExtraction(BaseModel):
    """What extraction made of one attachment file. Text lives only in `pages`."""

    extractor: str | None = None
    pages_total: int = 0
    pages: list[tuple[int, str]] = Field(default_factory=list)  # (page number, normalized text)
    excluded_pages: list[int] = Field(default_factory=list)
    file_exclusion: str | None = None
    encoding: str | None = None

    @property
    def pages_with_text(self) -> int:
        return len(self.pages)


def extract_pdf(path: Path, min_chars: int = TEXT_MIN_CHARS) -> FileExtraction:
    """Per-page text. Pages under `min_chars` non-whitespace characters are excluded."""
    with path.open("rb") as f:
        if f.read(len(PDF_SIGNATURE)) != PDF_SIGNATURE:
            return FileExtraction(file_exclusion=Exclusion.NOT_PDF)
    try:
        doc = pymupdf.open(path)
    except Exception as err:  # PyMuPDF raises several types for broken files.
        logger.warning("PDF unreadable: %s", type(err).__name__)
        return FileExtraction(file_exclusion=Exclusion.UNREADABLE)
    result = FileExtraction(extractor=PDF_EXTRACTOR)
    with doc:
        if doc.needs_pass:
            return FileExtraction(file_exclusion=Exclusion.ENCRYPTED)
        try:
            for number, page in enumerate(doc, start=1):
                raw = page.get_text("text")
                result.pages_total += 1
                if non_whitespace_chars(raw) < min_chars:
                    result.excluded_pages.append(number)
                    continue
                result.pages.append((number, normalize(raw)))
        except Exception as err:
            logger.warning("PDF unreadable at page %d: %s", result.pages_total, type(err).__name__)
            return FileExtraction(file_exclusion=Exclusion.UNREADABLE)
    return result


def extract_txt(path: Path) -> FileExtraction:
    """The whole file as page 1. UTF-8, falling back to cp1252 (recorded)."""
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        return FileExtraction(file_exclusion=Exclusion.UNREADABLE)
    normalized = normalize(text)
    if not normalized:
        return FileExtraction(
            extractor=TXT_EXTRACTOR,
            pages_total=1,
            excluded_pages=[1],
            encoding=encoding,
            file_exclusion=Exclusion.EMPTY,
        )
    return FileExtraction(
        extractor=TXT_EXTRACTOR, pages_total=1, pages=[(1, normalized)], encoding=encoding
    )


def extract_file(path: Path, fmt: str, min_chars: int = TEXT_MIN_CHARS) -> FileExtraction:
    fmt = fmt.lower()
    if fmt == "pdf":
        return extract_pdf(path, min_chars)
    if fmt == "txt":
        return extract_txt(path)
    return FileExtraction(file_exclusion=f"{Exclusion.FORMAT_NOT_EXTRACTED}:{fmt}")


def exclusion_reason(extraction: FileExtraction) -> str | None:
    """Why a file yielded no page rows, or None if it did."""
    if extraction.file_exclusion:
        return str(extraction.file_exclusion)
    if not extraction.pages:
        return Exclusion.NO_TEXT_LAYER if extraction.pages_total else Exclusion.EMPTY
    return None
