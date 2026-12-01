import shutil
import subprocess
from pathlib import Path

import httpx
import pytest
from fake_api import (
    PDF_SENTINEL,
    SENTINEL_COMMENT_TEXT,
    SENTINEL_COMMENT_TITLE,
    SENTINEL_NAME,
    FakeDownloads,
    FakeRegulationsGov,
    small_docket,
    standard_dockets,
)
from typer.testing import CliRunner

from evidence_mapper import __version__
from evidence_mapper.acquisition import report
from evidence_mapper.acquisition.shortlist import ShortlistOptions
from evidence_mapper.cli import app
from evidence_mapper.config import Settings

runner = CliRunner()


def test_ac1_help_exits_zero() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "evidence-mapper" in result.output or "Usage" in result.output


def test_ac1_entry_point_help() -> None:
    """AC-1: the installed `evidence-mapper` script runs and exits 0."""
    exe = shutil.which("evidence-mapper")
    assert exe is not None, "evidence-mapper entry point not installed; run `uv sync`"
    result = subprocess.run([exe, "--help"], capture_output=True, text=True, check=False)
    assert result.returncode == 0
    assert "Usage" in result.stdout


def test_ac2_version_prints_package_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.output.strip() == f"evidence-mapper {__version__}"
    assert __version__ == "0.1.0"


# `evidence-mapper shortlist` (spec 003, T8)

FAKE_KEY = "FAKE-KEY-cli-77ab02"


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    for name in Settings.env_names():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EVIDENCE_MAPPER_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "data"


@pytest.fixture
def fake_run(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    """Route `run_and_report` to the fake API and downloads, with no waiting."""
    docket, files = small_docket()
    api = FakeRegulationsGov([docket, *standard_dockets()])
    calls: dict[str, object] = {"api": api}
    real = report.run_and_report

    def run(api_key: str, options: ShortlistOptions, data_dir: Path, **kwargs: object) -> object:
        calls["options"] = options
        calls["api_key"] = api_key
        return real(
            api_key,
            options.model_copy(update={"min_interval": 0.0}),
            data_dir,
            api_transport=api.transport,
            download_transport=httpx.MockTransport(FakeDownloads(files)),
            sleep=lambda s: None,
            **kwargs,  # type: ignore[arg-type]
        )

    monkeypatch.setattr(report, "run_and_report", run)
    return calls


def test_ac8_shortlist_without_key_exits_nonzero_naming_variable(
    clean_env: Path, fake_run: dict[str, object]
) -> None:
    """AC-8: without the key, the command exits non-zero, names the variable, sends nothing."""
    result = runner.invoke(app, ["shortlist"])
    assert result.exit_code == 1
    assert "Missing required setting(s): REGULATIONS_GOV_API_KEY" in result.stderr
    assert "options" not in fake_run
    assert not clean_env.exists()


def test_shortlist_defaults_match_plan(
    clean_env: Path, fake_run: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REGULATIONS_GOV_API_KEY", FAKE_KEY)
    result = runner.invoke(app, ["shortlist"])
    assert result.exit_code == 0, result.output
    assert fake_run["options"] == ShortlistOptions()
    assert fake_run["api_key"] == FAKE_KEY


def test_shortlist_options_are_passed_and_outputs_printed(
    clean_env: Path, fake_run: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REGULATIONS_GOV_API_KEY", FAKE_KEY)
    args = [
        "shortlist",
        "--posted-from=2023-01-01",
        "--posted-to=2023-12-31",
        "--min-comments=1",
        "--max-comments=700",
        "--top=2",
        "--sample-comments=6",
        "--sample-pdfs=1",
        "--max-pdf-mb=40",
        "--budget=500",
        "--seed=3",
        "--on-rate-limit=wait",
        "--no-default-excludes",
        "--exclude-title=Fake Waste",
    ]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    opts = fake_run["options"]
    assert isinstance(opts, ShortlistOptions)
    assert (str(opts.posted_from), str(opts.posted_to)) == ("2023-01-01", "2023-12-31")
    assert (opts.min_comments, opts.max_comments, opts.top) == (1, 700, 2)
    assert (opts.sample_comments, opts.sample_pdfs, opts.max_pdf_mb) == (6, 1, 40)
    assert (opts.budget, opts.seed, opts.on_rate_limit) == (500, 3, "wait")
    assert opts.exclude_title_patterns == ["Fake Waste"]
    out = result.stdout
    assert "phase 1: discovering EPA final rules" in out
    assert "phase 4: sampling comments for the top 2 dockets" in out
    assert "Complete: every phase finished." in out
    run_dirs = list((clean_env / "manifests" / "shortlist").iterdir())
    assert len(run_dirs) == 1
    for name in ("summary.md", "shortlist.jsonl", "run.json"):
        assert f"Wrote {run_dirs[0] / name}" in out


def test_shortlist_budget_stop_exits_zero_and_says_so(
    clean_env: Path, fake_run: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REGULATIONS_GOV_API_KEY", FAKE_KEY)
    result = runner.invoke(app, ["shortlist", "--budget=3"])
    assert result.exit_code == 0, result.output
    assert "API requests: 3 of 3" in result.stdout
    assert "Stopped early: request budget spent" in result.stdout


def test_shortlist_rate_limit_stop_exits_zero(
    clean_env: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REGULATIONS_GOV_API_KEY", FAKE_KEY)
    real = report.run_and_report

    def run(api_key: str, options: ShortlistOptions, data_dir: Path, **kwargs: object) -> object:
        return real(
            api_key,
            options,
            data_dir,
            api_transport=httpx.MockTransport(lambda r: httpx.Response(429)),
            sleep=lambda s: None,
            **kwargs,  # type: ignore[arg-type]
        )

    monkeypatch.setattr(report, "run_and_report", run)
    result = runner.invoke(app, ["shortlist"])
    assert result.exit_code == 0, result.output
    assert "Stopped early: rate limited (HTTP 429)" in result.stdout


def test_shortlist_rejects_inverted_ranges(
    clean_env: Path, fake_run: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REGULATIONS_GOV_API_KEY", FAKE_KEY)
    result = runner.invoke(app, ["shortlist", "--min-comments=900", "--max-comments=100"])
    assert result.exit_code == 2
    assert "options" not in fake_run


def test_ac7_cli_output_and_logs_hold_no_text_or_key(
    clean_env: Path, fake_run: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-7 through the CLI: stdout, stderr (including logs at DEBUG) and every output file."""
    monkeypatch.setenv("REGULATIONS_GOV_API_KEY", FAKE_KEY)
    monkeypatch.setenv("EVIDENCE_MAPPER_LOG_LEVEL", "DEBUG")
    result = runner.invoke(app, ["shortlist", "--min-comments=1", "--sample-comments=6"])
    assert result.exit_code == 0, result.output
    assert "GET /comments/" in result.stderr  # logs were captured
    texts = {"stdout": result.stdout, "stderr": result.stderr}
    for file in (clean_env / "manifests").rglob("*"):
        if file.is_file():
            texts[str(file)] = file.read_text(encoding="utf-8")
    assert len(texts) == 5
    for name, text in texts.items():
        for sentinel in (
            SENTINEL_COMMENT_TEXT,
            SENTINEL_COMMENT_TITLE,
            SENTINEL_NAME,
            PDF_SENTINEL,
            "SENTINEL",
            FAKE_KEY,
        ):
            assert sentinel not in text, f"{sentinel!r} found in {name}"
