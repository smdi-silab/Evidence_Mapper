"""g0-unit task 4.2: U1 labels on a dev set become `Occurrence`s through the draft's quote
location; `annotate draft` keeps its holdout-only check."""

import json
from typing import Any

import pytest
from fake_annotation import AnnEnv
from test_g0_grid_cli import _make_set, _pilots_present
from typer.testing import CliRunner

from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.ls_import import ImportResult, issue_list_for
from evidence_mapper.annotate.models import Kind
from evidence_mapper.annotate.review import (
    LabelComment,
    LabelRegion,
    labels_comment_result,
    region_offsets,
)
from evidence_mapper.annotate.tasks import BuiltTask, load_task_manifest, page_texts
from evidence_mapper.cli import app
from evidence_mapper.evaluation.g0.cli import load_set, load_texts
from evidence_mapper.split.text import load_freeze

runner = CliRunner()


def test_region_offsets_exact_nth_and_missing() -> None:
    text = "a cat and a cat and a dog"
    assert region_offsets(LabelRegion(key="k", label="CLAIM", quote="dog"), text) == (22, 25)
    first = LabelRegion(key="k", label="CLAIM", quote="a cat", nth=0)
    second = LabelRegion(key="k", label="CLAIM", quote="a cat", nth=1)
    assert region_offsets(first, text) == (0, 5)
    assert region_offsets(second, text) == (10, 15)
    for r, why in [
        (LabelRegion(key="k", label="CLAIM", quote="a bird"), "not found"),
        (LabelRegion(key="k", label="CLAIM", quote="a cat"), "appears 2 times; give nth"),
        (LabelRegion(key="k", label="CLAIM", quote="a cat", nth=2), "nth 2"),
    ]:
        with pytest.raises(AnnotateError, match=why):
            region_offsets(r, text)


@pytest.fixture
def dev(ann_env: AnnEnv) -> tuple[AnnEnv, BuiltTask]:
    _make_set(ann_env, "dev30", ann_env.main, ann_env.long)
    _make_set(ann_env, "task10", ann_env.rep)
    _pilots_present(ann_env)
    s = load_set(ann_env.data_dir, f"{ann_env.freeze_id}.dev30")
    task = next(t for t in load_texts(ann_env.data_dir, s) if t.record.comment_id == ann_env.main)
    return ann_env, task


FIELDS = {
    "statement": "EPA should extend the compliance schedule by ten years.",
    "issue_primary": ["ISS-COST"],
    "evidence_status": ["NO_EVIDENCE_IDENTIFIED"],
}


def _convert(
    env: AnnEnv, task: BuiltTask, regions: list[dict[str, Any]], **kw: bool
) -> ImportResult:
    sid = f"{env.freeze_id}.dev30"
    lc = LabelComment.model_validate({"comment_id": env.main, "regions": regions})
    return labels_comment_result(
        lc,
        task.record,
        task.text,
        page_texts(load_freeze(env.data_dir, env.freeze_id), env.main),
        annotator="g0-u1-a",
        rubric_version="v1.1",
        issues=issue_list_for(env.data_dir, load_task_manifest(env.data_dir, sid)),
        **kw,
    )


def test_dev_labels_become_occurrences(dev: tuple[AnnEnv, BuiltTask]) -> None:
    env, task = dev
    rec = "EPA should extend the compliance schedule by ten years"
    assert task.text.count("costs") > 1  # body and an attachment page
    out = _convert(
        env,
        task,
        [
            {"key": "o1", "label": "RECOMMENDATION", "quote": rec, "fields": FIELDS},
            {
                "key": "o2",
                "label": "CLAIM",
                "quote": "costs",
                "nth": 1,
                "fields": FIELDS | {"statement": "Costs are high.", "issue_primary": ["ISS-COST"]},
            },
        ],
        quotes_only=True,
    )
    assert sorted(o.kind for o in out.occurrences) == [Kind.claim, Kind.recommendation]
    claim = next(o for o in out.occurrences if o.kind == Kind.claim)
    second = [i for i in range(len(task.text)) if task.text.startswith("costs", i)][1]
    seg = next(s for s in task.record.segments if s.task_start <= second < s.task_end)
    assert (claim.spans[0].doc_id, claim.spans[0].start) == (seg.doc_id, second - seg.task_start)
    assert {o.annotator for o in out.occurrences} == {"g0-u1-a"}
    assert {o.rubric_version for o in out.occurrences} == {"v1.1"}


def test_missing_quote_and_offsets_are_refused_by_key(dev: tuple[AnnEnv, BuiltTask]) -> None:
    env, task = dev
    with pytest.raises(AnnotateError, match="region o1: quote not found") as err:
        _convert(env, task, [{"key": "o1", "label": "CLAIM", "quote": "no such words"}])
    assert "no such words" not in str(err.value)
    with pytest.raises(AnnotateError, match="give a quote, not offsets"):
        _convert(
            env,
            task,
            [{"key": "o1", "label": "CLAIM", "start": 0, "end": 5, "fields": FIELDS}],
            quotes_only=True,
        )


def test_annotate_draft_still_refuses_a_dev_set(dev: tuple[AnnEnv, BuiltTask]) -> None:
    env, _ = dev
    sid = f"{env.freeze_id}.dev30"
    labels = env.data_dir / "work" / "annotation" / sid / "drafts" / "labels.json"
    labels.parent.mkdir(parents=True, exist_ok=True)
    labels.write_text(json.dumps({"set_id": sid, "comments": []}))
    result = runner.invoke(app, ["annotate", "draft", sid])
    assert result.exit_code != 0 and "holdout" in result.output.lower()
