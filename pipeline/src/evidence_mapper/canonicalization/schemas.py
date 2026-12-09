"""Canonicalization output schemas (spec 007 FR-2, FR-9; ADR 0009).

- `EquivalenceJudgment`: C's pairwise-equivalence prompt (Q), one pair a call.
- `WholeListGroups`: B's whole-list prompt (W), one issue's occurrences a call. Every input
  item ID appears exactly once; the input IDs come from a validation context
  `{"item_ids": [...]}` (see `ModelClient.call`). Without one, only duplicates are checked.
"""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator

from evidence_mapper.annotate.models import ScopeField


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EquivalenceJudgment(_Out):
    judgment: Literal["equivalent", "not_equivalent"]
    differing_scope_field: ScopeField | None = Field(
        default=None, description="The scope field that differs, if that is why they differ"
    )

    @model_validator(mode="after")
    def _field_only_when_different(self) -> Self:
        if self.judgment == "equivalent" and self.differing_scope_field is not None:
            raise ValueError("an equivalent pair has no differing scope field")
        return self

    @property
    def equivalent(self) -> bool:
        return self.judgment == "equivalent"


class WholeListGroups(_Out):
    """Groups of input item IDs. A singleton is a group of one."""

    groups: list[list[str]] = Field(description="Each inner list is one group of item IDs")

    @model_validator(mode="after")
    def _partition(self, info: ValidationInfo) -> Self:
        seen: list[str] = [item for group in self.groups for item in group]
        if any(not group for group in self.groups):
            raise ValueError("a group is empty")
        if len(seen) != len(set(seen)):
            raise ValueError("an item ID appears in more than one place")
        item_ids = (info.context or {}).get("item_ids")
        if item_ids is not None:
            expected = set(item_ids)
            if set(seen) - expected:
                raise ValueError("an item ID is not one of the inputs")
            if expected - set(seen):
                raise ValueError("an input item ID is missing")
        return self
