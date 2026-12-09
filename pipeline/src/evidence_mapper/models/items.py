"""How a statement is shown to W, Q, P1 and P2 (spec 007 FR-9, FR-11; SP-02).

A **statement item** is one occurrence, or one equivalence group of occurrences (its members'
quotes). Its text comes from comment text, annotations or E1 output, so it is untrusted and
goes only inside a `<comment_data>` block (`models.client`). This module renders the block
body; the prompts under `pipeline/prompts/{w,q,p1,p2}/` describe exactly this format.

What each prompt sees (plan 007 R2; design §5.1):

| View | Quotes | Statement | Scope fields | Action, target, actor |
|------|--------|-----------|--------------|-----------------------|
| `w`, `q` | yes | yes | yes | yes (recommendations) |
| `p1` | yes | no | no | no |
| `p2` | yes | no | yes | no |

W and Q see the same thing, so the MP-05 comparison (design §5.2 item 3) compares only the
method. P2 is P1 plus the scope fields, so the scope ablation (§5.2 item 1) compares like
with like. A group's scope is its first member's (members of a gold group share scope by
rubric §3.1 rule 4).

Rendering is deterministic: the same item gives the same bytes (TX-06).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from evidence_mapper.annotate.models import Kind, ScopeField

View = Literal["w", "q", "p1", "p2"]
VIEWS: dict[View, tuple[bool, bool, bool]] = {
    # view: (statement, scope, recommendation structure)
    "w": (True, True, True),
    "q": (True, True, True),
    "p1": (False, False, False),
    "p2": (False, True, False),
}
SCOPE_ORDER = tuple(ScopeField)
REC_ORDER = ("action", "target", "actor")


class FieldValue(BaseModel):
    model_config = ConfigDict(frozen=True)

    value: str | None = None
    status: Literal["explicit", "inferred", "unknown"] = "unknown"


class StatementItem(BaseModel):
    """What W, Q, P1 and P2 may see of one statement. `quotes` holds one quote per member
    (one for an occurrence)."""

    model_config = ConfigDict(frozen=True)

    item_id: str
    kind: Kind
    quotes: list[str] = Field(min_length=1)
    statement: str
    scope: dict[str, FieldValue] = {}
    rec: dict[str, FieldValue] = {}


def _one_line(text: str) -> str:
    """Frozen text has no line breaks (normalization v1); annotation text might. Keep each
    field on one line so the block's layout can't be forged by its content."""
    return " ".join(text.split())


def _field(value: FieldValue | None) -> str:
    if value is None or value.status == "unknown" or not value.value:
        return "unknown"
    return f"{value.status}: {_one_line(value.value)}"


def render_item(item: StatementItem, view: View) -> str:
    """The body of one item's data block, for one prompt's view."""
    statement, scope, rec = VIEWS[view]
    lines = [f"kind: {item.kind.value}"]
    lines += [f"quote: {_one_line(q)}" for q in item.quotes]
    if statement:
        lines.append(f"statement: {_one_line(item.statement)}")
    if scope:
        lines.append("scope:")
        lines += [f"  {f.value}: {_field(item.scope.get(f.value))}" for f in SCOPE_ORDER]
    if rec and item.kind == Kind.recommendation:
        lines += [f"{name}: {_field(item.rec.get(name))}" for name in REC_ORDER]
    return "\n".join(lines)


# Scope comparison (plan 007 "C canonicalization" scope veto; "C classification downgrade")

_EDGE_PUNCT = " \t.,;:!?\"'()[]{}“”‘’"


def normalize_value(value: str) -> str:
    """How two explicit scope values are compared: case-folded, whitespace collapsed, and
    punctuation trimmed from both ends. Nothing else (no synonyms, no units): free-text scopes
    can't be compared for meaning deterministically."""
    return " ".join(value.casefold().split()).strip(_EDGE_PUNCT)


def explicit_differences(
    a: dict[str, FieldValue], b: dict[str, FieldValue], fields: tuple[str, ...]
) -> list[str]:
    """The fields, in `fields` order, that are explicit on both sides with different
    normalized values."""
    out = []
    for name in fields:
        fa, fb = a.get(name), b.get(name)
        if (
            fa is not None
            and fb is not None
            and fa.status == "explicit"
            and fb.status == "explicit"
            and fa.value
            and fb.value
            and normalize_value(fa.value) != normalize_value(fb.value)
        ):
            out.append(name)
    return out


SCOPE_FIELDS: tuple[str, ...] = tuple(f.value for f in SCOPE_ORDER)
