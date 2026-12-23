"""g0b-acceptability tasks 2.2, 2.3 and 3.2 on the annotation fixture: `g0b anchor-order`,
`g0b grid` and `g0b tasks`.

dev30 is {main}, the pilot sets hold {rep}, so the pool is {long}.
"""

import json
import re

import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.evaluation.g0.grid import GridsFile
from evidence_mapper.evaluation.g0b import anchor_set
from evidence_mapper.evaluation.g0b.anchor_set import AnchorFile, AnchorGridsFile

runner = CliRunner()


def _make_set(env: AnnEnv, name: str, *ids: str) -> None:
    result = runner.invoke(
        app,
        ["annotate", "tasks", env.split_id, *ids, "--set", name, "--issues", str(env.issues_path)],
    )
    assert result.exit_code == 0, result.output


class SmallRule(anchor_set.AnchorRule):
    """The fixture's pool comment is short: take any comment with a sentence."""

    min_sentences: int = 1


@pytest.fixture
def env(ann_env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    monkeypatch.setattr(anchor_set, "AnchorRule", SmallRule)
    _make_set(ann_env, "dev30", ann_env.main)
    _make_set(ann_env, "task10", ann_env.rep)
    ann = ann_env.data_dir / "manifests" / "annotation"
    src = ann / f"{ann_env.freeze_id}.task10" / "tasks.json"
    for name in ("task10b", "task10c", "task10d"):
        d = ann / f"{ann_env.freeze_id}.{name}"
        d.mkdir(parents=True, exist_ok=True)
        m = json.loads(src.read_text())
        m["set_id"] = f"{ann_env.freeze_id}.{name}"
        (d / "tasks.json").write_text(json.dumps(m))
    result = runner.invoke(app, ["g0", "grid", f"{ann_env.freeze_id}.dev30"])
    assert result.exit_code == 0, result.output
    return ann_env


def _g0b(env: AnnEnv, *args: str) -> str:
    result = runner.invoke(app, ["g0b", *args, "--split", env.split_id])
    assert result.exit_code == 0, result.output
    assert ANN_SENTINEL not in result.output
    return result.output


def _ids_in(task_file: str) -> list[str]:
    return re.findall(r"^\[([^\]]+#s\d{4})\] ", task_file, flags=re.M)


def test_anchor_grid_and_tasks(env: AnnEnv) -> None:
    _g0b(env, "anchor-order")
    g0b = env.data_dir / "manifests" / "g0b"
    anchor = AnchorFile.model_validate_json((g0b / "anchor.json").read_text())
    assert [p.comment_id for p in anchor.pool] == [env.long]
    assert ANN_SENTINEL not in (g0b / "anchor.json").read_text()
    assert [a.comment_id for a in anchor.anchor] == [env.long]

    _g0b(env, "grid")
    body = (g0b / "anchor.grids.json").read_text()
    assert ANN_SENTINEL not in body
    grids = AnchorGridsFile.model_validate_json(body)
    GridsFile.model_validate_json(body)  # loads as G0's grids file too
    assert grids.counts.sentences == anchor.total

    _g0b(env, "tasks", "--set", "anchor")
    out = env.data_dir / "work" / "g0b" / "anchor" / "tasks"
    files = sorted(out.glob("*.md"))
    assert [f.stem for f in files] == [env.long]
    text = files[0].read_text()
    assert "docs/g0b/reader-u2m.md" in text
    assert _ids_in(text) == [s.unit_id for s in grids.comment(env.long).sentences]
    # Rerun: identical files are left alone.
    _g0b(env, "tasks", "--set", "anchor")


def test_dev30_tasks_use_g0_grids(env: AnnEnv) -> None:
    _g0b(env, "tasks", "--set", "dev30")
    grids = GridsFile.model_validate_json(
        (env.data_dir / "manifests" / "g0" / f"{env.freeze_id}.dev30.grids.json").read_text()
    )
    out = env.data_dir / "work" / "g0b" / "dev30" / "tasks"
    files = sorted(out.glob("*.md"))
    assert [f.stem for f in files] == [env.main]
    assert _ids_in(files[0].read_text()) == [s.unit_id for s in grids.comment(env.main).sentences]


def test_cut_comment_task_shows_only_its_sentences(env: AnnEnv) -> None:
    """Force a cut by rewriting the committed anchor with a smaller cut (fixture only)."""
    _g0b(env, "anchor-order")
    g0b = env.data_dir / "manifests" / "g0b"
    anchor = AnchorFile.model_validate_json((g0b / "anchor.json").read_text())
    a = anchor.anchor[0]
    assert a.sentences >= 2
    a.kept, a.cut = 1, True
    (g0b / "anchor.json").write_text(anchor.model_dump_json(indent=2) + "\n")
    _g0b(env, "grid")
    grids = AnchorGridsFile.model_validate_json((g0b / "anchor.grids.json").read_text())
    assert grids.cuts == {a.comment_id: a.sentences}
    ids = [s.unit_id for s in grids.comment(a.comment_id).sentences]
    assert ids == [f"{a.comment_id}#s0001"]
    _g0b(env, "tasks", "--set", "anchor")
    text = (env.data_dir / "work" / "g0b" / "anchor" / "tasks" / f"{a.comment_id}.md").read_text()
    assert _ids_in(text) == ids
    assert "cut to its first 1 sentences" in text


def test_holdout_split_comment_never_reaches_tasks(env: AnnEnv) -> None:
    _g0b(env, "anchor-order")
    g0b = env.data_dir / "manifests" / "g0b"
    anchor = json.loads((g0b / "anchor.json").read_text())
    anchor["anchor"][0]["comment_id"] = env.holdout
    (g0b / "anchor.json").write_text(json.dumps(anchor))
    result = runner.invoke(app, ["g0b", "grid", "--split", env.split_id])
    assert result.exit_code == 2
    assert "holdout" in result.output
    assert not (g0b / "anchor.grids.json").exists()
