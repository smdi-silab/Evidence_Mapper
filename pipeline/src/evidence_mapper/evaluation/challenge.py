"""The challenge set (spec 007 FR-14; SiLab §7.8; design §5.3.2), loaded and checked.

A design artifact from Claude (chat) (D-04): 20 to 30 same-kind pairs with gold labels, built
from dev occurrences and written cases, including prompt-injection passages (SP-02). Each
case is scored separately from dev30's pairs (`pair_source = challenge`).

The file holds dev text, so it stays gitignored at
`data/annotations/dev/challenge/challenge.v<n>.jsonl`; runs record its SHA-256
(`Inputs.challenge_set`). A side is either:

- `dev`: a dev occurrence, by ID, comment and spans. The comment must pass the dev guard
  (FR-3), and the occurrence must be in a named dev set's adjudicated occurrences with the
  same comment, kind and spans. Its quote is read from the frozen pages.
- `written`: a written statement with its own `span_text` and no comment.

Both carry a normalized statement, a primary issue and the six scope fields, which P2 sees.
Loading fails on the first file-level problem and lists every case-level one.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from evidence_mapper.annotate.adjudicate import load_adjudicated_occurrences
from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.inputs import set_id as make_set_id
from evidence_mapper.annotate.models import (
    Dimension,
    IndeterminateReason,
    Kind,
    Locator,
    Occurrence,
    PairLabel,
    ScopeField,
    ScopeValue,
    Subtype,
)
from evidence_mapper.annotate.tasks import page_texts
from evidence_mapper.classification.schemas import PairLabelOutput
from evidence_mapper.models.items import FieldValue, StatementItem
from evidence_mapper.runs.guard import check_dev_only
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.text import Freeze, sha256_file

CHALLENGE_DIR = Path("annotations") / "dev" / "challenge"
MIN_CASES, MAX_CASES = 20, 30
SPAN_JOIN = " … "  # as pass 3 showed a multi-span occurrence (annotate.pairs.group_text)


class ChallengeError(AnnotateError):
    pass


class ChallengeSide(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source: Literal["dev", "written"]
    occurrence_id: str | None = None
    comment_id: str | None = None
    span_text: str | None = None
    spans: list[Locator] | None = None
    normalized_statement: str = Field(min_length=1)
    issue_primary: str
    scope: dict[ScopeField, ScopeValue]

    @model_validator(mode="after")
    def _shape(self) -> Self:
        if set(self.scope) != set(ScopeField):
            raise ValueError("scope must hold all six fields")
        if self.source == "dev":
            if not (self.occurrence_id and self.comment_id and self.spans):
                raise ValueError("a dev side needs occurrence_id, comment_id and spans")
            if self.span_text is not None:
                raise ValueError("a dev side's text comes from the freeze, not span_text")
        else:
            if not self.span_text:
                raise ValueError("a written side needs span_text")
            if self.occurrence_id or self.comment_id or self.spans:
                raise ValueError("a written side has no occurrence, comment or spans")
        return self


class ChallengeCase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    case_id: str
    category: str
    kind: Kind
    a: ChallengeSide
    b: ChallengeSide
    label: PairLabel
    subtype: Subtype | None = None
    dimension: Dimension | None = None
    indeterminate_reason: IndeterminateReason | None = None
    rationale: str

    @model_validator(mode="after")
    def _label_fields(self) -> Self:
        # The same rules as a model's pair label (and PairLabelRecord).
        PairLabelOutput(
            label=self.label,
            subtype=self.subtype,
            dimension=self.dimension,
            indeterminate_reason=self.indeterminate_reason,
        )
        return self

    @property
    def gold(self) -> PairLabelOutput:
        return PairLabelOutput(
            label=self.label,
            subtype=self.subtype,
            dimension=self.dimension,
            indeterminate_reason=self.indeterminate_reason,
        )


class ChallengeSet(BaseModel):
    """A checked challenge set with each side's quote resolved. Holds dev text: never
    written to a committed file or a log."""

    challenge_id: str
    path: Path
    sha256: str
    cases: list[ChallengeCase]
    quotes: dict[tuple[str, str], str]  # (case_id, "a" | "b") -> quote

    def items(self, case: ChallengeCase) -> tuple[StatementItem, StatementItem]:
        """Both sides as statement items (ids "A" and "B"), for P1 and P2."""
        return (
            _item("A", case.kind, case.a, self.quotes[(case.case_id, "a")]),
            _item("B", case.kind, case.b, self.quotes[(case.case_id, "b")]),
        )

    def summary(self) -> dict[str, object]:
        """Counts only: no text, no per-case labels."""
        sides = [s for c in self.cases for s in (c.a, c.b)]
        return {
            "challenge_id": self.challenge_id,
            "sha256": self.sha256,
            "cases": len(self.cases),
            "by_category": dict(sorted(Counter(c.category for c in self.cases).items())),
            "by_kind": dict(sorted(Counter(c.kind.value for c in self.cases).items())),
            "sides_by_source": dict(sorted(Counter(s.source for s in sides).items())),
            "dev_comments": len({s.comment_id for s in sides if s.comment_id}),
        }


def _item(item_id: str, kind: Kind, side: ChallengeSide, quote: str) -> StatementItem:
    return StatementItem(
        item_id=item_id,
        kind=kind,
        quotes=[quote],
        statement=side.normalized_statement,
        scope={
            f.value: FieldValue(value=v.value, status=v.status.value) for f, v in side.scope.items()
        },
    )


def challenge_path(data_dir: Path, version: int = 1) -> Path:
    return data_dir / CHALLENGE_DIR / f"challenge.v{version}.jsonl"


def _parse(path: Path) -> list[ChallengeCase]:
    cases, problems = [], []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            cases.append(ChallengeCase.model_validate(json.loads(line)))
        except (json.JSONDecodeError, ValidationError) as err:
            # Field paths and error types only: values may hold dev text (SP-01).
            if isinstance(err, json.JSONDecodeError):
                problems.append(f"line {n}: not valid JSON")
            else:
                errs = err.errors(include_url=False, include_input=False, include_context=False)
                problems += [
                    f"line {n}: {'.'.join(map(str, e['loc'])) or '(root)'}: {e['type']}"
                    for e in errs
                ]
    if problems:
        raise ChallengeError(f"{path} has invalid cases:\n  " + "\n  ".join(problems))
    return cases


def load_challenge(
    data_dir: Path,
    freeze: Freeze,
    index: SplitIndex,
    set_names: list[str],
    version: int = 1,
) -> ChallengeSet:
    path = challenge_path(data_dir, version)
    if not path.is_file():
        raise ChallengeError(f"No challenge set at {path}")
    cases = _parse(path)
    problems: list[str] = []
    if not MIN_CASES <= len(cases) <= MAX_CASES:
        problems.append(f"{len(cases)} cases; FR-14 asks for {MIN_CASES} to {MAX_CASES}")
    dupes = [k for k, v in Counter(c.case_id for c in cases).items() if v > 1]
    problems += [f"{k}: case ID used more than once" for k in dupes]
    if not any(c.category == "injection" for c in cases):
        problems.append("no prompt-injection case (FR-14, SP-02)")

    dev_sides = [(c, k, s) for c in cases for k, s in (("a", c.a), ("b", c.b)) if s.source == "dev"]
    comment_ids = sorted({s.comment_id for _, _, s in dev_sides if s.comment_id})
    if comment_ids:
        # The guard first: a holdout comment is refused before any of its text is read.
        check_dev_only(data_dir, index, freeze.freeze_id, comment_ids=comment_ids)
    occ: dict[str, Occurrence] = {}
    for name in set_names:
        sid = make_set_id(freeze.freeze_id, name)
        occ.update({o.occurrence_id: o for o in load_adjudicated_occurrences(data_dir, sid)})

    pages: dict[str, dict[tuple[str, int], str]] = {}
    quotes: dict[tuple[str, str], str] = {}
    for case, key, side in dev_sides:
        where = f"{case.case_id}.{key}"
        o = occ.get(side.occurrence_id or "")
        if o is None:
            problems.append(f"{where}: {side.occurrence_id} isn't in sets {set_names}")
            continue
        if o.comment_id != side.comment_id:
            problems.append(f"{where}: comment differs from the occurrence's")
        if o.kind != case.kind:
            problems.append(f"{where}: the occurrence is a {o.kind.value}, the case a {case.kind}")
        if list(o.spans) != list(side.spans or []):
            problems.append(f"{where}: spans differ from the occurrence's")
        cid = side.comment_id or ""
        if cid not in pages:
            pages[cid] = page_texts(freeze, cid)
        parts = []
        for s in side.spans or []:
            page = pages[cid].get((s.doc_id, s.page))
            if page is None or s.end > len(page):
                problems.append(f"{where}: span {s.doc_id} p{s.page} isn't in the frozen text")
                continue
            parts.append(page[s.start : s.end])
        quotes[(case.case_id, key)] = SPAN_JOIN.join(parts)
    for case in cases:
        for key, side in (("a", case.a), ("b", case.b)):
            if side.source == "written":
                quotes[(case.case_id, key)] = side.span_text or ""
    if problems:
        raise ChallengeError(f"{path}:\n  " + "\n  ".join(problems))
    return ChallengeSet(
        challenge_id=f"challenge.v{version}",
        path=path,
        sha256=sha256_file(path),
        cases=cases,
        quotes=quotes,
    )
