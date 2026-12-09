"""C's deterministic scope check on pair labels (spec 007 FR-11; plan 007 "C classification
downgrade"; fixed in advance, not tuned).

A predicted conflict (`DIRECT_CONFLICT` or `PARTIAL_OR_QUALIFIED_CONFLICT`) where any scope
field other than modality is explicit on both sides with different normalized values
(`models.items.explicit_differences`) becomes `INDETERMINATE` with reason `ambiguous_scope`.
Free-text scopes can't be checked for overlap deterministically, so the check abstains rather
than calling the pair compatible (the lead chose `INDETERMINATE`, 2026-12-08). Subtype and
dimension are dropped with the conflict label. Every other label passes unchanged.

Applies to C only; B's labels are P2's as given.
"""

from __future__ import annotations

from collections.abc import Mapping

from evidence_mapper.annotate.models import (
    CONFLICT_LABELS,
    IndeterminateReason,
    PairLabel,
    ScopeField,
)
from evidence_mapper.classification.schemas import PairLabelOutput
from evidence_mapper.models.items import SCOPE_FIELDS, FieldValue, explicit_differences

SCOPE_CHECK_VERSION = "v1"
CHECKED_FIELDS: tuple[str, ...] = tuple(f for f in SCOPE_FIELDS if f != ScopeField.modality.value)


def check(
    label: PairLabelOutput,
    a: Mapping[str, FieldValue],
    b: Mapping[str, FieldValue],
) -> tuple[PairLabelOutput, list[str]]:
    """The label after the check, and the fields that caused a downgrade (empty: unchanged)."""
    if label.label not in CONFLICT_LABELS:
        return label, []
    fields = explicit_differences(dict(a), dict(b), CHECKED_FIELDS)
    if not fields:
        return label, []
    return (
        PairLabelOutput(
            label=PairLabel.INDETERMINATE,
            indeterminate_reason=IndeterminateReason.ambiguous_scope,
        ),
        fields,
    )
