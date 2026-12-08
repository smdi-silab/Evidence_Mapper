"""Label Studio labeling configurations (spec 006, FR-2; AC-6).

Generated from the Pydantic enums and the issue list, so the tool offers no value the models
reject. The XML holds no comment text. Control names here are the contract with the import
(ls_import.py), which reads results by these names.

Label Studio 1.23.2 facts this relies on (plan 006, checked in the package source):
- `Text` with `valueType="text"` escapes the task text before display; `HyperText` is never used.
- Per-region controls (`perRegion="true"`) share their region's result `id`.
- A per-region control's `whenLabelValue` matches **one** label (`hasLabel(value)`), so fields
  shared by claims and recommendations carry none and show for any selected region; the import
  refuses them on other regions.
- Relations carry labels only, so evidence fields sit on the evidence region (option (a)).
"""

import xml.etree.ElementTree as ET
from enum import StrEnum

from evidence_mapper.annotate.inputs import IssueList
from evidence_mapper.annotate.models import (
    Dimension,
    EvidenceStatus,
    IndeterminateReason,
    Kind,
    LinkBasis,
    Modality,
    PairLabel,
    RecField,
    ScopeField,
    ScopeStatus,
    SourceType,
    Subtype,
)

TEXT = "text"
REGION = "region"


class RegionLabel(StrEnum):
    CLAIM = "CLAIM"
    RECOMMENDATION = "RECOMMENDATION"
    EVIDENCE = "EVIDENCE"
    RESTATEMENT = "RESTATEMENT"
    SCOPE_SPAN = "SCOPE_SPAN"
    CUE = "CUE"


KIND_OF_LABEL = {RegionLabel.CLAIM: Kind.claim, RegionLabel.RECOMMENDATION: Kind.recommendation}

EVIDENCE_FOR = "evidence_for"
JUSTIFIED_BY = "justified_by"
RESTATES = "restates"
CUE = "cue"
SCOPE_PREFIX = "scope:"
RELATION_LABELS = [EVIDENCE_FOR, JUSTIFIED_BY, RESTATES, CUE] + [
    f"{SCOPE_PREFIX}{f}" for f in ScopeField
]

# Per-region controls on claims and recommendations.
STATEMENT = "statement"
ISSUE_PRIMARY = "issue_primary"
ISSUE_SECONDARY = "issue_secondary"
EVIDENCE_STATUS = "evidence_status"
UNCERTAIN = "uncertain"
UNCERTAIN_VALUE = "uncertain"
# Holdout amendment (spec Q9): a reminder that this occurrence relates to another comment;
# turned into flagged group pairs in pass 2.
FLAG = "flag"
FLAG_VALUE = "related_elsewhere"
FLAG_HINT = "Relates to another comment (turn it into a flagged pair in pass 2)"
NOTES = "notes"
# Per-region controls on evidence regions.
SOURCE_TYPE = "source_type"
INCLUDED = "included"
INCLUDED_YES = "included"
INCLUDED_NO = "not_included"
LINK_BASIS = "link_basis"
EVIDENCE_NOTES = "evidence_notes"


def scope_value(f: ScopeField) -> str:
    return f"scope_{f}_value"


def scope_status(f: ScopeField) -> str:
    return f"scope_{f}_status"


def rec_value(f: RecField) -> str:
    return f"{f}_value"


def rec_status(f: RecField) -> str:
    return f"{f}_status"


OCCURRENCE_CONTROLS = (
    [STATEMENT, ISSUE_PRIMARY, ISSUE_SECONDARY, EVIDENCE_STATUS, UNCERTAIN, FLAG, NOTES]
    + [scope_value(f) for f in ScopeField]
    + [scope_status(f) for f in ScopeField]
)
RECOMMENDATION_CONTROLS = [rec_value(f) for f in RecField] + [rec_status(f) for f in RecField]
EVIDENCE_CONTROLS = [SOURCE_TYPE, INCLUDED, LINK_BASIS, EVIDENCE_NOTES]

# Pass 3 controls.
PAIR_A = "a"
PAIR_B = "b"
LABEL = "label"
SUBTYPE = "subtype"
DIMENSION = "dimension"
INDETERMINATE_REASON = "indeterminate_reason"

COLORS = {
    RegionLabel.CLAIM: "#4e79a7",
    RegionLabel.RECOMMENDATION: "#f28e2b",
    RegionLabel.EVIDENCE: "#59a14f",
    RegionLabel.RESTATEMENT: "#b07aa1",
    RegionLabel.SCOPE_SPAN: "#edc948",
    RegionLabel.CUE: "#9c755f",
}


def _el(parent: ET.Element, tag: str, **attrs: str) -> ET.Element:
    return ET.SubElement(parent, tag, attrs)


def _choices(
    parent: ET.Element,
    name: str,
    values: list[str],
    *,
    to: str = TEXT,
    per_region: bool = True,
    multiple: bool = False,
    when: str | None = None,
    hints: dict[str, str] | None = None,
) -> None:
    attrs = {"name": name, "toName": to, "choice": "multiple" if multiple else "single"}
    if per_region:
        attrs["perRegion"] = "true"
    if when:
        attrs["whenLabelValue"] = when
    attrs["showInline"] = "true"
    el = _el(parent, "Choices", **attrs)
    for v in values:
        choice = {"value": v}
        if hints and v in hints:
            choice["hint"] = hints[v]
        _el(el, "Choice", **choice)


