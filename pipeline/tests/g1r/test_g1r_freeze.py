"""g1r-qwen-review task 4.2: `g1r freeze` writes frozen.json once from a clean tree, refuses
changed inputs (stop criterion 1); `check` refuses a changed input or constant, and
`check_committed` an uncommitted or changed freeze (stop criterion 2)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fake_annotation import AnnEnv
from g1r_helper import DIRTY, RUNS, commit_freeze, freeze, outputs_path, ready

from evidence_mapper.evaluation.g0 import cli as g0_cli
from evidence_mapper.evaluation.g1r import constants as k
from evidence_mapper.evaluation.g1r import freeze as fz
from evidence_mapper.evaluation.g1r import guard as gd
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import splits_dir

REFUSED = g0_cli.REFUSED


@pytest.fixture
def env(ann_env: AnnEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    return ready(ann_env, tmp_path, monkeypatch)


def _check(env: AnnEnv) -> fz.FrozenG1r:
    index = SplitIndex.load(split_path(splits_dir(env.data_dir), k.SPLIT_ID))
    ids = gd.comments(env.data_dir, index)
    return fz.check(env.data_dir, f"{env.freeze_id}.dev30", ids)


def test_written_once_with_files_settings_and_thresholds(
    env: AnnEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = freeze(monkeypatch)
    assert "10 files hashed, 2 comments" in out
    frozen = fz.load_freeze(env.data_dir)
    assert [f.role for f in frozen.config.files] == [
        "outputs:run1",
        "manifest:run1",
        "outputs:run2",
        "outputs:run3",
        "dev30_grids",
        "g0b_frozen",
        "instructions:lead-review",
        "instructions:reader-u2m",
        "rubric",
        "constants",
    ]
    s = frozen.config.settings
    assert s["run_id"] == RUNS[0] and s["comment_ids"] == f"{env.main}; {env.long}"
    assert frozen.config.thresholds["d_max"] == "0.1"
    assert frozen.config.scoring["bootstrap_seed"] == "20261224"
    assert _check(env).code_commit == "0" * 40
    assert "never overwritten" in freeze(monkeypatch, code=REFUSED)


def test_dirty_tree_refused(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    assert "uncommitted changes" in freeze(monkeypatch, DIRTY, code=REFUSED)
    assert not fz.frozen_path(env.data_dir).exists()


def test_changed_input_hash_refused(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    path = outputs_path(env, RUNS[0])
    body = json.loads(path.read_text())
    path.write_text(json.dumps(body, indent=1))  # same content, other bytes
    out = freeze(monkeypatch, code=REFUSED)
    assert "stop criterion 1" in out and "outputs:run1" in out
    assert not fz.frozen_path(env.data_dir).exists()


def test_changed_input_after_freeze_refused(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    freeze(monkeypatch)
    path = outputs_path(env, RUNS[1])
    path.write_text(path.read_text() + "\n")
    with pytest.raises(fz.FreezeError, match="outputs:run2: .* changed"):
        _check(env)


def test_changed_constant_refused(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    freeze(monkeypatch)
    monkeypatch.setattr(k, "D_MAX", 0.2)
    with pytest.raises(fz.FreezeError, match="thresholds.d_max: frozen '0.1', now '0.2'"):
        _check(env)


def test_uncommitted_freeze_refused(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(fz.FreezeError, match="no G1r freeze"):
        fz.check_committed(env.data_dir)
    freeze(monkeypatch)
    with pytest.raises(fz.FreezeError, match="isn't committed"):
        fz.check_committed(env.data_dir)
    commit_freeze(env)
    fz.check_committed(env.data_dir)
    path = fz.frozen_path(env.data_dir)
    path.write_text(path.read_text() + "\n")
    with pytest.raises(fz.FreezeError, match="has changes since its commit"):
        fz.check_committed(env.data_dir)
