"""Spec 007 T4: the dev-only guard (FR-3, AC-1; AM-06)."""

import json

import pytest
from fake_annotation import AnnEnv
from pydantic import BaseModel
from typer.testing import CliRunner

from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.cli import app
from evidence_mapper.models.client import DataBlock, ModelClient, ModelRequest
from evidence_mapper.models.fake import FakeAdapter
from evidence_mapper.runs.guard import GuardRefusal, check_dev_only
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import splits_dir

runner = CliRunner()


class Ok(BaseModel):
    ok: bool


def _index(env: AnnEnv) -> SplitIndex:
    return SplitIndex.load(split_path(splits_dir(env.data_dir), env.split_id))


def _make_set(env: AnnEnv, name: str, *ids: str) -> None:
    result = runner.invoke(
        app,
        ["annotate", "tasks", env.split_id, *ids, "--set", name, "--issues", str(env.issues_path)],
    )
    assert result.exit_code == 0, result.output


def _guarded_run(env: AnnEnv, adapter: FakeAdapter, **kwargs: list[str]) -> None:
    """What every model command does: the guard first, then calls."""
    selection = check_dev_only(env.data_dir, _index(env), env.freeze_id, **kwargs)
    client = ModelClient(adapter)
    for cid in selection.comment_ids:
        request = ModelRequest(
            model_id="fake",
            prompt_id="guard@v1",
            system_prompt="s",
            instructions="i",
            data_blocks=[DataBlock(block_id=cid, text="t")],
            max_output_tokens=10,
        )
        client.call(request, Ok)


def test_dev_comments_are_called(ann_env: AnnEnv) -> None:
    adapter = FakeAdapter(lambda request, turns: '{"ok": true}')
    _guarded_run(ann_env, adapter, comment_ids=[ann_env.main, ann_env.rep])
    assert adapter.call_count == 2


def test_dev_set_and_ids_resolve_in_stable_order(ann_env: AnnEnv) -> None:
    _make_set(ann_env, "devset", ann_env.main, ann_env.rep)
    sel = check_dev_only(
        ann_env.data_dir,
        _index(ann_env),
        ann_env.freeze_id,
        set_names=["devset"],
        comment_ids=[ann_env.long, ann_env.main],
    )
    assert sel.comment_ids == (ann_env.main, ann_env.rep, ann_env.long)
    assert sel.set_ids == (f"{ann_env.freeze_id}.devset",)


def test_ac1_holdout_comment_refused_no_call(ann_env: AnnEnv) -> None:
    adapter = FakeAdapter(lambda request, turns: '{"ok": true}')
    with pytest.raises(GuardRefusal) as info:
        _guarded_run(ann_env, adapter, comment_ids=[ann_env.main, ann_env.holdout])
    assert ann_env.holdout in str(info.value)
    assert "holdout side" in str(info.value)
    assert adapter.call_count == 0


def test_ac1_set_with_holdout_refused(ann_env: AnnEnv) -> None:
    """A set whose manifest holds a holdout comment (edited by hand) is refused, naming it."""
    _make_set(ann_env, "devset", ann_env.main)
    sid = f"{ann_env.freeze_id}.devset"
    path = tasks_mod.manifest_path(ann_env.data_dir, sid)
    data = json.loads(path.read_text())
    extra = dict(data["tasks"][0], comment_id=ann_env.holdout)
    data["tasks"].append(extra)
    path.write_text(json.dumps(data))
    adapter = FakeAdapter(lambda request, turns: '{"ok": true}')
    with pytest.raises(GuardRefusal) as info:
        _guarded_run(ann_env, adapter, set_names=["devset"])
    assert ann_env.holdout in str(info.value)
    assert adapter.call_count == 0


def test_ac1_holdout_set_refused_by_name_without_opening_it(ann_env: AnnEnv) -> None:
    # No manifest exists for the holdout set: a refusal by name never tries to read one.
    with pytest.raises(GuardRefusal) as info:
        check_dev_only(ann_env.data_dir, _index(ann_env), ann_env.freeze_id, set_names=["holdout"])
    assert f"{ann_env.freeze_id}.holdout" in str(info.value)


@pytest.mark.parametrize("which", ["member", "unknown"])
def test_non_representative_and_unknown_comments_refused(ann_env: AnnEnv, which: str) -> None:
    cid = ann_env.member if which == "member" else "EPA-NOT-IN-SPLIT-0001"
    with pytest.raises(GuardRefusal) as info:
        check_dev_only(ann_env.data_dir, _index(ann_env), ann_env.freeze_id, comment_ids=[cid])
    assert cid in str(info.value)


def test_nothing_named_is_refused(ann_env: AnnEnv) -> None:
    with pytest.raises(GuardRefusal):
        check_dev_only(ann_env.data_dir, _index(ann_env), ann_env.freeze_id)


def test_set_from_another_split_refused(ann_env: AnnEnv) -> None:
    _make_set(ann_env, "devset", ann_env.main)
    path = tasks_mod.manifest_path(ann_env.data_dir, f"{ann_env.freeze_id}.devset")
    data = json.loads(path.read_text())
    data["split_id"] = "OTHER.split9"
    path.write_text(json.dumps(data))
    with pytest.raises(GuardRefusal) as info:
        check_dev_only(ann_env.data_dir, _index(ann_env), ann_env.freeze_id, set_names=["devset"])
    assert "OTHER.split9" in str(info.value)
