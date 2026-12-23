"""Test helper: G0b on the annotation fixture.

dev30 is {main}, the four pilot sets hold {rep}, so the anchor pool is {long}. `setup` builds
the sets, G0's dev30 grids, the anchor (with a rule that accepts the fixture's short
comments), its grid and the task files, as the commands would.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation.g0.grid import GridsFile
from evidence_mapper.evaluation.g0b import anchor_set
from evidence_mapper.evaluation.g0b.anchor_set import AnchorGridsFile
from evidence_mapper.split.manifest import GitInfo

runner = CliRunner()


class SmallRule(anchor_set.AnchorRule):
    """The fixture's pool comment is short: take any comment with a sentence."""

    min_sentences: int = 1


def make_set(env: AnnEnv, name: str, *ids: str) -> None:
    result = runner.invoke(
        app,
        ["annotate", "tasks", env.split_id, *ids, "--set", name, "--issues", str(env.issues_path)],
    )
    assert result.exit_code == 0, result.output


def g0b(env: AnnEnv, *args: str, code: int = 0) -> str:
    result = runner.invoke(app, ["g0b", *args, "--split", env.split_id])
    assert result.exit_code == code, result.output
    assert ANN_SENTINEL not in result.output
    return result.output


def setup(env: AnnEnv, monkeypatch: pytest.MonkeyPatch, *, anchor: bool = True) -> AnnEnv:
    monkeypatch.setattr(anchor_set, "AnchorRule", SmallRule)
    make_set(env, "dev30", env.main)
    make_set(env, "task10", env.rep)
    ann = env.data_dir / "manifests" / "annotation"
    src = ann / f"{env.freeze_id}.task10" / "tasks.json"
    for name in ("task10b", "task10c", "task10d"):
        d = ann / f"{env.freeze_id}.{name}"
        d.mkdir(parents=True, exist_ok=True)
        m = json.loads(src.read_text())
        m["set_id"] = f"{env.freeze_id}.{name}"
        (d / "tasks.json").write_text(json.dumps(m))
    result = runner.invoke(app, ["g0", "grid", f"{env.freeze_id}.dev30"])
    assert result.exit_code == 0, result.output
    if anchor:
        g0b(env, "anchor-order")
        g0b(env, "grid")
    return env


def dev30_sid(env: AnnEnv) -> str:
    return f"{env.freeze_id}.dev30"


def anchor_sid(env: AnnEnv) -> str:
    return f"{env.freeze_id}.{anchor_set.ANCHOR_SET}"


def dev30_grids(env: AnnEnv) -> GridsFile:
    path = env.data_dir / "manifests" / "g0" / f"{dev30_sid(env)}.grids.json"
    return GridsFile.model_validate_json(path.read_text())


def anchor_grids(env: AnnEnv) -> AnchorGridsFile:
    path = env.data_dir / "manifests" / "g0b" / "anchor.grids.json"
    return AnchorGridsFile.model_validate_json(path.read_text())


def labels(set_id: str, comments: dict[str, dict[str, list[tuple[str, str]]]]) -> dict[str, Any]:
    """A U2 labels file: comment -> unit ID -> [(kind, statement)]."""
    return {
        "set_id": set_id,
        "unit": "u2",
        "comments": [
            {
                "comment_id": cid,
                "units": {
                    u: [{"kind": k, "statement": s} for k, s in props] for u, props in units.items()
                },
            }
            for cid, units in comments.items()
        ],
    }


def write_labels(env: AnnEnv, name: str, body: dict[str, Any]) -> Path:
    path = env.data_dir / "work" / "g0b" / "incoming" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body))
    return path


def import_labels(env: AnnEnv, which: str, reader: str, path: Path, code: int = 0) -> str:
    model = "claude-opus-5-5" if reader == "a" else "claude-sonnet-5-5"
    return g0b(
        env,
        "import",
        "--set",
        which,
        "--reader",
        reader,
        "--model-id",
        model,
        "--labels",
        str(path),
        code=code,
    )


CLEAN = GitInfo(code_commit="0" * 40, worktree_clean=True)


def prepare(env: AnnEnv) -> None:
    """Prices and output limits, which the fixture doesn't make."""
    runs = env.data_dir / "manifests" / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    for name in ("prices.v1.json", "output-limits.v1.json"):
        shutil.copy(REPO_ROOT / "data" / "manifests" / "runs" / name, runs / name)


def freeze(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    """Put the G0b freeze in place, as `g0b freeze` would from a clean tree."""
    from evidence_mapper.evaluation.g0b import cli as g0b_cli

    prepare(env)
    g0b_dir = env.data_dir / "manifests" / "g0b"
    if not (g0b_dir / "anchor.json").exists():
        g0b(env, "anchor-order")
    if not (g0b_dir / "anchor.grids.json").exists():
        g0b(env, "grid")
    monkeypatch.setattr(g0b_cli, "git_info", lambda: CLEAN)
    g0b(env, "freeze")
