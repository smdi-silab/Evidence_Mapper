"""Annotation records (spec 006; rubric v0.1 §6; ADR 0009).

These models are the schema for every annotation record, and the source of every choice the
Label Studio configurations offer (FR-2), so the tool can't offer a value these reject. The
enums follow the rubric's spelling. Nothing here changes the claim and recommendation
semantics (SiLab §4.4), the evidence-status taxonomy (§4.6) or the six pair labels (§7.5,
ADR 0010).

Records hold comment text (spans' text is not stored, but statements, notes and citation text
are), so they are written only under the gitignored data/annotations/.

Holdout amendment (FR-13, spec Q9): holdout records also carry `rubric_sha256`, and an
occurrence may be `flagged` ("relates to another comment"). Both are left out of the JSON
when unset, so dev records keep their earlier bytes.
"""

from enum import StrEnum
from typing import Any, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)


class Kind(StrEnum):
    claim = "claim"
    recommendation = "recommendation"


class ScopeField(StrEnum):
    population = "population"
    timeframe = "timeframe"
    geography = "geography"
    measurement_basis = "measurement_basis"
    condition = "condition"
    modality = "modality"


class ScopeStatus(StrEnum):
    explicit = "explicit"
    inferred = "inferred"
    unknown = "unknown"


class Modality(StrEnum):
    """Values of the `modality` scope field (rubric §2.6)."""

    must = "must"
    should = "should"
    can = "can"
    will = "will"
    is_ = "is"


class RecField(StrEnum):
    """Recommendation structure (rubric §2.7)."""

    action = "action"
    target = "target"
    actor = "actor"


class EvidenceStatus(StrEnum):
    EVIDENCE_INCLUDED = "EVIDENCE_INCLUDED"
    EXTERNAL_EVIDENCE_CITED = "EXTERNAL_EVIDENCE_CITED"
    EVIDENCE_UNCLEAR = "EVIDENCE_UNCLEAR"
    NO_EVIDENCE_IDENTIFIED = "NO_EVIDENCE_IDENTIFIED"


class SourceType(StrEnum):
    attachment_content = "attachment_content"
    in_text_data = "in_text_data"
    firsthand_account = "firsthand_account"
    external_citation = "external_citation"


class LinkBasis(StrEnum):
    explicit = "explicit"
    inferred = "inferred"


class PairLabel(StrEnum):
    EQUIVALENT = "EQUIVALENT"
    DIRECT_CONFLICT = "DIRECT_CONFLICT"
    PARTIAL_OR_QUALIFIED_CONFLICT = "PARTIAL_OR_QUALIFIED_CONFLICT"
    RELATED_COMPATIBLE = "RELATED_COMPATIBLE"
    UNRELATED = "UNRELATED"
    INDETERMINATE = "INDETERMINATE"


CONFLICT_LABELS = frozenset({PairLabel.DIRECT_CONFLICT, PairLabel.PARTIAL_OR_QUALIFIED_CONFLICT})


class Subtype(StrEnum):
    qualifies = "qualifies"
    alternative = "alternative"
    refines = "refines"


class Dimension(StrEnum):
    polarity = "polarity"
    value = "value"
    population = "population"
    timeframe = "timeframe"
    geography = "geography"
    measurement_basis = "measurement_basis"
    condition = "condition"
    modality = "modality"


class IndeterminateReason(StrEnum):
    ambiguous_term = "ambiguous_term"
    ambiguous_scope = "ambiguous_scope"
    missing_context = "missing_context"
    needs_domain_expertise = "needs_domain_expertise"


class PairSource(StrEnum):
    within_issue = "within_issue"
    pooled = "pooled"
    random_cross_issue = "random_cross_issue"
    cross_issue_recommendation = "cross_issue_recommendation"
    flagged = "flagged"
    challenge = "challenge"


UNMAPPED = "UNMAPPED"
INDETERMINATE = "INDETERMINATE"


