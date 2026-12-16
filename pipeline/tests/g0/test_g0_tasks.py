"""g0-unit task 3.2: `g0 tasks` writes one task file per (unit, comment)."""

import re

import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from test_g0_grid_cli import _grids, _make_set, _pilots_present
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.evaluation.g0.tasks import Unit, tasks_dir

runner = CliRunner()
UNIT_ID = re.compile(r"^\[([^\]]+#[sp]\d{4})\] ", re.MULTILINE)


@pytest.fixture
def env(ann_env: AnnEnv) -> AnnEnv:
    _make_set(ann_env, "dev30", ann_env.main, ann_env.long)
    _make_set(ann_env, "task10", ann_env.rep)
    _pilots_present(ann_env)
    assert runner.invoke(app, ["g0", "grid", f"{ann_env.freeze_id}.dev30"]).exit_code == 0
    return ann_env


def _run(env: AnnEnv, unit: str) -> str:
    result = runner.invoke(app, ["g0", "tasks", f"{env.freeze_id}.dev30", "--unit", unit])
    assert result.exit_code == 0, result.output
    assert ANN_SENTINEL not in result.output
    return result.output


def test_every_unit_one_file_per_comment_with_the_grid_ids(env: AnnEnv) -> None:
    sid = f"{env.freeze_id}.dev30"
    grids = _grids(env)
    for unit in Unit:
        _run(env, unit.value)
        files = sorted(tasks_dir(env.data_dir, sid, unit).glob("*.md"))
        assert [f.stem for f in files] == sorted([env.main, env.long])
        for f in files:
            body = f.read_text()
            assert f"Instructions: `docs/g0/reader-{unit}.md`" in body
            assert f'<comment_data id="{f.stem}">' in body and body.rstrip().endswith(
                "</comment_data>"
            )
            g = grids.comment(f.stem)
            want = {
                Unit.u1: [],
                Unit.u2: [s.unit_id for s in g.sentences],
                Unit.u3: [s.unit_id for s in g.sentences],
                Unit.u4: [p.unit_id for p in g.passages],
            }[unit]
            assert UNIT_ID.findall(body) == want


def test_u1_holds_the_exact_task_text(env: AnnEnv) -> None:
    sid = f"{env.freeze_id}.dev30"
    _run(env, "u1")
    body = (tasks_dir(env.data_dir, sid, Unit.u1) / f"{env.main}.md").read_text()
    assert ANN_SENTINEL in body and "[Comment body]" in body


def test_rerun_is_left_alone_and_a_changed_file_is_refused(env: AnnEnv) -> None:
    sid = f"{env.freeze_id}.dev30"
    _run(env, "u2")
    _run(env, "u2")
    f = tasks_dir(env.data_dir, sid, Unit.u2) / f"{env.main}.md"
    f.write_text(f.read_text() + "x")
    result = runner.invoke(app, ["g0", "tasks", sid, "--unit", "u2"])
    assert result.exit_code == 1 and "different content" in result.output


def test_refuses_without_grids_and_with_a_stale_grid(env: AnnEnv) -> None:
    sid = f"{env.freeze_id}.dev30"
    path = env.data_dir / "manifests" / "g0" / f"{sid}.grids.json"
    body = path.read_text()
    path.write_text(
        re.sub(r'"end": (\d+)', lambda m: f'"end": {int(m.group(1)) - 1}', body, count=1)
    )
    stale = runner.invoke(app, ["g0", "tasks", sid, "--unit", "u3"])
    assert stale.exit_code == 1 and "rebuilt grid differs" in stale.output
    path.unlink()
    missing = runner.invoke(app, ["g0", "tasks", sid, "--unit", "u3"])
    assert missing.exit_code == 1 and "run `g0 grid" in missing.output


def test_refuses_the_holdout(env: AnnEnv) -> None:
    result = runner.invoke(app, ["g0", "tasks", f"{env.freeze_id}.holdout", "--unit", "u2"])
    assert result.exit_code == 2 and "holdout" in result.output
