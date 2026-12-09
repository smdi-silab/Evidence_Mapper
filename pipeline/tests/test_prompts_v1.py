"""T16: the v1 prompts (spec 007 FR-8, FR-9, FR-11, R2) and the item views they describe."""

from __future__ import annotations

import difflib

import pytest

from evidence_mapper.annotate.models import Kind
from evidence_mapper.canonicalization.schemas import EquivalenceJudgment, WholeListGroups
from evidence_mapper.classification.schemas import PairLabelOutput
from evidence_mapper.extraction.schemas import E1Output
from evidence_mapper.models.items import FieldValue, StatementItem, render_item
from evidence_mapper.models.prompts import load_prompt

SCHEMAS = {
    "e1@v1": E1Output,
    "w@v1": WholeListGroups,
    "q@v1": EquivalenceJudgment,
    "p1@v1": PairLabelOutput,
    "p2@v1": PairLabelOutput,
}


@pytest.mark.parametrize("prompt_id", sorted(SCHEMAS))
def test_v1_prompt_loads_and_names_its_output_keys(prompt_id: str) -> None:
    prompt = load_prompt(prompt_id)
    assert prompt.system and prompt.instructions
    assert "untrusted" in prompt.system
    output = prompt.instructions.split("## Output", 1)[1]
    for key in SCHEMAS[prompt_id].model_fields:
        assert f'"{key}"' in output, f"{prompt_id} output section doesn't name {key}"


def test_p2_is_p1_plus_the_scope_block_only() -> None:
    p1 = load_prompt("p1@v1")
    p2 = load_prompt("p2@v1")
    assert p1.system == p2.system
    a, b = p1.instructions.splitlines(), p2.instructions.splitlines()
    ops = difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes()
    assert all(tag in ("equal", "insert") for tag, *_ in ops)
    added = "\n".join(line for tag, _, _, j1, j2 in ops if tag == "insert" for line in b[j1:j2])
    assert "`scope:`" in added and "## Using the scope fields" in added


def _item(kind: Kind) -> StatementItem:
    return StatementItem(
        item_id="i01",
        kind=kind,
        quotes=["first\nquote", "second quote"],
        statement="EPA should [not] finalize the rule.",
        scope={"geography": FieldValue(value="Zone 4", status="explicit")},
        rec={"action": FieldValue(value="finalize", status="inferred")},
    )


def test_views_show_only_what_each_prompt_may_see() -> None:
    rec = _item(Kind.recommendation)
    p1 = render_item(rec, "p1")
    assert p1 == "kind: recommendation\nquote: first quote\nquote: second quote"
    p2 = render_item(rec, "p2")
    assert p2.startswith(p1) and "  geography: explicit: Zone 4" in p2
    assert "statement:" not in p2 and "action:" not in p2
    q = render_item(rec, "q")
    assert "statement: EPA should [not] finalize the rule." in q
    assert "action: inferred: finalize" in q and "target: unknown" in q
    assert render_item(rec, "w") == q
    assert "action:" not in render_item(_item(Kind.claim), "q")


def test_render_is_deterministic() -> None:
    item = _item(Kind.claim)
    assert render_item(item, "q") == render_item(item, "q")
