"""Pair label output schema for P1 and P2 (spec 007 FR-2, FR-11; ADR 0010; rubric v1.1 §4.2).

The six labels, subtype, conflict dimension and indeterminate reason, with the same rules as
`annotate.models.PairLabelRecord`. A label is a proposal, never a verified fact.
"""

from __future__ import annotations

from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator

from evidence_mapper.annotate.models import (
    CONFLICT_LABELS,
    Dimension,
    IndeterminateReason,
    PairLabel,
    Subtype,
)


class PairLabelOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    label: PairLabel
    subtype: Subtype | None = None
    dimension: Dimension | None = None
    indeterminate_reason: IndeterminateReason | None = None

    @model_validator(mode="after")
    def _label_fields(self) -> Self:
        if (self.label == PairLabel.INDETERMINATE) != (self.indeterminate_reason is not None):
            raise ValueError("INDETERMINATE needs a reason, and only INDETERMINATE has one")
        if self.dimension is not None and self.label not in CONFLICT_LABELS:
            raise ValueError("only conflicts have a dimension")
        return self
