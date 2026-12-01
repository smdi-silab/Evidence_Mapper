"""Tests for text extraction and normalization (spec 004: FR-6, FR-7; AC-4, AC-5)."""

from pathlib import Path

import pymupdf
import pytest
from fake_api import pdf_bytes

from evidence_mapper.acquisition.text import (
    Exclusion,
    exclusion_reason,
    extract_file,
    extract_pdf,
    extract_txt,
    normalize,
    page_row,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("a\r\nb\rc", "a b c"),  # line endings, then whitespace
        ("Café", "Café"),  # NFC
        ("co­operate", "cooperate"),  # soft hyphen removed
        ("one two", "one two"),  # non-breaking space
        ("exam-\nple", "example"),  # de-hyphenation
        ("exam- \n  ple", "example"),  # spaces around the line break
        ("well-\nknown", "wellknown"),  # documented cost
        ("Clean Water-\nAct", "Clean Water- Act"),  # uppercase next: kept
        ("pages 10-\n12", "pages 10- 12"),  # digits: kept
        ("well-known", "well-known"),  # no line break: kept
        ("  many \t\n\n spaces  ", "many spaces"),
    ],
)
def test_ac5_normalization_rules(raw: str, expected: str) -> None:
    """AC-5: each normalization rule gives the documented result."""
    assert normalize(raw) == expected


def test_ac5_normalization_is_idempotent() -> None:
    text = "The  Missouri lakes-\nand reservoirs\r\nrule text"
    assert normalize(normalize(text)) == normalize(text)


def test_ac5_locator_offsets_cut_exact_spans() -> None:
    """AC-5: a span cut by a row's offsets equals the row's text at those offsets."""
    text = normalize("Nutrient criteria for\nlakes and reser-\nvoirs are too strict.")
    row = page_row("F.v1", "C-1_attachment_1", "attachment", 1, text, "pymupdf")
    assert row.text[row.char_start : row.char_end] == text
    start = row.text.index("reservoirs")
    span = row.text[start : start + len("reservoirs")]
    assert span == "reservoirs"
    assert len(row.text_sha256) == 64


def test_ac4_scanned_page_excluded_and_listed(tmp_path: Path) -> None:
    """AC-4: a text page gives a row; a page with no text layer is excluded and listed."""
    path = tmp_path / "a.pdf"
    path.write_bytes(pdf_bytes(["The proposed criteria are not supported by data.", None]))
    result = extract_pdf(path)
    assert result.pages_total == 2
    assert [n for n, _ in result.pages] == [1]
    assert result.excluded_pages == [2]
    assert result.pages[0][1] == "The proposed criteria are not supported by data."
    assert exclusion_reason(result) is None


def test_pdf_with_no_text_pages_is_excluded(tmp_path: Path) -> None:
    path = tmp_path / "scan.pdf"
    path.write_bytes(pdf_bytes([None, None]))
    result = extract_pdf(path)
    assert result.excluded_pages == [1, 2]
    assert exclusion_reason(result) == Exclusion.NO_TEXT_LAYER


def test_short_stamp_counts_as_no_text(tmp_path: Path) -> None:
    path = tmp_path / "stamp.pdf"
    path.write_bytes(pdf_bytes(["RECEIVED 3/1"]))  # under 20 non-whitespace characters
    assert extract_pdf(path).excluded_pages == [1]


def test_not_pdf_and_corrupt_and_encrypted(tmp_path: Path) -> None:
    html = tmp_path / "x.pdf"
    html.write_bytes(b"<html>error page</html>")
    assert extract_pdf(html).file_exclusion == Exclusion.NOT_PDF
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.7 garbage")
    assert extract_pdf(broken).file_exclusion == Exclusion.UNREADABLE
    locked = tmp_path / "locked.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "secret text on a locked page here")
    doc.save(locked, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    doc.close()
    assert extract_pdf(locked).file_exclusion == Exclusion.ENCRYPTED


def test_txt_utf8_cp1252_and_empty(tmp_path: Path) -> None:
    utf8 = tmp_path / "a.txt"
    utf8.write_text("Café data\r\nline two", encoding="utf-8")
    result = extract_txt(utf8)
    assert result.pages == [(1, "Café data line two")]
    assert result.encoding == "utf-8-sig"
    legacy = tmp_path / "b.txt"
    legacy.write_bytes("naïve – dash".encode("cp1252"))
    assert extract_txt(legacy).encoding == "cp1252"
    assert extract_txt(legacy).pages[0][1] == "naïve – dash"
    empty = tmp_path / "c.txt"
    empty.write_text("   \n", encoding="utf-8")
    assert exclusion_reason(extract_txt(empty)) == Exclusion.EMPTY


def test_other_formats_are_not_extracted(tmp_path: Path) -> None:
    path = tmp_path / "a.docx"
    path.write_bytes(b"PK\x03\x04")
    assert exclusion_reason(extract_file(path, "docx")) == "format_not_extracted:docx"
