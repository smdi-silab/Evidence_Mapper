"""g0-unit tasks 2.3 and 2.4: `g0 grid` and `g0 anchor-order` on the annotation fixture."""

import json

import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.evaluation.g0.grid import GridsFile

runner = CliRunner()


def _make_set(env: AnnEnv, name: str, *ids: str) -> None:
    result = runner.invoke(
        app,
        ["annotate", "tasks", env.split_id, *ids, "--set", name, "--issues", str(env.issues_path)],
    )
    assert result.exit_code == 0, result.output


@pytest.fixture
def env(ann_env: AnnEnv) -> AnnEnv:
    _make_set(ann_env, "dev30", ann_env.main, ann_env.long)
    _make_set(ann_env, "task10", ann_env.rep)
    _pilots_present(ann_env)
    return ann_env


def _pilots_present(env: AnnEnv) -> None:
    """The guard reads all four pilot sets; the fixture has one pilot comment."""
    for name in ("task10b", "task10c", "task10d"):
        d = env.data_dir / "manifests" / "annotation" / f"{env.freeze_id}.{name}"
        src = env.data_dir / "manifests" / "annotation" / f"{env.freeze_id}.task10" / "tasks.json"
        d.mkdir(parents=True, exist_ok=True)
        m = json.loads(src.read_text())
        m["set_id"] = f"{env.freeze_id}.{name}"
        (d / "tasks.json").write_text(json.dumps(m))


def _grids(env: AnnEnv) -> GridsFile:
    path = env.data_dir / "manifests" / "g0" / f"{env.freeze_id}.dev30.grids.json"
    return GridsFile.model_validate_json(path.read_text())


def test_grid_writes_offsets_and_no_text(env: AnnEnv) -> None:
    result = runner.invoke(app, ["g0", "grid", f"{env.freeze_id}.dev30"])
    assert result.exit_code == 0, result.output
    path = env.data_dir / "manifests" / "g0" / f"{env.freeze_id}.dev30.grids.json"
    body = path.read_text()
    assert ANN_SENTINEL not in body and "oxygen" not in body
    assert ANN_SENTINEL not in result.output
    grids = _grids(env)
    assert [c.comment_id for c in grids.comments] == [env.main, env.long]
    assert grids.counts.sentences == sum(len(c.sentences) for c in grids.comments) > 0
    # Rerun: identical, left alone.
    again = runner.invoke(app, ["g0", "grid", f"{env.freeze_id}.dev30"])
    assert again.exit_code == 0 and "Unchanged" in again.output


def test_grid_refuses_a_changed_existing_file(env: AnnEnv) -> None:
    assert runner.invoke(app, ["g0", "grid", f"{env.freeze_id}.dev30"]).exit_code == 0
    path = env.data_dir / "manifests" / "g0" / f"{env.freeze_id}.dev30.grids.json"
    path.write_text(path.read_text().replace('"v1"', '"v0"', 1))
    result = runner.invoke(app, ["g0", "grid", f"{env.freeze_id}.dev30"])
    assert result.exit_code == 1 and "never overwritten" in result.output


def test_grid_refuses_the_holdout_set_and_pilot_sets(env: AnnEnv) -> None:
    held = runner.invoke(app, ["g0", "grid", f"{env.freeze_id}.holdout"])
    assert held.exit_code == 2 and "holdout" in held.output
    pilot = runner.invoke(app, ["g0", "grid", f"{env.freeze_id}.task10"])
    assert pilot.exit_code == 2 and "smoke runs only" in pilot.output


def test_anchor_order_needs_grids_and_is_written_once(env: AnnEnv) -> None:
    sid = f"{env.freeze_id}.dev30"
    first = runner.invoke(app, ["g0", "anchor-order", sid])
    assert first.exit_code == 1 and "run `g0 grid" in first.output
    assert runner.invoke(app, ["g0", "grid", sid]).exit_code == 0
    ok = runner.invoke(app, ["g0", "anchor-order", sid])
    assert ok.exit_code == 0, ok.output
    anchor = json.loads((env.data_dir / "manifests" / "g0" / "anchor.json").read_text())
    counts = {c.comment_id: len(c.sentences) for c in _grids(env).comments}
    assert sorted(anchor["skipped"] + [r["comment_id"] for r in anchor["order"]]) == sorted(counts)
    assert all(counts[c] >= 5 for c in anchor["anchor"])
    again = runner.invoke(app, ["g0", "anchor-order", sid])
    assert again.exit_code == 1 and "never changed" in again.output
