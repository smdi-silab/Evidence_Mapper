"""Frozen fixture dockets for spec 005 tests, built with the real import (spec 004).

Only made-up text. Bodies and attachment pages may carry sentinel strings, so tests can check
that no comment text reaches committed outputs, stdout or logs.
"""

from datetime import UTC, datetime
from pathlib import Path

import pymupdf
from fake_api import pdf_bytes
from fake_docket import DOCKET, FakeComment, build_source

from evidence_mapper.acquisition.freeze import PostedCount, freeze_record
from evidence_mapper.acquisition.sources.csv_export import CsvExportAdapter

NOW = datetime(2099, 5, 1, tzinfo=UTC)

TEXT_SENTINEL = "SENTINEL-SPLIT-TEXT-91b4"

LETTER = (
    f"{TEXT_SENTINEL} I am writing to support stronger dissolved oxygen criteria for the "
    "Delaware River. "
    "Atlantic sturgeon and shortnose sturgeon depend on the estuary for spawning and nursery "
    "habitat, and low oxygen in summer months threatens the survival of juvenile fish. "
    "The proposed criteria should apply year round in the urban reach, and the agency should "
    "require wastewater plants to cut ammonia discharges on a firm schedule. Please adopt the "
    "most protective option and fund the monitoring needed to show progress. Thank you for "
    "considering my comment on this important rule for the river and the people who live near it."
)
UNRELATED = [
    "The compliance costs for small municipal utilities are not justified by the record. EPA "
    "should extend the schedule by ten years and provide grant funding before any new permit "
    "limits take effect, since ratepayers in our township cannot absorb the increase.",
    "Temperature and salinity data from the upper estuary were not used in the model. The "
    "technical support document relies on a single year of monitoring, which is too short to "
    "characterize variability, and the agency should rerun the analysis with the full record.",
    "Our organization supports the rule but asks that the designated use for the zone between "
    "river miles 108 and 70 be clarified, because the preamble and the regulatory text appear "
    "to describe the boundary differently, which will cause confusion in permit writing.",
]


def _lines(text: str, width: int = 12) -> str:
    words = text.split()
    return "\n".join(" ".join(words[i : i + width]) for i in range(0, len(words), width))


def _variant(text: str, swap: tuple[str, str], extra: str) -> str:
    return text.replace(*swap) + " " + extra


def build_freeze(
    tmp_path: Path,
    comments: list[FakeComment],
    files: dict[str, bytes] | None = None,
) -> tuple[Path, str]:
    """Freeze `comments` (and attachment `files`, name -> bytes) into `tmp_path/data`.

    Returns (data_dir, freeze_id).
    """
    root = build_source(tmp_path / "src", comments, files)
    data_dir = tmp_path / "data"
    record = CsvExportAdapter(root, DOCKET).read()
    result = freeze_record(
        record,
        data_dir,
        posted=PostedCount(value=len(comments), source="option"),
        now=NOW,
        commit="abc123",
    )
    return data_dir, result.freeze_id


def campaign_freeze(tmp_path: Path) -> tuple[Path, str, dict[str, list[str]]]:
    """Six campaign copies (one exact, three edited, one as a PDF behind a cover body) and
    three unrelated comments.

    Returns (data_dir, freeze_id, {"campaign": [...], "unrelated": [...]}).
    """
    copies = [
        LETTER,
        LETTER,  # an exact copy
        _variant(LETTER, ("Thank you", "Thanks"), "Sincerely, a resident of Camden."),
        _variant(LETTER, ("summer months", "the summer"), "Signed, a fisherman."),
        _variant(LETTER, ("firm schedule", "clear schedule"), ""),
    ]
    cs = [FakeComment(100 + i, body=t) for i, t in enumerate(copies)]
    pdf_copy = FakeComment(110, body="See attached file(s)", attachments=["pdf"])
    cs.append(pdf_copy)
    cs += [FakeComment(120 + i, body=t) for i, t in enumerate(UNRELATED)]
    files = {
        pdf_copy.file_name(1): pdf_bytes(
            [_lines(_variant(LETTER, ("Please", "We ask you to"), ""))]
        )
    }
    data_dir, freeze_id = build_freeze(tmp_path, cs, files)
    ids = {"campaign": [c.id for c in cs[:6]], "unrelated": [c.id for c in cs[6:]]}
    return data_dir, freeze_id, ids


HEADING_SENTINEL = "SENTINEL-HEADING-5e0c"
RUNNING_HEADER = "Comments of the River Utility Authority"


def long_pdf(pages: int, headings: dict[int, str], *, toc: bool, scanned: bool = False) -> bytes:
    """A PDF of `pages` pages. Headings (page -> text) are in 20-point type over 11-point body
    text, with a 14-point running header on every page. With `toc`, the headings also go in
    the table of contents. With `scanned`, pages hold only a drawn shape (no text layer)."""
    doc = pymupdf.open()
    for n in range(1, pages + 1):
        page = doc.new_page()
        if scanned:
            page.draw_rect(pymupdf.Rect(50, 50, 300, 300), color=(0, 0, 0), fill=(0.5, 0.5, 0.5))
            continue
        page.insert_text((72, 40), RUNNING_HEADER, fontsize=14)
        y = 72
        if n in headings:
            page.insert_text((72, y), headings[n], fontsize=20)
            y += 30
        for i in range(6):
            page.insert_text((72, y + 16 * i), f"Body line {i} on page {n} about river flows.")
    if toc and not scanned:
        doc.set_toc([[1, text, n] for n, text in sorted(headings.items())])
    data = doc.tobytes()
    doc.close()
    return data
