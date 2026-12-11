"""Spec 008 T10: the review of positive pass 3 labels and adoption (FR-7, FR-8, AC-8, AC-9)."""

from pathlib import Path

import pytest

from evidence_mapper.annotate import pass3_review as pr
from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.models import PairLabel, PairLabelRecord

SET = "x.holdout"
MEMBERS = {"ga": ["o1"], "gb": ["o2"], "gc": ["o3"], "gd": ["o4"]}


def _rec(pid: str, a: str, b: str, label: str, **kw: object) -> PairLabelRecord:
    return PairLabelRecord.model_validate(
        {
            "pair_id": pid,
            "a": a,
            "b": b,
            "kind": "claim",
            "label": label,
            "annotator": "claude-draft",
            "pair_source": "pooled",
            "rubric_version": "v1.1",
            **kw,
        }
    )


RECORDS = [
    _rec("p1", "ga", "gb", "DIRECT_CONFLICT", dimension="polarity"),
    _rec("p2", "ga", "gc", "EQUIVALENT"),
    _rec("p3", "gb", "gc", "PARTIAL_OR_QUALIFIED_CONFLICT", dimension="population"),
    _rec("p4", "gc", "gd", "RELATED_COMPATIBLE"),
    _rec("p5", "ga", "gd", "UNRELATED"),
    _rec("p6", "gb", "gd", "INDETERMINATE", indeterminate_reason="missing_context"),
]


def test_ac8_only_positives_are_reviewed() -> None:
    assert [r.pair_id for r in pr.positives(RECORDS)] == ["p1", "p2", "p3"]


def _answer(tmp: Path, pid: str, answer: str) -> None:
    hashes = {r.pair_id: pr.content_sha256(r, MEMBERS) for r in pr.positives(RECORDS)}
    pr.record_answer(tmp, SET, hashes, {"id": pid, "answer": answer, "note": "n"})


def test_ac9_adopt_refuses_unreviewed_positive(tmp_path: Path) -> None:
    _answer(tmp_path, "p1", "agree")
    _answer(tmp_path, "p2", "agree")
    with pytest.raises(AnnotateError, match="p3"):
        pr.apply_review(RECORDS, pr.load_review(tmp_path, SET), MEMBERS)


def test_ac9_adopt_refuses_changed_content(tmp_path: Path) -> None:
    for pid in ("p1", "p2", "p3"):
        _answer(tmp_path, pid, "agree")
    moved = {**MEMBERS, "gc": ["o3", "o9"]}  # a group changed after the review
    with pytest.raises(AnnotateError, match="p2"):
        pr.apply_review(RECORDS, pr.load_review(tmp_path, SET), moved)


def test_ac9_adopt_uses_lead_label_on_disagree(tmp_path: Path) -> None:
    _answer(tmp_path, "p1", "disagree:PARTIAL_OR_QUALIFIED_CONFLICT")
    _answer(tmp_path, "p2", "not_sure")
    _answer(tmp_path, "p3", "disagree:RELATED_COMPATIBLE")
    ref, counts = pr.apply_review(RECORDS, pr.load_review(tmp_path, SET), MEMBERS)
    by = {r.pair_id: r for r in ref}
    assert by["p1"].label == PairLabel.PARTIAL_OR_QUALIFIED_CONFLICT
    assert by["p1"].dimension is not None  # both conflicts: dimension kept
    assert by["p2"].label == PairLabel.EQUIVALENT and by["p2"].uncertain
    assert by["p3"].label == PairLabel.RELATED_COMPATIBLE and by["p3"].dimension is None
    assert by["p4"].label == PairLabel.RELATED_COMPATIBLE  # unreviewed negatives kept
    assert all(r.annotator == pr.REFERENCE for r in ref)
    assert counts == {"disagree": 2, "not_sure": 1}


@pytest.mark.parametrize("bad", ["maybe", "disagree:INDETERMINATE", "disagree:NOPE"])
def test_answer_refuses_bad_values(tmp_path: Path, bad: str) -> None:
    with pytest.raises(AnnotateError):
        _answer(tmp_path, "p1", bad)


def test_answer_refuses_unknown_pair(tmp_path: Path) -> None:
    with pytest.raises(AnnotateError, match="unknown pair"):
        _answer(tmp_path, "p4", "agree")
