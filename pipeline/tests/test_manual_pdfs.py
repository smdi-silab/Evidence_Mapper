"""Tests for hand-downloaded PDFs (spec 003: FR-5a, AC-10, AC-11). No network."""

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fake_api import (
    PDF_SENTINEL,
    SMALL,
    FakeDownloads,
    FakeRegulationsGov,
    pdf_bytes,
    small_docket,
)
from typer.testing import CliRunner

from evidence_mapper.acquisition import manual_pdfs
from evidence_mapper.acquisition.regulations_gov import ResponseCache
from evidence_mapper.acquisition.report import run_and_report
from evidence_mapper.acquisition.shortlist import ShortlistOptions
from evidence_mapper.cli import app
from evidence_mapper.config import Settings

runner = CliRunner()
RUN_ID = "shortlist-20990101T000000Z"
OPTS = ShortlistOptions(min_comments=1, max_comments=10, sample_comments=6, min_interval=0)


@pytest.fixture
def data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    for name in Settings.env_names():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EVIDENCE_MAPPER_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "data"


def run_shortlist(
    data_dir: Path, downloads: FakeDownloads, options: ShortlistOptions = OPTS
) -> Path:
    docket, _ = small_docket()
    _, paths, _ = run_and_report(
        "FAKE-KEY",
        options,
        data_dir,
        run_id=RUN_ID,
        now=datetime(2099, 1, 1, tzinfo=UTC),
        api_transport=FakeRegulationsGov([docket]).transport,
        download_transport=httpx.MockTransport(downloads),
        sleep=lambda s: None,
    )
    return paths.out_dir


def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("network request attempted")

    monkeypatch.setattr(httpx.Client, "send", refuse)


def test_ac10_pdf_list_from_cache_matches_selection(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-10: the list is rebuilt from the cache with no requests, and names exactly the PDFs
    the run tried to download (all refused here, as in the live run)."""
    refused = FakeDownloads({})  # every download -> 404, like the live 403s
    run_dir = run_shortlist(data_dir, refused)
    attempted = sorted(str(r.url) for r in refused.requests)
    assert len(attempted) == 2  # the over-cap PDF is never selected

    no_network(monkeypatch)
    result = runner.invoke(app, ["shortlist-pdfs"])
    assert result.exit_code == 0, result.output
    assert "2 PDFs from 1 dockets" in result.stdout
    text = (run_dir / manual_pdfs.PDF_URLS_MD).read_text(encoding="utf-8")
    listed = sorted(
        line.split("<")[1].split(">")[0] for line in text.splitlines() if "<https" in line
    )
    assert listed == attempted
    assert f"data/manual_pdfs/{SMALL}/" in text


def test_ac10_list_pdfs_honours_run_options(data_dir: Path) -> None:
    run_dir = run_shortlist(data_dir, FakeDownloads({}), OPTS.model_copy(update={"sample_pdfs": 1}))
    data = manual_pdfs.load_run(run_dir)
    assert data.options.sample_pdfs == 1
    row = next(r for r in data.rows if r.docket_id == SMALL)
    listed = manual_pdfs.list_pdfs(
        row, data.options, ResponseCache(data_dir / "cache" / "regulations_gov")
    )
    assert len(listed.selected) == 1
    assert (listed.pdf_attachments, listed.over_size_cap) == (3, 1)


def test_shortlist_pdfs_unknown_docket_fails(data_dir: Path) -> None:
    run_shortlist(data_dir, FakeDownloads({}))
    result = runner.invoke(app, ["shortlist-pdfs", "--docket", "EPA-HQ-OAR-2099-9999"])
    assert result.exit_code == 1
    assert "Not sampled" in result.stderr


def test_shortlist_pdfs_cache_miss_fails(data_dir: Path) -> None:
    run_shortlist(data_dir, FakeDownloads({}))
    cache = ResponseCache(data_dir / "cache" / "regulations_gov")
    victim = cache._file(cache.key(f"/comments/{SMALL}-0001", {"include": "attachments"}))
    victim.unlink()
    result = runner.invoke(app, ["shortlist-pdfs"])
    assert result.exit_code == 1
    assert "Cache incomplete" in result.stderr


def test_ac11_measure_folder_reports_figures_without_text(data_dir: Path) -> None:
    """AC-11: one PDF with a text layer, one scanned; per-docket figures, no PDF text."""
    run_dir = run_shortlist(data_dir, FakeDownloads({}))
    folder = data_dir / "manual_pdfs" / SMALL
    folder.mkdir(parents=True)
    (folder / "attachment_1.pdf").write_bytes(pdf_bytes([PDF_SENTINEL, PDF_SENTINEL]))
    (folder / "attachment_1 (1).pdf").write_bytes(pdf_bytes([None]))
    (folder / "notes.txt").write_text(PDF_SENTINEL)  # not a PDF: ignored

    result = runner.invoke(app, ["measure-pdfs"])
    assert result.exit_code == 0, result.output
    assert f"{SMALL}: 2 PDFs measured, 2/3 pages with text, 1/2 PDFs mostly text" in result.stdout

    record = json.loads((run_dir / manual_pdfs.MANUAL_JSON).read_text(encoding="utf-8"))
    (docket,) = record["dockets"]
    assert docket["docket_id"] == SMALL
    assert (docket["pdfs_measured"], docket["pages_with_text"], docket["pages"]) == (2, 2, 3)
    assert docket["pdfs_mostly_text"] == 1
    assert all(len(f["sha256"]) == 64 for f in docket["files"])
    summary = (run_dir / manual_pdfs.MANUAL_MD).read_text(encoding="utf-8")
    assert f"| {SMALL} | 2 | 0 | 2/3 (67%) | 1/2 (50%) |" in summary
    for text in (json.dumps(record), summary, result.stdout, result.stderr):
        assert "SENTINEL" not in text
    assert (folder / "attachment_1.pdf").exists()  # the lead's files are kept


def test_measure_pdfs_reports_unreadable_files(data_dir: Path) -> None:
    run_dir = run_shortlist(data_dir, FakeDownloads({}))
    folder = data_dir / "manual_pdfs" / SMALL
    folder.mkdir(parents=True)
    (folder / "broken.pdf").write_bytes(b"not a pdf")
    result = runner.invoke(app, ["measure-pdfs"])
    assert result.exit_code == 0, result.output
    record = json.loads((run_dir / manual_pdfs.MANUAL_JSON).read_text(encoding="utf-8"))
    assert record["dockets"][0]["files"][0]["status"] == "unreadable"
    assert record["dockets"][0]["pdfs_measured"] == 0


def test_measure_pdfs_without_folder_fails(data_dir: Path) -> None:
    run_shortlist(data_dir, FakeDownloads({}))
    result = runner.invoke(app, ["measure-pdfs"])
    assert result.exit_code == 1
    assert "No folder" in result.stderr


def test_latest_complete_run_skips_stopped_runs(tmp_path: Path) -> None:
    for name, stopped in (("shortlist-1", False), ("shortlist-2", False), ("shortlist-3", True)):
        (tmp_path / name).mkdir()
        (tmp_path / name / "run.json").write_text(json.dumps({"stopped_early": stopped}))
    assert manual_pdfs.latest_complete_run(tmp_path).name == "shortlist-2"
