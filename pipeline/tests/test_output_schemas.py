"""Spec 007 T3: model output schemas (FR-2; ADR 0009) and deterministic occurrence IDs."""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from evidence_mapper.annotate.models import EvidenceStatus, Kind, PairLabel, ScopeStatus
from evidence_mapper.canonicalization.schemas import EquivalenceJudgment, WholeListGroups
from evidence_mapper.classification.schemas import PairLabelOutput
from evidence_mapper.extraction.schemas import E1Occurrence, E1Output, occurrence_id
from evidence_mapper.models import output_schemas
from evidence_mapper.models.client import DataBlock, ModelClient, ModelRequest
from evidence_mapper.models.fake import FakeAdapter

ISSUES = {"issue_ids": ["ISS-COST", "ISS-EJ"]}


def claim(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "quote": "Sewer bills will double.",
        "kind": "claim",
        "normalized_statement": "Sewer bills will double.",
        "scope": {"timeframe": {"value": "by 2030", "status": "explicit"}},
        "issue_primary": "ISS-COST",
        "evidence_status": "NO_EVIDENCE_IDENTIFIED",
    }
    data.update(overrides)
    return data


def rec(**overrides: Any) -> dict[str, Any]:
    unknown = {"status": "unknown"}
    data = claim(
        quote="EPA should withdraw the rule.",
        kind="recommendation",
        action={"value": "withdraw", "status": "explicit"},
        target={"value": "the rule", "status": "explicit"},
        actor=unknown,
    )
    data.update(overrides)
    return data


def test_e1_claim_parses_and_missing_scope_fields_are_unknown() -> None:
    occ = E1Occurrence.model_validate(claim(), context=ISSUES)
    assert occ.kind == Kind.claim
    assert occ.scope.population.status == ScopeStatus.unknown
    assert occ.scope.timeframe.value == "by 2030"
    assert occ.evidence_status == EvidenceStatus.NO_EVIDENCE_IDENTIFIED


def test_e1_recommendation_needs_action_target_actor() -> None:
    E1Occurrence.model_validate(rec(), context=ISSUES)
    with pytest.raises(ValidationError):
        E1Occurrence.model_validate(rec(actor=None), context=ISSUES)
    with pytest.raises(ValidationError):
        E1Occurrence.model_validate(claim(action={"status": "unknown"}), context=ISSUES)


@pytest.mark.parametrize(
    "bad",
    [
        {"issue_primary": "ISS-NOPE"},
        {"issue_secondary": "ISS-COST"},  # repeats the primary
        {"scope": {"modality": {"value": "might", "status": "explicit"}}},
        {"scope": {"population": {"value": "kids", "status": "unknown"}}},
        {"scope": {"population": {"status": "explicit"}}},
        {"evidence": [{"source_type": "in_text_data", "included": True, "link_basis": "explicit"}]},
        {"extra_field": 1},
        {"kind": "opinion"},
    ],
)
def test_e1_rejects_bad_values(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        E1Occurrence.model_validate(claim(**bad), context=ISSUES)


def test_e1_unmapped_issue_is_allowed_and_no_context_skips_issue_check() -> None:
    E1Occurrence.model_validate(claim(issue_primary="UNMAPPED"), context=ISSUES)
    E1Occurrence.model_validate(claim(issue_primary="ISS-ANYTHING"))


def test_client_passes_context_to_validation() -> None:
    bad = json.dumps({"occurrences": [claim(issue_primary="ISS-NOPE")]})
    good = json.dumps({"occurrences": [claim()]})
    request = ModelRequest(
        model_id="m",
        prompt_id="e1@v1",
        system_prompt="s",
        instructions="i",
        data_blocks=[DataBlock(block_id="c", text="t")],
        max_output_tokens=100,
    )
    result = ModelClient(FakeAdapter([bad, good])).call(request, E1Output, context=ISSUES)
    assert result.record.retries == 1
    assert result.output is not None and len(result.output.occurrences) == 1


def test_equivalence_judgment() -> None:
    assert EquivalenceJudgment(judgment="equivalent").equivalent
    j = EquivalenceJudgment.model_validate(
        {"judgment": "not_equivalent", "differing_scope_field": "geography"}
    )
    assert not j.equivalent
    with pytest.raises(ValidationError):
        EquivalenceJudgment.model_validate(
            {"judgment": "equivalent", "differing_scope_field": "geography"}
        )


def test_whole_list_groups_partition_the_inputs() -> None:
    ctx = {"item_ids": ["a", "b", "c"]}
    WholeListGroups.model_validate({"groups": [["a", "c"], ["b"]]}, context=ctx)
    for groups in ([["a"], ["b"]], [["a", "b"], ["b", "c"]], [["a", "b", "c", "d"]], [[], ["a"]]):
        with pytest.raises(ValidationError):
            WholeListGroups.model_validate({"groups": groups}, context=ctx)


def test_pair_label_output_rules() -> None:
    PairLabelOutput(label=PairLabel.DIRECT_CONFLICT, dimension="polarity")
    PairLabelOutput.model_validate(
        {"label": "INDETERMINATE", "indeterminate_reason": "ambiguous_scope"}
    )
    for bad in (
        {"label": "INDETERMINATE"},
        {"label": "UNRELATED", "indeterminate_reason": "ambiguous_term"},
        {"label": "RELATED_COMPATIBLE", "dimension": "value"},
        {"label": "MAYBE"},
    ):
        with pytest.raises(ValidationError):
            PairLabelOutput.model_validate(bad)


def test_occurrence_id_is_deterministic_and_distinct() -> None:
    a = occurrence_id("EPA-X-0001", 10, 40, "v1")
    assert a == occurrence_id("EPA-X-0001", 10, 40, "v1")
    assert a.startswith("occ_") and len(a) == 20
    others = {
        occurrence_id("EPA-X-0002", 10, 40, "v1"),
        occurrence_id("EPA-X-0001", 11, 40, "v1"),
        occurrence_id("EPA-X-0001", 10, 41, "v1"),
        occurrence_id("EPA-X-0001", 10, 40, "v2"),
    }
    assert a not in others and len(others) == 4


def test_committed_json_schemas_are_current(tmp_path: Path) -> None:
    """The exports in pipeline/schemas/ match the Pydantic models. If this fails, run
    `evidence-mapper models schemas` (and bump the version if the schema changed)."""
    for path in output_schemas.export_schemas(tmp_path):
        committed = output_schemas.SCHEMAS_DIR / path.name
        assert committed.exists(), f"missing {committed.name}"
        assert committed.read_text(encoding="utf-8") == path.read_text(encoding="utf-8"), (
            f"{committed.name} is stale"
        )
