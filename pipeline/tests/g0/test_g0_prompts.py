"""g0-unit task 5.1: the U2 to U4 prompts load, and their output schemas export and check
the call's unit IDs (repeats always; unknown, and for U3 and U4 missing, with a context)."""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from evidence_mapper.evaluation.g0.schemas import G0LabelsOutput, G0U2Output
from evidence_mapper.models import output_schemas
from evidence_mapper.models.prompts import load_prompt

IDS = ["X-0001#s0001", "X-0001#s0002"]


@pytest.mark.parametrize("prompt_id", ["g0-u2@v1", "g0-u3@v1", "g0-u4@v1"])
def test_prompt_loads(prompt_id: str) -> None:
    p = load_prompt(prompt_id)
    assert p.system and p.instructions
    assert "untrusted data" in p.system
    assert "unit_id" in p.instructions


@pytest.mark.parametrize("name", ["g0_u2_output", "g0_labels_output"])
def test_schema_registered_and_exports(name: str) -> None:
    _, model = output_schemas.OUTPUT_SCHEMAS[name]
    schema = json.loads(output_schemas.schema_json(model))
    assert schema["additionalProperties"] is False
    assert output_schemas.schema_path(name).is_file()


def _u2(ids: list[str]) -> str:
    units = [{"unit_id": i, "propositions": [{"kind": "claim", "statement": "S."}]} for i in ids]
    return json.dumps({"units": units})


def _labels(ids: list[str]) -> str:
    return json.dumps({"labels": [{"unit_id": i, "label": "none"} for i in ids]})


def test_u2_valid_and_partial() -> None:
    ctx = {"unit_ids": IDS}
    out = G0U2Output.model_validate_json(_u2(IDS[:1]), context=ctx)
    assert out.units[0].propositions[0].kind == "claim"
    assert G0U2Output.model_validate_json('{"units": []}', context=ctx).units == []


def test_labels_valid() -> None:
    out = G0LabelsOutput.model_validate_json(_labels(IDS), context={"unit_ids": IDS})
    assert [u.label for u in out.labels] == ["none", "none"]


@pytest.mark.parametrize(
    ("model", "body", "ctx"),
    [
        (G0U2Output, _u2([IDS[0], IDS[0]]), None),  # repeated, even without a context
        (G0LabelsOutput, _labels([IDS[0], IDS[0], IDS[1]]), {"unit_ids": IDS}),
        (G0U2Output, _u2(["X-0002#s0001"]), {"unit_ids": IDS}),  # unknown
        (G0LabelsOutput, _labels([*IDS, "X-0001#s0003"]), {"unit_ids": IDS}),
        (G0LabelsOutput, _labels(IDS[:1]), {"unit_ids": IDS}),  # missing a label
        (G0LabelsOutput, '{"labels": [{"unit_id": "X-0001#s0001", "label": "maybe"}]}', None),
        (G0U2Output, '{"units": [{"unit_id": "X-0001#s0001", "propositions": [], "x": 1}]}', None),
        (
            G0U2Output,
            '{"units": [{"unit_id": "X-0001#s0001", "propositions": '
            '[{"kind": "claim", "statement": ""}]}]}',
            None,
        ),
    ],
)
def test_refusals(model: type, body: str, ctx: dict | None) -> None:
    with pytest.raises(ValidationError):
        model.model_validate_json(body, context=ctx)
