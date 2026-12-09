"""T19: variant A runs through the CLI on the annotation fixture (FR-7, FR-12, AC-10)."""

import json
import re
import shutil
from pathlib import Path

import pytest
from annotate_flow import full_flow
from fake_annotation import ANN_SENTINEL, AnnEnv
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.extraction import baseline as base
from evidence_mapper.models.prices import runs_manifest_dir
from evidence_mapper.retrieval.embed import HashEmbedder
from evidence_mapper.runs import cli as runs_cli
from evidence_mapper.runs import design as design_mod
from evidence_mapper.runs.design import DesignInfo
from evidence_mapper.runs.manifest import load_manifest, run_work_dir

runner = CliRunner()
pytest.importorskip("scipy")


@pytest.fixture
def a_env(ann_env: AnnEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    full_flow(ann_env, tmp_path, sentinel=ANN_SENTINEL)
    issues = ann_env.data_dir / "manifests" / "issues"
    shutil.copy(REPO_ROOT / "data/manifests/issues/issues.v1.json", issues / "issues.v1.json")
    monkeypatch.setattr(
        design_mod,
        "check_design",
        lambda: DesignInfo(version="v1", commit="c" * 40, sha256="d" * 64),
    )
    monkeypatch.setattr(runs_cli, "check_design", design_mod.check_design)
    monkeypatch.setattr(runs_cli, "_embedder", lambda settings: HashEmbedder())
    lexicons = tmp_path / "lexicons"
    lexicons.mkdir()
    shutil.copy(base.lexicon_path("v1"), lexicons / "cues.v1.json")
    monkeypatch.setattr(base, "LEXICON_DIR", lexicons)
    return ann_env


def _ok(result: object) -> str:
    assert result.exit_code == 0, result.output  # type: ignore[attr-defined]
    out: str = result.output  # type: ignore[attr-defined]
    assert ANN_SENTINEL not in out
    return re.search(r"run (\S+):", out).group(1)  # type: ignore[union-attr]


def _check_run(env: AnnEnv, run_id: str, rule: str | None) -> None:
    m = load_manifest(env.data_dir, run_id)
    assert m.variant == "A" and m.calls.calls == 0
    assert set(m.reports) == {"report.json", "report.md"}
    committed = (runs_manifest_dir(env.data_dir) / f"{run_id}.json").read_text()
    assert ANN_SENTINEL not in committed
    report = json.loads((run_work_dir(env.data_dir, run_id) / "report.json").read_text())
    if rule:
        assert report["scores"]["selection"][rule]


def test_t19_r3_r4_r5_and_end_to_end(a_env: AnnEnv) -> None:
    split = a_env.split_id
    r3 = _ok(runner.invoke(app, ["run", "baseline-tune", "r3", split, "--set", "t"]))
    _check_run(a_env, r3, "R3")
    r4 = _ok(runner.invoke(app, ["run", "baseline-tune", "r4", split, "--set", "t"]))
    _check_run(a_env, r4, "R4")
    sel = runner.invoke(app, ["run", "select", "R4", "--run", r4])
    assert sel.exit_code == 0, sel.output
    assert "choice 0.85" in sel.output  # thin evidence: the default stands
    r5 = runner.invoke(
        app,
        [
            "run",
            "baseline-tune",
            "r5",
            split,
            "--set",
            "t",
            "--tau-eq",
            "0.85",
            "--pair-target",
            "ann-a",
        ],
    )
    _check_run(a_env, _ok(r5), "R5")
    e2e = _ok(runner.invoke(app, ["run", "baseline", split, "--set", "t", "--k", "5"]))
    _check_run(a_env, e2e, None)
    m = load_manifest(a_env.data_dir, e2e)
    assert m.k == 5 and m.thresholds == {"tau_eq": 0.85, "tau_r": 0.70}


def test_t19_r5_needs_a_named_pair_target(a_env: AnnEnv) -> None:
    result = runner.invoke(
        app, ["run", "baseline-tune", "r5", a_env.split_id, "--set", "t", "--tau-eq", "0.85"]
    )
    assert result.exit_code == 1
    assert "--pair-target" in result.output


def test_t19_refuses_holdout(a_env: AnnEnv) -> None:
    result = runner.invoke(app, ["run", "baseline-tune", "r3", a_env.split_id, "--set", "holdout"])
    assert result.exit_code == 2
