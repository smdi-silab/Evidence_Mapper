"""E1 output schema (spec 007 FR-2, FR-8; ADR 0009; rubric v1.1 §2).

What the model returns for one chunk of one comment. It quotes spans as text, never offsets;
`extraction.spans` locates each quote in the frozen normalized text (AM-09). The enums come
from `annotate.models`, so model output and annotations can't drift apart.

Issue IDs are checked against issue list v1 when the call passes a validation context
`{"issue_ids": [...]}` (see `ModelClient.call`); without one the check is skipped.

Occurrence IDs are deterministic (TX-06): `occ_` + the first 16 hex characters of SHA-256
over the comment ID, the task-text start and end offsets, and the normalization version.
"""

from __future__ import annotations

import hashlib
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, model_validator

from evidence_mapper.annotate.models import (
    UNMAPPED,
    EvidenceStatus,
    Kind,
    LinkBasis,
    Modality,
    ScopeStatus,
    SourceType,
)


def occurrence_id(comment_id: str, start: int, end: int, normalization: str) -> str:
    key = f"{comment_id}\x00{start}\x00{end}\x00{normalization}"
    return "occ_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class E1ScopeValue(_Out):
    """One scope field (rubric §2.6). `unknown` has no value: never guess."""

    value: str | None = None
    status: ScopeStatus = ScopeStatus.unknown

    @model_validator(mode="after")
    def _unknown_has_no_value(self) -> Self:
        if self.status == ScopeStatus.unknown and self.value:
            raise ValueError("an unknown scope field has no value")
        if self.status != ScopeStatus.unknown and not self.value:
            raise ValueError("an explicit or inferred scope field needs a value")
        return self


class E1Scope(_Out):
    """The six scope fields (TX-04). A field left out is `unknown`."""

    population: E1ScopeValue = E1ScopeValue()
    timeframe: E1ScopeValue = E1ScopeValue()
    geography: E1ScopeValue = E1ScopeValue()
    measurement_basis: E1ScopeValue = E1ScopeValue()
    condition: E1ScopeValue = E1ScopeValue()
    modality: E1ScopeValue = E1ScopeValue()

    @model_validator(mode="after")
    def _modality_values(self) -> Self:
        value = self.modality.value
        if value is not None and value not in set(Modality):
            raise ValueError(f"modality must be one of {', '.join(Modality)}")
        return self


class E1RecValue(_Out):
    """Action, target or actor of a recommendation (rubric §2.7)."""

    value: str | None = None
    status: ScopeStatus = ScopeStatus.unknown

    @model_validator(mode="after")
    def _unknown_has_no_value(self) -> Self:
        if self.status == ScopeStatus.unknown and self.value:
            raise ValueError("an unknown field has no value")
        return self


class E1EvidenceLink(_Out):
    """Evidence the commenter supplied (rubric §2.10): a quote from the comment, or the text
    of an external citation."""

    source_type: SourceType
    quote: str | None = None
    citation: str | None = None
    included: bool
    link_basis: LinkBasis

    @model_validator(mode="after")
    def _where(self) -> Self:
        if not self.quote and not self.citation:
            raise ValueError("an evidence link needs a quote or a citation")
        return self


class E1Occurrence(_Out):
    quote: str = Field(min_length=1, description="The occurrence's text, copied exactly")
    kind: Kind
    normalized_statement: str = Field(min_length=1)
    scope: E1Scope = E1Scope()
    action: E1RecValue | None = None
    target: E1RecValue | None = None
    actor: E1RecValue | None = None
    issue_primary: str = Field(min_length=1)
    issue_secondary: str | None = None
    evidence_status: EvidenceStatus
    evidence: list[E1EvidenceLink] = []

    @model_validator(mode="after")
    def _shape(self, info: ValidationInfo) -> Self:
        rec = (self.action, self.target, self.actor)
        if self.kind == Kind.claim and any(f is not None for f in rec):
            raise ValueError("a claim has no action, target or actor")
        if self.kind == Kind.recommendation and any(f is None for f in rec):
            raise ValueError("a recommendation has action, target and actor")
        if self.issue_secondary is not None and self.issue_secondary == self.issue_primary:
            raise ValueError("the secondary issue repeats the primary issue")
        issue_ids = (info.context or {}).get("issue_ids")
        if issue_ids is not None:
            if self.issue_primary != UNMAPPED and self.issue_primary not in issue_ids:
                raise ValueError("issue_primary is not in the issue list")
            if self.issue_secondary is not None and self.issue_secondary not in issue_ids:
                raise ValueError("issue_secondary is not in the issue list")
        return self


class E1Output(_Out):
    """Every occurrence in one chunk, in text order. An empty list is a valid answer."""

    occurrences: list[E1Occurrence]
