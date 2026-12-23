"""g0b-acceptability task 5.6: `g0b freeze` writes frozen.json once; scored commands refuse a
changed prompt, a changed constant, a missing freeze and a dirty tree."""

from __future__ import annotations

from pathlib import Path

import pytest
from fake_annotation import AnnEnv
from g0b_helper import CLEAN, freeze, g0b, setup

from evidence_mapper.evaluation.g0 import cli as g0_cli
from evidence_mapper.evaluation.g0b import cli as g0b_cli
from evidence_mapper.evaluation.g0b import constants as k
from evidence_mapper.evaluation.g0b import freeze as fz
from evidence_mapper.models.prompts import prompt_path
from evidence_mapper.split.manifest import GitInfo

REFUSED = g0_cli.REFUSED


@pytest.fixture
def env(ann_env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    setup(ann_env, monkeypatch)
    return ann_env


def _scored(env: AnnEnv) -> str:
    """A scored command that reaches the freeze check before any call."""
    return g0b(env, "validity", "--run", "1", "--budget-usd", "0.5", code=REFUSED)


def test_no_freeze_refused_and_freeze_written_once(
    env: AnnEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    from g0b_helper import prepare

    prepare(env)
    monkeypatch.setattr(g0b_cli, "git_info", lambda: CLEAN)
    assert "No G0b freeze" in _scored(env)
    monkeypatch.setattr(
        g0b_cli, "git_info", lambda: GitInfo(code_commit="0" * 40, worktree_clean=False)
    )
    assert "uncommitted changes" in g0b(env, "freeze", code=REFUSED)
    freeze(env, monkeypatch)
    frozen = fz.load_freeze(env.data_dir)
    roles = {f.role for f in frozen.config.files}
    assert {"prompt:u2m", "constants", "anchor_grids", "dev30_grids"} <= roles
    assert {"instructions:reader-u2m", "instructions:lead-review"} <= roles
    assert "never overwritten" in g0b(env, "freeze", code=REFUSED)


def test_changed_prompt_refused(
    env: AnnEnv, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    freeze(env, monkeypatch)
    changed = tmp_path / "v2.md"
    changed.write_text(prompt_path("g0-u2@v2").read_text() + "\nchanged\n")
    monkeypatch.setattr(fz, "prompt_path", lambda pid: changed)
    out = _scored(env)
    assert "differs from the G0b freeze" in out and "prompt:u2m" in out


def test_changed_constant_refused(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    freeze(env, monkeypatch)
    monkeypatch.setattr(k, "D_MAX", 0.2)
    out = _scored(env)
    assert "thresholds.d_max: frozen '0.1', now '0.2'" in out


def test_dirty_tree_refused(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    freeze(env, monkeypatch)
    monkeypatch.setattr(
        g0b_cli, "git_info", lambda: GitInfo(code_commit="0" * 40, worktree_clean=False)
    )
    assert "uncommitted changes" in _scored(env)
