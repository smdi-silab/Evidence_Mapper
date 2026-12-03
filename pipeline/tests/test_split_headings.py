"""Tests for `split headings` and the sections file (spec 005: FR-10, FR-14; DS-03)."""

import json
from pathlib import Path

import pytest
from fake_docket import DOCKET, FakeComment
from fake_freeze import HEADING_SENTINEL, build_freeze, long_pdf
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import Settings
from evidence_mapper.split.headings import read_headings

runner = CliRunner()
HEADINGS = {1: "Introduction", 4: f"Dissolved Oxygen {HEADING_SENTINEL}", 12: "Costs to Utilities"}


@pytest.fixture
def long_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, str, list[str]]:
    cs = [
        FakeComment(400, body="See attached.", attachments=["pdf"]),  # 20 pages, with a TOC
        FakeComment(401, body="See attached.", attachments=["pdf"]),  # 18 pages, no TOC
        FakeComment(402, body="See attached.", attachments=["pdf"]),  # 30 pages, scanned
        FakeComment(403, body="See attached.", attachments=["pdf"]),  # 3 pages: not long
    ]
    files = {
        cs[0].file_name(1): long_pdf(20, HEADINGS, toc=True),
        cs[1].file_name(1): long_pdf(18, HEADINGS, toc=False),
        cs[2].file_name(1): long_pdf(30, {}, toc=False, scanned=True),
        cs[3].file_name(1): long_pdf(3, {1: "Short"}, toc=True),
    }
    data_dir, freeze_id = build_freeze(tmp_path, cs, files)
    for name in Settings.env_names():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EVIDENCE_MAPPER_DATA_DIR", str(data_dir))
    return data_dir, freeze_id, [f"{c.id}_attachment_1" for c in cs]


def test_headings_from_toc_only(long_env: tuple[Path, str, list[str]]) -> None:
    """FR-10 as amended: headings come from a table of contents only; large type without one
    is not treated as headings."""
    data_dir, freeze_id, atts = long_env
    files = data_dir / "raw" / freeze_id / "files"
    source, found = read_headings(files / f"{atts[0]}.pdf")
    assert source == "toc" and [(h.page, h.text) for h in found] == sorted(HEADINGS.items())
    source, found = read_headings(files / f"{atts[1]}.pdf")  # 20-point headings, no TOC
    assert (source, found) == ("none", [])


def test_headings_command_writes_local_headings_and_committed_sections(
    long_env: tuple[Path, str, list[str]],
) -> None:
    data_dir, freeze_id, atts = long_env
    result = runner.invoke(app, ["split", "headings", freeze_id])
    assert result.exit_code == 0, result.output
    sections_file = data_dir / "manifests" / "splits" / f"{freeze_id}.sections.json"
    sections = json.loads(sections_file.read_text())["attachments"]
    assert sorted(sections) == sorted(atts[:3])  # the 3-page attachment is not long
    assert sections[atts[0]]["pages"] is None and sections[atts[0]]["excluded"] is None
    assert sections[atts[2]]["excluded"] == "no_text_layer"
    local = (data_dir / "work" / "splits" / freeze_id / "headings.md").read_text()
    assert HEADING_SENTINEL in local  # from the table of contents
    assert "No table of contents" in local and "never by how much" in local
    assert HEADING_SENTINEL not in sections_file.read_text()  # committed: pages only
    assert HEADING_SENTINEL not in result.output
    assert DOCKET in result.output


def test_rerun_keeps_entered_pages(long_env: tuple[Path, str, list[str]]) -> None:
    data_dir, freeze_id, atts = long_env
    assert runner.invoke(app, ["split", "headings", freeze_id]).exit_code == 0
    path = data_dir / "manifests" / "splits" / f"{freeze_id}.sections.json"
    data = json.loads(path.read_text())
    data["attachments"][atts[0]]["pages"] = [[3, 7]]
    data["attachments"][atts[0]]["note"] = "oxygen section"
    path.write_text(json.dumps(data))
    assert runner.invoke(app, ["split", "headings", freeze_id]).exit_code == 0
    again = json.loads(path.read_text())["attachments"][atts[0]]
    assert again["pages"] == [[3, 7]] and again["note"] == "oxygen section"


def test_bad_page_range_is_rejected(long_env: tuple[Path, str, list[str]]) -> None:
    data_dir, freeze_id, atts = long_env
    assert runner.invoke(app, ["split", "headings", freeze_id]).exit_code == 0
    path = data_dir / "manifests" / "splits" / f"{freeze_id}.sections.json"
    data = json.loads(path.read_text())
    data["attachments"][atts[0]]["pages"] = [[7, 3]]
    path.write_text(json.dumps(data))
    assert runner.invoke(app, ["split", "headings", freeze_id]).exit_code == 1
