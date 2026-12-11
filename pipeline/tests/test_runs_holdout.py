"""Spec 008 T1 and T3: the holdout run guard and budget (FR-1, AC-1 to AC-3)."""

import json
import shutil
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest
from fake_annotation import HoldoutEnv
from holdout_flow import batch

from evidence_mapper.config import REPO_ROOT
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.fake import FakeAdapter
from evidence_mapper.runs import holdout as h
from evidence_mapper.runs.freeze import FreezeError
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import splits_dir

LOCAL_ONLY = not (REPO_ROOT / "data/annotations/dev/challenge/challenge.v1.jsonl").exists()


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def test_ac1_dirty_paths_names_changes_but_not_own_outputs(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@example.invalid")
    _git(tmp_path, "config", "user.name", "t")
    (tmp_path / "prompt.md").write_text("v1\n")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "init")
    assert h.dirty_paths(tmp_path) == []
    (tmp_path / "prompt.md").write_text("v2\n")
    runs = tmp_path / "data" / "manifests" / "runs"
    runs.mkdir(parents=True)
    (runs / "run-x.json").write_text("{}\n")
    (runs / "holdout-step7.json").write_text("{}\n")
    assert h.dirty_paths(tmp_path) == ["prompt.md"]


def test_ac1_dirty_tree_refused_no_call(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = FakeAdapter([])
    monkeypatch.setattr(h, "dirty_paths", lambda repo: ["pipeline/prompts/p2/v1.md"])
    with pytest.raises(h.HoldoutRefusal, match="p2/v1.md"):
        h.check_holdout_run(REPO_ROOT / "data", REPO_ROOT)
    assert adapter.call_count == 0


def test_ac1_changed_frozen_file_refused_no_call(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = FakeAdapter([])
    monkeypatch.setattr(h, "dirty_paths", lambda repo: [])

    def changed(*args: object, **kwargs: object) -> None:
        raise FreezeError("docs/annotation-rubric.md: sha256 differs from frozen step5")

    monkeypatch.setattr(h, "check_frozen", changed)
    with pytest.raises(h.HoldoutRefusal, match="annotation-rubric.md"):
        h.check_holdout_run(REPO_ROOT / "data", REPO_ROOT)
    assert adapter.call_count == 0


@pytest.mark.skipif(LOCAL_ONLY, reason="needs the gitignored challenge set (local only)")
def test_real_frozen_configuration_holds() -> None:
    """The committed freeze matches the code as it stands (no drift from spec 008's code)."""
    from evidence_mapper.models.limits import load_limits
    from evidence_mapper.runs.pilot import check_frozen

    data = REPO_ROOT / "data"
    limits = load_limits(data / "manifests" / "runs" / h.LIMITS_FILE)
    assert check_frozen(data, h.FROZEN_NAME, limits, REPO_ROOT).name == h.FROZEN_NAME


def _adopted(monkeypatch: pytest.MonkeyPatch, env: HoldoutEnv, n: int) -> None:
    monkeypatch.setattr(h, "adopted_comment_ids", lambda data_dir, set_id: tuple(env.reps[:n]))


def test_ac2_select_refuses_dev_and_unadopted(
    holdout_env: HoldoutEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = holdout_env
    assert batch(env, 10).exit_code == 0
    _adopted(monkeypatch, env, 5)
    index = SplitIndex.load(split_path(splits_dir(env.data_dir), env.split_id))
    got = h.select(env.data_dir, index, env.freeze_id)
    assert got.comment_ids == tuple(env.reps[:5])
    assert h.select(env.data_dir, index, env.freeze_id, [env.reps[1]]).comment_ids == (env.reps[1],)
    for bad in (env.dev, env.reps[7], env.unmarked, "no-such-comment"):
        with pytest.raises(h.HoldoutRefusal, match=bad):
            h.select(env.data_dir, index, env.freeze_id, [env.reps[0], bad])


def test_ac2_adopted_ids_need_a_reviewed_adoption(holdout_env: HoldoutEnv) -> None:
    with pytest.raises(h.HoldoutRefusal, match="No adopted"):
        h.adopted_comment_ids(holdout_env.data_dir, holdout_env.set_id)
    with pytest.raises(h.HoldoutRefusal, match="isn't the holdout"):
        h.adopted_comment_ids(holdout_env.data_dir, f"{holdout_env.freeze_id}.dev30")


def _estimate(total: str) -> cost_mod.Estimate:
    return cost_mod.Estimate(
        lines=[], total_usd=Decimal(total), price_file_sha256="x", assumptions={}
    )


def test_ac3_over_budget_refused_before_call(tmp_path: Path) -> None:
    runs = tmp_path / "manifests" / "runs"
    runs.mkdir(parents=True)
    shutil.copy(REPO_ROOT / "data" / "manifests" / "runs" / h.BUDGET_FILE, runs)
    with pytest.raises(cost_mod.BudgetRefusal, match="--budget-usd"):
        h.gate_budget(tmp_path, _estimate("5"), None)
    with pytest.raises(cost_mod.BudgetRefusal, match="exceeds --budget-usd"):
        h.gate_budget(tmp_path, _estimate("5"), Decimal("4"))
    h.gate_budget(tmp_path, _estimate("5"), Decimal("5"))
    (runs / "run-a.json").write_text(
        json.dumps({"phase": "holdout", "cost": {"measured_usd": "38"}})
    )
    with pytest.raises(cost_mod.BudgetRefusal, match="phase 'holdout'"):
        h.gate_budget(tmp_path, _estimate("5"), Decimal("5"))
