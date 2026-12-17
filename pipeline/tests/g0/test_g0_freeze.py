"""g0-unit task 5.5: the G0 freeze is written once from a clean tree, and scored commands
refuse a changed configuration (a changed prompt here) or a dirty tree."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import g0_freeze_helper
import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from test_g0_grid_cli import _make_set, _pilots_present
from test_g0_validity_cli import _answer
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.evaluation.g0 import cli as g0_cli
from evidence_mapper.evaluation.g0 import freeze as fz
from evidence_mapper.models.fake import FakeAdapter
from evidence_mapper.models.prompts import prompt_path
from evidence_mapper.split.manifest import GitInfo

runner = CliRunner()


@pytest.fixture
def env(ann_env: AnnEnv, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> AnnEnv:
    _make_set(ann_env, "dev30", ann_env.main, ann_env.long)
    _make_set(ann_env, "task10", ann_env.rep)
    _pilots_present(ann_env)
    assert runner.invoke(app, ["g0", "grid", f"{ann_env.freeze_id}.dev30"]).exit_code == 0
    g0_freeze_helper.prepare(ann_env)
    # The prompts are read from a copy, so the test can change one without touching the repo.
    prompts = tmp_path / "prompts"
    shutil.copytree(prompt_path("e1@v1").parent.parent, prompts)
    monkeypatch.setattr(fz, "prompt_path", lambda pid: prompt_path(pid, prompts))
    ann_env.prompts = prompts  # type: ignore[attr-defined]
    fake = FakeAdapter(_answer)
    monkeypatch.setattr(g0_cli, "_adapter", lambda settings: fake)
    monkeypatch.setattr(g0_cli, "git_info", lambda: g0_freeze_helper.CLEAN)
    ann_env.fake = fake  # type: ignore[attr-defined]
    return ann_env


def _sid(env: AnnEnv) -> str:
    return f"{env.freeze_id}.dev30"


def test_freeze_writes_once_with_hashes_and_no_text(env: AnnEnv) -> None:
    result = runner.invoke(app, ["g0", "freeze", _sid(env)])
    assert result.exit_code == 0, result.output
    body = fz.frozen_path(env.data_dir).read_text()
    assert ANN_SENTINEL not in body
    frozen = json.loads(body)
    roles = {f["role"] for f in frozen["config"]["files"]}
    assert {"prompt:u2", "prompt:u3", "prompt:u4", "prompt:u1", "grids", "anchor_order"} <= roles
    assert {"instructions:reader-u1", "instructions:lead-u2", "rubric", "issue_list"} <= roles
    assert frozen["config"]["scoring"]["bootstrap_b"] == "10000"
    assert frozen["config"]["settings"]["model_id"] == "qwen.qwen3-32b-v1:0"
    again = runner.invoke(app, ["g0", "freeze", _sid(env)])
    assert again.exit_code == g0_cli.REFUSED and "never overwritten" in again.output


def test_freeze_refuses_a_dirty_tree(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    dirty = GitInfo(code_commit="0" * 40, worktree_clean=False)
    monkeypatch.setattr(g0_cli, "git_info", lambda: dirty)
    result = runner.invoke(app, ["g0", "freeze", _sid(env)])
    assert result.exit_code == g0_cli.REFUSED and "uncommitted" in result.output
    assert not fz.frozen_path(env.data_dir).exists()


def test_a_changed_prompt_is_refused_by_scored_commands(env: AnnEnv) -> None:
    assert runner.invoke(app, ["g0", "freeze", _sid(env)]).exit_code == 0
    path = env.prompts / "g0-u3" / "v1.md"
    path.write_text(path.read_text() + "\nOne more rule.\n")
    run = runner.invoke(
        app, ["g0", "validity", _sid(env), "--unit", "u3", "--run", "1", "--budget-usd", "1"]
    )
    assert run.exit_code == g0_cli.REFUSED
    assert "prompt:u3" in run.output and "differs from the G0 freeze" in run.output
    assert "One more rule" not in run.output
    labels = env.data_dir / "work" / "labels.json"
    labels.write_text(json.dumps({"set_id": _sid(env), "unit": "u3", "comments": []}))
    imp = runner.invoke(
        app,
        ["g0", "import", _sid(env), "--unit", "u3", "--reader", "a", "--model-id", "m"]
        + ["--labels", str(labels)],
    )
    assert imp.exit_code == g0_cli.REFUSED and "prompt:u3" in imp.output
    assert env.fake.call_count == 0


def test_smoke_and_estimates_need_no_freeze_but_scored_runs_need_a_clean_tree(
    env: AnnEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    est = runner.invoke(app, ["g0", "validity", _sid(env), "--unit", "u2", "--estimate-only"])
    assert est.exit_code == 0, est.output
    assert runner.invoke(app, ["g0", "freeze", _sid(env)]).exit_code == 0
    dirty = GitInfo(code_commit="0" * 40, worktree_clean=False)
    monkeypatch.setattr(g0_cli, "git_info", lambda: dirty)
    run = runner.invoke(
        app, ["g0", "validity", _sid(env), "--unit", "u2", "--run", "1", "--budget-usd", "1"]
    )
    assert run.exit_code == g0_cli.REFUSED and "clean tree" in run.output
    assert env.fake.call_count == 0


def test_differences_name_roles_and_keys_only() -> None:
    f = fz.FrozenFile(role="prompt:u2", root="repo", path="p.md", sha256="a" * 64)
    a = fz.G0Config(set_id="s", files=[f], settings={"k": "1"}, readers={}, scoring={})
    b = a.model_copy(
        update={"files": [f.model_copy(update={"sha256": "b" * 64})], "settings": {"k": "2"}}
    )
    assert fz.differences(a, b) == ["prompt:u2: p.md changed", "settings.k: frozen '1', now '2'"]
    assert fz.differences(a, a) == []
