"""Spec 009 T7: blind judgment tasks, import, review and adopt (FR-11, AC-11; ADR 0027)."""

import json
from pathlib import Path

import pytest

from evidence_mapper.evaluation import judgments as jm

ALLOWED_TASK_KEYS = {"task_id", "kind", "first", "second"}
ALLOWED_SIDE_KEYS = {"passage", "statement"}


def _setup(data_dir: Path) -> None:
    tasks = [
        jm.Task(
            task_id="j-00000001", kind="attribution", first=jm.Side(passage="p", statement="s")
        ),
        jm.Task(
            task_id="j-00000002",
            kind="semantic",
            first=jm.Side(passage="p1", statement="s1"),
            second=jm.Side(passage="p2", statement="s2"),
        ),
    ]
    keymap = {
        "j-00000001": jm.KeyEntry(kind="attribution", prediction="occ_a"),
        "j-00000002": jm.KeyEntry(kind="semantic", prediction="occ_b", gold="g", gold_first=True),
    }
    wd = jm.work_dir(data_dir)
    rec = jm.Record(
        run="C",
        seed=1,
        semantic_tasks=1,
        attribution_tasks=1,
        fuzzy_predictions=0,
        rejected_quotes=0,
        tasks_sha256=jm._write(wd / "tasks.json", [t.model_dump(mode="json") for t in tasks]),
        keymap_sha256=jm._write(
            wd / "keymap.json", {k: v.model_dump(mode="json") for k, v in keymap.items()}
        ),
        instructions_sha256="x",
    )
    jm.save_record(data_dir, rec)


def test_ac11_tasks_hold_no_source_fields(tmp_path: Path) -> None:
    """AC-11: a task holds only an opaque ID, its kind, passages and statements."""
    assert set(jm.Task.model_fields) == ALLOWED_TASK_KEYS
    assert set(jm.Side.model_fields) == ALLOWED_SIDE_KEYS
    _setup(tmp_path)
    for t in json.loads((jm.work_dir(tmp_path) / "tasks.json").read_text()):
        assert set(t) <= ALLOWED_TASK_KEYS
        assert t["task_id"].startswith("j-") and len(t["task_id"]) == 10
        for side in (t["first"], t["second"]):
            assert side is None or set(side) == ALLOWED_SIDE_KEYS


def _judgments(tmp_path: Path, rows: list[dict]) -> Path:  # type: ignore[type-arg]
    p = tmp_path / "agent.json"
    p.write_text(json.dumps(rows))
    return p


def test_import_refuses_missing_unknown_repeated(tmp_path: Path) -> None:
    _setup(tmp_path)
    one = {"task_id": "j-00000001", "verdict": "yes"}
    for rows, msg in [
        ([one], "missing"),
        (
            [one, {"task_id": "j-00000002", "verdict": "no"}, {"task_id": "j-x", "verdict": "no"}],
            "unknown",
        ),
        ([one, one, {"task_id": "j-00000002", "verdict": "no"}], "repeated"),
        ([one, {"task_id": "j-00000002", "verdict": "maybe"}], "not a valid"),
    ]:
        with pytest.raises(jm.JudgeError, match=msg):
            jm.import_judgments(tmp_path, _judgments(tmp_path, rows))
    assert not (jm.work_dir(tmp_path) / "judgments.json").exists()


def test_adopt_refuses_unreviewed_no_then_applies_review(tmp_path: Path) -> None:
    _setup(tmp_path)
    rows = [
        {"task_id": "j-00000001", "verdict": "no", "note": "adds a claim"},
        {"task_id": "j-00000002", "verdict": "yes"},
    ]
    jm.import_judgments(tmp_path, _judgments(tmp_path, rows))
    with pytest.raises(jm.JudgeError, match="Unreviewed: j-00000001"):
        jm.adopt(tmp_path)
    page, hashes = jm.render_page(tmp_path, "t", "n")
    assert list(hashes) == ["j-00000001"]  # only the "no" is shown
    jm.record_answer(tmp_path, hashes, {"id": "j-00000001", "answer": "disagree"})
    rec = jm.adopt(tmp_path)
    assert rec.review == {"agree": 0, "disagree": 1, "not_sure": 0}
    ref, keymap, _ = jm.load_reference(tmp_path)
    assert ref["j-00000001"].verdict == "yes" and ref["j-00000001"].reviewed
    assert ref["j-00000002"].verdict == "yes" and not ref["j-00000002"].reviewed
