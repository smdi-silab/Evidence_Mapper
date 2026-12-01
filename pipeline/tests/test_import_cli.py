"""Tests for the spec 004 commands: import, attachment-links, collect-attachments. No network."""

import json
from pathlib import Path

import httpx
import pytest
from fake_api import PDF_SENTINEL, pdf_bytes
from fake_docket import (
    AUTHOR_SENTINEL,
    BODY_SENTINEL,
    DOCKET,
    TITLE_SENTINEL,
    FakeComment,
    build_source,
)
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import Settings

runner = CliRunner()
TEXT = f"{PDF_SENTINEL} The criteria lack monitoring data for these lakes."


@pytest.fixture
def data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    for name in Settings.env_names():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EVIDENCE_MAPPER_DATA_DIR", str(tmp_path / "data"))

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("network request attempted")

    monkeypatch.setattr(httpx.Client, "send", refuse)
    return tmp_path / "data"


def comments() -> list[FakeComment]:
    return [
        FakeComment(3, attachments=["pdf", "pdf"]),
        FakeComment(4, attachments=["txt"]),
        FakeComment(5),
    ]


def source(data_dir: Path, with_files: bool = True) -> tuple[Path, list[FakeComment]]:
    cs = comments()
    files = (
        {
            cs[0].file_name(1): pdf_bytes([TEXT]),
            cs[0].file_name(2): pdf_bytes([TEXT, None]),
            cs[1].file_name(1): TEXT.encode(),
        }
        if with_files
        else {}
    )
    return build_source(data_dir / "sources" / DOCKET, cs, files), cs


def test_import_writes_freeze_and_prints_summary(data_dir: Path) -> None:
    source(data_dir)
    result = runner.invoke(app, ["import", DOCKET, "--posted-count", "3"])
    assert result.exit_code == 0, result.output
    assert f"Freeze {DOCKET}.v1" in result.stdout
    assert "Comments: 3; posted: 3 (option)" in result.stdout
    assert "Attachments: 3/3 frozen, 3 extracted; pages with text 3/4" in result.stdout
    assert "Complete." in result.stdout
    assert (data_dir / "raw" / f"{DOCKET}.v1" / "files").is_dir()
    assert (data_dir / "manifests" / "freezes" / f"{DOCKET}.v1.jsonl").is_file()


def test_import_selection_requires_note(data_dir: Path, tmp_path: Path) -> None:
    _, cs = source(data_dir)
    ids = tmp_path / "ids.txt"
    ids.write_text(f"{cs[0].id}\n# a comment line\n{cs[2].id}\n", encoding="utf-8")
    result = runner.invoke(app, ["import", DOCKET, "--comments", str(ids)])
    assert result.exit_code == 2
    result = runner.invoke(
        app, ["import", DOCKET, "--comments", str(ids), "--selection-note", "two for testing"]
    )
    assert result.exit_code == 0, result.output
    assert "Comments: 2 (selection)" in result.stdout
    header = json.loads(
        (data_dir / "manifests" / "freezes" / f"{DOCKET}.v1.jsonl").read_text().splitlines()[0]
    )
    assert header["selection"]["note"] == "two for testing"


def test_import_records_obtained_on(data_dir: Path) -> None:
    source(data_dir)
    result = runner.invoke(app, ["import", DOCKET, "--obtained-on", "2026-12-01"])
    assert result.exit_code == 0, result.output
    header = json.loads(
        (data_dir / "manifests" / "freezes" / f"{DOCKET}.v1.jsonl").read_text().splitlines()[0]
    )
    assert header["source"]["obtained_on"] == "2026-12-01"
    assert "posted: unknown (unknown)" in result.stdout


def test_import_bad_source_exits_1(data_dir: Path) -> None:
    result = runner.invoke(app, ["import", DOCKET])
    assert result.exit_code == 1
    assert "source folder not found" in result.stderr


def test_attachment_links_page(data_dir: Path) -> None:
    root, cs = source(data_dir, with_files=False)
    (root / "attachments" / cs[0].file_name(1)).write_bytes(pdf_bytes([TEXT]))
    result = runner.invoke(app, ["attachment-links", DOCKET])
    assert result.exit_code == 0, result.output
    assert "3 attachment links (1 already downloaded)" in result.stdout
    page = (root / "links.html").read_text(encoding="utf-8")
    for c in cs[:2]:
        for url in c.urls():
            assert f'href="{url}"' in page
    assert 'class="have"' in page
    assert "SENTINEL" not in page


def test_collect_moves_exact_names_only(data_dir: Path, tmp_path: Path) -> None:
    root, cs = source(data_dir, with_files=False)
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / cs[0].file_name(1)).write_bytes(b"%PDF-one")
    (downloads / cs[0].file_name(2).replace(".pdf", " (1).pdf")).write_bytes(b"%PDF-dup")
    (downloads / "unrelated.pdf").write_bytes(b"%PDF-x")
    (root / "attachments" / cs[1].file_name(1)).write_bytes(b"already here")
    (downloads / cs[1].file_name(1)).write_bytes(b"newer copy")
    result = runner.invoke(app, ["collect-attachments", DOCKET, "--from", str(downloads)])
    assert result.exit_code == 0, result.output
    assert "Moved 1 file(s)" in result.stdout
    assert "Already present, left in place: 1" in result.stdout
    assert "looks like a browser duplicate" in result.stdout
    assert "Still missing: 1 of 3" in result.stdout
    assert (root / "attachments" / cs[0].file_name(1)).read_bytes() == b"%PDF-one"
    assert (root / "attachments" / cs[1].file_name(1)).read_bytes() == b"already here"
    assert (downloads / "unrelated.pdf").exists()
    assert (downloads / cs[1].file_name(1)).exists()  # not overwritten, not moved


def test_ac7_import_cli_outputs_and_logs_hold_no_text(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-7 through the CLI: stdout, stderr (DEBUG logs) and committed outputs."""
    monkeypatch.setenv("EVIDENCE_MAPPER_LOG_LEVEL", "DEBUG")
    source(data_dir)
    result = runner.invoke(app, ["import", DOCKET, "--posted-count", "3"])
    assert result.exit_code == 0, result.output
    assert "freeze " in result.stderr  # logs were captured
    texts = {"stdout": result.stdout, "stderr": result.stderr}
    for f in (data_dir / "manifests").rglob("*"):
        if f.is_file():
            texts[str(f)] = f.read_text(encoding="utf-8")
    assert len(texts) == 4
    for name, text in texts.items():
        for sentinel in (BODY_SENTINEL, TITLE_SENTINEL, AUTHOR_SENTINEL, PDF_SENTINEL, "SENTINEL"):
            assert sentinel not in text, f"{sentinel!r} in {name}"
