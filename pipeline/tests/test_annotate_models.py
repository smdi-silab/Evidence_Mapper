"""Spec 006 T2: record models and inputs (issue list, rubric version)."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from evidence_mapper.annotate.inputs import AnnotateError, load_issue_list, rubric_info, set_id
from evidence_mapper.annotate.models import (
    UNMAPPED,
    Kind,
    Locator,
    Occurrence,
    PairLabel,
    PairLabelRecord,
    PairSource,
    RecValue,
    ScopeField,
    ScopeValue,
)


def _issues(tmp_path: Path, issues: list[dict[str, str]], version: str = "v0") -> Path:
    p = tmp_path / f"issues.{version}.json"
    p.write_text(json.dumps({"version": version, "source": "test", "issues": issues}))
    return p


def test_issue_list_adds_unmapped_last(tmp_path: Path) -> None:
    il = load_issue_list(_issues(tmp_path, [{"id": "ISS-01", "label": "Criteria"}]))
    assert il.choices() == ["ISS-01", UNMAPPED]
    assert len(il.sha256) == 64


@pytest.mark.parametrize(
    "issues",
    [
        [{"id": UNMAPPED, "label": "x"}],
        [{"id": "A", "label": "x"}, {"id": "A", "label": "y"}],
        [{"id": "has space", "label": "x"}],
    ],
)
def test_issue_list_refuses_bad_ids(tmp_path: Path, issues: list[dict[str, str]]) -> None:
    with pytest.raises(AnnotateError):
        load_issue_list(_issues(tmp_path, issues))


def test_issue_list_version_must_match_file_name(tmp_path: Path) -> None:
    p = _issues(tmp_path, [{"id": "A", "label": "x"}])
    wrong = p.rename(tmp_path / "issues.v1.json")
    with pytest.raises(AnnotateError, match="issues.v0.json"):
        load_issue_list(wrong)


def test_rubric_version_read_from_status_line() -> None:
    info = rubric_info()
    assert info.version == "v0.3"
    assert len(info.sha256) == 64


def test_set_id() -> None:
    assert set_id("F.v1", "task10") == "F.v1.task10"
    with pytest.raises(AnnotateError):
        set_id("F.v1", "Task 10")


def _occ(**kw: object) -> Occurrence:
    base: dict[str, object] = {
        "occurrence_id": "occ_1",
        "comment_id": "C",
        "annotator": "a",
        "kind": Kind.claim,
        "spans": [Locator(doc_id="C", page=1, start=0, end=4)],
        "normalized_statement": "S.",
        "scope": {f: ScopeValue() for f in ScopeField},
        "issue_primary": "ISS-01",
        "evidence_status": "NO_EVIDENCE_IDENTIFIED",
        "rubric_version": "v0.1",
    }
    base.update(kw)
    return Occurrence.model_validate(base)


def test_occurrence_rules() -> None:
    _occ()
    rec = RecValue()
    _occ(kind=Kind.recommendation, action=rec, target=rec, actor=rec)
    with pytest.raises(ValidationError):
        _occ(kind=Kind.recommendation)  # missing action, target, actor
    with pytest.raises(ValidationError):
        _occ(action=rec, target=rec, actor=rec)  # a claim with recommendation fields
    with pytest.raises(ValidationError):
        _occ(scope={ScopeField.population: ScopeValue()})
    with pytest.raises(ValidationError):
        _occ(scope={f: ScopeValue(value="x") for f in ScopeField})  # unknown with a value
    with pytest.raises(ValidationError):
        _occ(spans=[])
    with pytest.raises(ValidationError):
        _occ(issue_secondary="ISS-01")


def test_pair_label_rules() -> None:
    base = {
        "pair_id": "p",
        "a": "g1",
        "b": "g2",
        "kind": "claim",
        "annotator": "a",
        "pair_source": PairSource.within_issue,
        "rubric_version": "v0.1",
    }
    PairLabelRecord.model_validate(base | {"label": "DIRECT_CONFLICT", "dimension": "value"})
    PairLabelRecord.model_validate(
        base | {"label": PairLabel.INDETERMINATE, "indeterminate_reason": "ambiguous_term"}
    )
    for bad in (
        {"label": "INDETERMINATE"},
        {"label": "UNRELATED", "indeterminate_reason": "ambiguous_term"},
        {"label": "RELATED_COMPATIBLE", "dimension": "value"},
        {"label": "UNRELATED", "b": "g1"},
    ):
        with pytest.raises(ValidationError):
            PairLabelRecord.model_validate(base | bad)
