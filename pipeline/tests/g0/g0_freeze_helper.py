"""Test helper: put the G0 freeze in place on the annotation fixture, as `g0 freeze` would
from a clean tree, so scored commands (`g0 import`, scored `g0 validity`) can run."""

from __future__ import annotations

import shutil

from fake_annotation import AnnEnv
from typer.testing import CliRunner

from evidence_mapper.annotate.tasks import load_task_manifest
from evidence_mapper.cli import app
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation.g0 import freeze as fz
from evidence_mapper.split.manifest import GitInfo

CLEAN = GitInfo(code_commit="0" * 40, worktree_clean=True)


def prepare(env: AnnEnv) -> None:
    """The files a freeze lists that the fixture doesn't make: output limits, prices and the
    anchor order. Needs the dev30 grids file."""
    runs = env.data_dir / "manifests" / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    for name in ("prices.v1.json", "output-limits.v1.json"):
        shutil.copy(REPO_ROOT / "data" / "manifests" / "runs" / name, runs / name)
    if not fz.frozen_path(env.data_dir).with_name("anchor.json").exists():
        result = CliRunner().invoke(app, ["g0", "anchor-order", f"{env.freeze_id}.dev30"])
        assert result.exit_code == 0, result.output


def freeze(env: AnnEnv) -> fz.FrozenG0:
    prepare(env)
    sid = f"{env.freeze_id}.dev30"
    version = load_task_manifest(env.data_dir, sid).issue_list_version
    config = fz.current_config(env.data_dir, sid, version)
    frozen = fz.make_freeze(config, CLEAN)
    fz.write_freeze(env.data_dir, frozen)
    return frozen