# Optional fields left out of a record's JSON at their default (dev records keep their bytes).
_OMIT_AT_DEFAULT: dict[str, Any] = {"rubric_sha256": None, "flagged": False}


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    @model_serializer(mode="wrap")
    def _omit_unset(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for key, default in _OMIT_AT_DEFAULT.items():
            if key in data and data[key] == default:
                del data[key]
        return data


class Locator(Record):
    """A stretch of one page of the frozen normalized text (AM-09). Offsets are page-relative
    code-point offsets into the page row of pages.jsonl; `doc_id` is the comment ID for the
    body, otherwise the attachment ID."""

    doc_id: str
    page: int = Field(ge=1)
    start: int = Field(ge=0)
    end: int

    @model_validator(mode="after")
    def _nonempty(self) -> Self:
        if self.end <= self.start:
            raise ValueError(f"empty locator {self.doc_id} p{self.page} {self.start}-{self.end}")
        return self


Span = list[Locator]


class ScopeValue(Record):
    value: str | None = None
    status: ScopeStatus = ScopeStatus.unknown
    span: Span | None = None

    @model_validator(mode="after")
    def _unknown_has_no_value(self) -> Self:
        if self.status == ScopeStatus.unknown and self.value:
            raise ValueError("an unknown scope field has no value (rubric §2.6: never guess)")
        return self


class RecValue(Record):
    value: str | None = None
    status: ScopeStatus = ScopeStatus.unknown


class Occurrence(Record):
    occurrence_id: str
    comment_id: str
    annotator: str
    kind: Kind
    spans: Span = Field(min_length=1)
    restatement_spans: list[Span] = []
    normalized_statement: str = Field(min_length=1)
    scope: dict[ScopeField, ScopeValue]
    action: RecValue | None = None
    target: RecValue | None = None
    actor: RecValue | None = None
    issue_primary: str
    issue_secondary: str | None = None
    evidence_status: EvidenceStatus
    uncertain: bool = False
    flagged: bool = False
    notes: str | None = None
    rubric_version: str
    rubric_sha256: str | None = None

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if set(self.scope) != set(ScopeField):
            raise ValueError("scope must hold all six fields (TX-04)")
        modality = self.scope[ScopeField.modality].value
        if modality is not None and modality not in set(Modality):
            raise ValueError(f"modality must be one of {', '.join(Modality)}")
        rec = (self.action, self.target, self.actor)
        if self.kind == Kind.claim and any(f is not None for f in rec):
            raise ValueError("a claim has no action, target or actor")
        if self.kind == Kind.recommendation and any(f is None for f in rec):
            raise ValueError("a recommendation has action, target and actor (rubric §2.7)")
        if self.issue_secondary is not None and self.issue_secondary == self.issue_primary:
            raise ValueError("the secondary issue repeats the primary issue")
        return self


class EvidenceLink(Record):
    occurrence_id: str
    comment_id: str
    annotator: str
    source_type: SourceType
    locator: Span | None = None
    citation_text: str | None = None
    included: bool
    link_basis: LinkBasis
    rubric_version: str
    rubric_sha256: str | None = None

    @model_validator(mode="after")
    def _where(self) -> Self:
        if self.locator is None and not self.citation_text:
            raise ValueError("an evidence link needs a locator or citation text")
        return self


class PremiseLink(Record):
    recommendation_id: str
    claim_id: str
    comment_id: str
    annotator: str
    cue_span: Span | None = None
    rubric_version: str
    rubric_sha256: str | None = None


class EquivalenceGroup(Record):
    group_id: str
    issue: str
    kind: Kind
    member_occurrence_ids: list[str] = Field(min_length=1)
    annotator: str
    reviewer: str | None = None


class PairLabelRecord(Record):
    pair_id: str
    a: str
    b: str
    kind: Kind
    label: PairLabel
    subtype: Subtype | None = None
    dimension: Dimension | None = None
    indeterminate_reason: IndeterminateReason | None = None
    annotator: str
    pair_source: PairSource
    uncertain: bool = False
    notes: str | None = None
    rubric_version: str
    rubric_sha256: str | None = None

    @model_validator(mode="after")
    def _label_fields(self) -> Self:
        if (self.label == PairLabel.INDETERMINATE) != (self.indeterminate_reason is not None):
            raise ValueError("INDETERMINATE needs a reason, and only INDETERMINATE has one")
        if self.dimension is not None and self.label not in CONFLICT_LABELS:
            raise ValueError("only conflicts have a dimension (rubric §4.2 step 5)")
        if self.a == self.b:
            raise ValueError("a pair needs two different items")
        return self


class AdjudicationRecord(BaseModel):
    """One disagreement and its resolution (rubric §5, §6). Raw values are kept as given."""

    model_config = ConfigDict(extra="forbid")

    item_id: str
    field: str
    value_a: Any = None
    value_b: Any = None
    final_value: Any = None
    reason: str | None = None
    decided_by: str | None = None

    @property
    def decided(self) -> bool:
        return self.final_value is not None and bool(self.reason) and bool(self.decided_by)