def _textarea(
    parent: ET.Element,
    name: str,
    *,
    to: str = TEXT,
    per_region: bool = True,
    when: str | None = None,
    placeholder: str = "",
) -> None:
    attrs = {"name": name, "toName": to, "maxSubmissions": "1", "editable": "true", "rows": "2"}
    if per_region:
        attrs["perRegion"] = "true"
    if when:
        attrs["whenLabelValue"] = when
    if placeholder:
        attrs["placeholder"] = placeholder
    _el(parent, "TextArea", **attrs)


def _render(root: ET.Element) -> str:
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="unicode") + "\n"


def pass1_config(issues: IssueList, rubric_version: str) -> str:
    root = ET.Element("View")
    _el(root, "Style").text = ".htx-text{white-space:pre-wrap}"
    _el(
        root,
        "Header",
        value=f"Pass 1: occurrences (rubric {rubric_version}, issue list {issues.version})",
        size="5",
    )
    labels = _el(root, "Labels", name=REGION, toName=TEXT, choice="single")
    for lab in RegionLabel:
        _el(labels, "Label", value=lab.value, background=COLORS[lab])
    rel = _el(root, "Relations")
    for r in RELATION_LABELS:
        _el(rel, "Relation", value=r)
    _el(root, "Text", name=TEXT, value="$text", valueType="text", granularity="symbol")

    occ = _el(root, "View", visibleWhen="region-selected")
    _el(occ, "Header", value="Claim or recommendation (select its region)", size="6")
    _textarea(occ, STATEMENT, placeholder="Normalized statement (rubric §2.5)")
    hints = {i.id: i.label for i in issues.issues}
    _el(occ, "Header", value="Primary issue", size="6")
    _choices(occ, ISSUE_PRIMARY, issues.choices(), hints=hints)
    _el(occ, "Header", value="Secondary issue (optional)", size="6")
    _choices(occ, ISSUE_SECONDARY, issues.choices(), hints=hints)
    _el(occ, "Header", value="Evidence status", size="6")
    _choices(occ, EVIDENCE_STATUS, [s.value for s in EvidenceStatus])
    for f in ScopeField:
        _el(occ, "Header", value=f"Scope: {f}", size="6")
        if f == ScopeField.modality:
            _choices(occ, scope_value(f), [m.value for m in Modality])
        else:
            _textarea(occ, scope_value(f), placeholder=f"{f} (leave empty when unknown)")
        _choices(occ, scope_status(f), [s.value for s in ScopeStatus])
    for f in RecField:
        rlab = RegionLabel.RECOMMENDATION.value
        _el(occ, "Header", value=f"Recommendation: {f}", size="6")
        _textarea(occ, rec_value(f), when=rlab, placeholder=f"{f}")
        _choices(occ, rec_status(f), [s.value for s in ScopeStatus], when=rlab)
    _choices(occ, UNCERTAIN, [UNCERTAIN_VALUE], multiple=True)
    _choices(occ, FLAG, [FLAG_VALUE], multiple=True, hints={FLAG_VALUE: FLAG_HINT})
    _textarea(occ, NOTES, placeholder="Notes")

    ev = _el(root, "View", visibleWhen="region-selected")
    elab = RegionLabel.EVIDENCE.value
    _el(ev, "Header", value="Evidence region (select it)", size="6")
    _choices(ev, SOURCE_TYPE, [s.value for s in SourceType], when=elab)
    _choices(ev, INCLUDED, [INCLUDED_YES, INCLUDED_NO], when=elab)
    _choices(ev, LINK_BASIS, [b.value for b in LinkBasis], when=elab)
    _textarea(ev, EVIDENCE_NOTES, when=elab, placeholder="Evidence notes")
    return _render(root)


def pass3_config(rubric_version: str) -> str:
    root = ET.Element("View")
    _el(root, "Style").text = ".htx-text{white-space:pre-wrap}"
    _el(root, "Header", value=f"Pass 3: pair labels (rubric {rubric_version})", size="5")
    _el(root, "Header", value="A", size="6")
    _el(root, "Text", name=PAIR_A, value="$a", valueType="text")
    _el(root, "Header", value="B", size="6")
    _el(root, "Text", name=PAIR_B, value="$b", valueType="text")
    _el(root, "Header", value="Label", size="6")
    _choices(root, LABEL, [x.value for x in PairLabel], to=PAIR_A, per_region=False)
    _el(root, "Header", value="Subtype (none: leave empty)", size="6")
    _choices(root, SUBTYPE, [x.value for x in Subtype], to=PAIR_A, per_region=False)
    _el(root, "Header", value="Dimension (conflicts only)", size="6")
    _choices(root, DIMENSION, [x.value for x in Dimension], to=PAIR_A, per_region=False)
    _el(root, "Header", value="Indeterminate reason (INDETERMINATE only)", size="6")
    _choices(
        root,
        INDETERMINATE_REASON,
        [x.value for x in IndeterminateReason],
        to=PAIR_A,
        per_region=False,
    )
    _choices(root, UNCERTAIN, [UNCERTAIN_VALUE], to=PAIR_A, per_region=False, multiple=True)
    _textarea(root, NOTES, to=PAIR_A, per_region=False, placeholder="Notes")
    return _render(root)


def pass1_name(issues: IssueList) -> str:
    return f"pass1.issues-{issues.version}.xml"


PASS3_NAME = "pass3.xml"
