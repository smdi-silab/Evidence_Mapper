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


def _decisions(env: AnnEnv, tmp: Path, drop: int = 0) -> Path:
    from evidence_mapper.annotate.pass3_adjudicate import disagreements
    from evidence_mapper.runs.baseline import load_pass3

    sid = f"{env.freeze_id}.t"
    todo = disagreements(
        load_pass3(env.data_dir, sid, "ann-a"), load_pass3(env.data_dir, sid, "ann-b")
    )
    body = {
        "decided_by": "claude-code",
        "decided_on": "2099-01-01",
        "rubric": "v1.1",
        "decisions": [
            {
                "pair_id": p,
                "label": "RELATED_COMPATIBLE",
                "subtype": "refines",
                "reason": f"{ANN_SENTINEL} reason",
            }
            for p in todo[drop:]
        ],
    }
    path = tmp / "decisions.json"
    path.write_text(json.dumps(body))
    return path


def test_pass3_adjudication_then_r5_on_it(a_env: AnnEnv, tmp_path: Path) -> None:
    sid = f"{a_env.freeze_id}.t"
    args = ["annotate", "adjudicate3", sid, "--a", "ann-a", "--b", "ann-b", "--decisions"]
    bad = runner.invoke(app, [*args, str(_decisions(a_env, tmp_path, drop=1))])
    assert bad.exit_code == 1 and "missing" in bad.output
    ok = runner.invoke(app, [*args, str(_decisions(a_env, tmp_path))])
    assert ok.exit_code == 0, ok.output
    summary_path = a_env.data_dir / "manifests" / "annotation" / sid / "pass3-adjudication.json"
    summary = json.loads(summary_path.read_text())
    assert summary["pairs"] == 6 and summary["disagreements"] == 5
    assert summary["final_labels"] == {"RELATED_COMPATIBLE": 5, "UNRELATED": 1}
    assert ANN_SENTINEL not in summary_path.read_text() + ok.output
    r5 = runner.invoke(
        app,
        [
            "run",
            "baseline-tune",
            "r5",
            a_env.split_id,
            "--set",
            "t",
            "--tau-eq",
            "0.85",
            "--pair-target",
            "adjudicated",
        ],
    )
    run_id = _ok(r5)
    assert load_manifest(a_env.data_dir, run_id).versions["pass3_target"] == "adjudicated"


def test_pass3_adjudication_refuses_holdout(a_env: AnnEnv, tmp_path: Path) -> None:
    sid = f"{a_env.freeze_id}.holdout"
    result = runner.invoke(
        app,
        ["annotate", "adjudicate3", sid, "--a", "x", "--b", "y", "--decisions", str(tmp_path)],
    )
    assert result.exit_code == 1


def test_t24_retrieve_run_then_select_r7(a_env: AnnEnv) -> None:
    run_id = _ok(
        runner.invoke(
            app, ["run", "retrieve", a_env.split_id, "--set", "t", "--pair-target", "ann-a"]
        )
    )
    m = load_manifest(a_env.data_dir, run_id)
    assert (m.stage, m.variant, m.calls.calls) == ("retrieve-r7", "C", 0)
    assert m.versions["pass3_target"] == "ann-a"
    assert m.versions["deciding_mode"] == "issue_filtered"
    assert {f"candidates_embeddings_k{k}" for k in (5, 10, 20, 50)} <= set(m.counts)
    assert ANN_SENTINEL not in (runs_manifest_dir(a_env.data_dir) / f"{run_id}.json").read_text()
    report = json.loads((run_work_dir(a_env.data_dir, run_id) / "report.json").read_text())
    assert [o["name"] for o in report["scores"]["selection"]["R7"]] == ["5", "10", "20", "50"]
    assert set(report["scores"]["r7"]) == {"issue_filtered", "embeddings"}
    sel = runner.invoke(app, ["run", "select", "R7", "--run", run_id])
    assert sel.exit_code == 0, sel.output
    assert "R7 retrieval K: choice 20 (not_data_driven" in sel.output  # tiny fixture: default


def test_t24_group_pair_found_by_any_member_pair_and_no_clusters() -> None:
    from evidence_mapper.evaluation.recall_k import RelevantPair, recall_at_k
    from evidence_mapper.runs.retrieve import lifted

    groups = {"o1": "g1", "o2": "g1", "o3": "g2", "o4": "g3"}
    relevant = [
        RelevantPair(a="g1", b="g2", stratum="recommendation", weight=10.0),
        RelevantPair(a="g1", b="g3", stratum="recommendation", weight=10.0),
        RelevantPair(a="o1", b="o2", stratum="within_group", weight=1.0),
    ]
    # o2-o3 links g1 and g2; o1-o2 (same group) isn't a candidate, so it isn't found.
    res = recall_at_k(5, relevant, lifted({("o2", "o3")}, groups))
    assert (res.weighted.weighted_x, res.weighted.weighted_n) == (10.0, 21.0)
    assert (res.weighted.raw.x, res.weighted.raw.n) == (1, 3)
