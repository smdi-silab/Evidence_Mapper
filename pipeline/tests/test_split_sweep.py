"""Tests for `split sweep` (spec 005: FR-4, FR-14)."""

from pathlib import Path

import httpx
import pytest
from fake_freeze import TEXT_SENTINEL, campaign_freeze
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import Settings

runner = CliRunner()


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, str, dict[str, list[str]]]:
    data_dir, freeze_id, ids = campaign_freeze(tmp_path)
    for name in Settings.env_names():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EVIDENCE_MAPPER_DATA_DIR", str(data_dir))

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("network request attempted")

    monkeypatch.setattr(httpx.Client, "send", refuse)
    return data_dir, freeze_id, ids


def test_sweep_writes_report_with_ids_and_scores_only(
    env: tuple[Path, str, dict[str, list[str]]],
) -> None:
    data_dir, freeze_id, ids = env
    result = runner.invoke(app, ["split", "sweep", freeze_id, "--thresholds", "0.6,0.9,0.99"])
    assert result.exit_code == 0, result.output
    report = data_dir / "manifests" / "splits" / f"{freeze_id}.sweep.md"
    text = report.read_text()
    assert TEXT_SENTINEL not in text and TEXT_SENTINEL not in result.output
    assert "Delaware" not in text  # no comment words at all
    # Thresholds run high to low, and clusters never increase as the threshold falls.
    rows = [line for line in text.splitlines() if line.startswith("| 0.")]
    taus = [float(r.split("|")[1]) for r in rows]
    counts = [int(r.split("|")[2]) for r in rows]
    assert taus == [0.99, 0.9, 0.6]
    assert counts == sorted(counts, reverse=True)
    # At 0.6 the whole campaign is one cluster, listed by its member IDs.
    section = text.split("## Threshold 0.60")[1]
    assert all(cid in section for cid in ids["campaign"])
    assert f"(6): {', '.join(sorted(ids['campaign']))}" in section


def test_sweep_rerun_is_identical(env: tuple[Path, str, dict[str, list[str]]]) -> None:
    data_dir, freeze_id, _ = env
    report = data_dir / "manifests" / "splits" / f"{freeze_id}.sweep.md"
    assert runner.invoke(app, ["split", "sweep", freeze_id]).exit_code == 0
    first = report.read_bytes()
    assert runner.invoke(app, ["split", "sweep", freeze_id]).exit_code == 0
    assert report.read_bytes() == first


def test_sweep_rejects_bad_thresholds_and_unknown_freeze(
    env: tuple[Path, str, dict[str, list[str]]],
) -> None:
    _, freeze_id, _ = env
    assert runner.invoke(app, ["split", "sweep", freeze_id, "--thresholds", "1.5"]).exit_code == 2
    result = runner.invoke(app, ["split", "sweep", "EPA-HQ-OW-2099-0010.v9"])
    assert result.exit_code == 1
