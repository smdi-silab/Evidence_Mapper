"""G0 model output schemas for Qwen3 32B's validity runs, U2 to U4 (g0-unit design Decisions 3
and 5; task 5.1).

One call covers the grid units of one comment packed into at most 6,000 characters inside one
segment. The model answers for exactly those units:

- **U2** (`G0U2Output`): `{"units": [{"unit_id", "propositions": [{"kind", "statement"}]}]}`.
  A sentence with no propositions may be left out, or given an empty list.
- **U3 and U4** (`G0LabelsOutput`): `{"labels": [{"unit_id", "label"}]}`, with exactly one
  label for every unit in the call.

**Why lists, not the readers' `{unit_id: ...}` objects** (lead, 2026-12-17, task 5.1): a JSON
parser keeps only the last of two repeated keys, so a dict shape can't show that the model
gave a unit twice, and `gate.md` counts a repeated unit ID as invalid. In a list every entry
is kept, and the check below sees the repeat.

The unit IDs in the call come from a validation context `{"unit_ids": [...]}` (see
`ModelClient.call`). With it, an unknown ID (including another call's) is invalid, and for
U3 and U4 so is a missing one. Without it, only repeats are checked. A failure here is
schema-invalid, so the client's existing retry policy handles it, as for W's item IDs.
Truncation is the client's `truncated` error.

Messages name no unit ID or value: a retry message goes back to the model, and records keep
only field paths and error types (SP-01).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator

from evidence_mapper.annotate.models import Kind


class Label(StrEnum):
    """A U3 or U4 unit's label (`gate.md` Definitions)."""

    none = "none"
    claim = "claim"
    recommendation = "recommendation"
    both = "both"

    def kinds(self) -> set[Kind]:
        return {
            Label.none: set(),
            Label.claim: {Kind.claim},
            Label.recommendation: {Kind.recommendation},
            Label.both: {Kind.claim, Kind.recommendation},
        }[self]


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class G0Proposition(_Out):
    kind: Kind
    statement: str = Field(min_length=1, description="One standalone normalized sentence")


class G0U2Unit(_Out):
    unit_id: str = Field(description="A sentence ID exactly as given, without the brackets")
    propositions: list[G0Proposition]


class G0UnitLabel(_Out):
    unit_id: str = Field(description="A unit ID exactly as given, without the brackets")
    label: Label


def _check_ids(given: list[str], info: ValidationInfo, complete: bool) -> None:
    if len(given) != len(set(given)):
        raise ValueError("a unit ID appears more than once")
    unit_ids = (info.context or {}).get("unit_ids")
    if unit_ids is None:
        return
    expected = set(unit_ids)
    if set(given) - expected:
        raise ValueError("a unit ID is not one of the units in the data block")
    if complete and expected - set(given):
        raise ValueError("a unit in the data block has no label")


class G0U2Output(_Out):
    """U2: the propositions each sentence holds, in sentence order."""

    units: list[G0U2Unit]

    @model_validator(mode="after")
    def _grid(self, info: ValidationInfo) -> Self:
        _check_ids([u.unit_id for u in self.units], info, complete=False)
        return self


class G0LabelsOutput(_Out):
    """U3 and U4: one label for every unit, in unit order."""

    labels: list[G0UnitLabel]

    @model_validator(mode="after")
    def _grid(self, info: ValidationInfo) -> Self:
        _check_ids([u.unit_id for u in self.labels], info, complete=True)
        return self
