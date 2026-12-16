"""G0 reader labels: output schemas, grid checks and the import (g0-unit design Decision 3;
tasks 4.1 to 4.3).

A labels file is one reader's answer for one unit and one batch of comments, in the format
the reader instructions give (`docs/g0/reader-u1.md` to `reader-u4.md`):

- **U1:** the existing `LabelsFile` (`annotate/review.py`): regions with spans as exact
  quotes. Converted to `Occurrence`s by the same quote location and pass 1 import as the
  holdout drafts (`labels_comment_result`).
- **U2:** `{set_id, unit: "u2", comments: [{comment_id, units: {unit_id: [{kind,
  statement}]}}]}`. Sentences left out have no propositions.
- **U3 and U4:** `{set_id, unit, comments: [{comment_id, labels: {unit_id: label}}]}`, with
  exactly one of none, claim, recommendation or both for every unit of the comment.

Checks are per comment, so one bad comment doesn't sink a batch: it is reported by ID and
re-read by a fresh reader (stop criterion 2). The envelope (set ID, unit, a list of comments)
must parse, or the file is refused whole. A repeated unit ID inside one JSON object is
detected before validation, since a plain JSON load would silently keep the last one.

Problems name IDs, field paths and error types only, never the values (SP-01): a
validation error's input could be comment text.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evidence_mapper.annotate.models import Kind
from evidence_mapper.annotate.review import LabelComment
from evidence_mapper.evaluation.g0.grid import CommentGrid
from evidence_mapper.evaluation.g0.tasks import Unit, unit_ids


class ReadError(Exception):
    """The labels file can't be read as a whole. Nothing was recorded."""


class Reader(StrEnum):
    a = "a"  # opus (ADR 0020)
    b = "b"  # sonnet


class Label(StrEnum):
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


# --- schemas ---


class Proposition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Kind
    statement: str = Field(min_length=1)


class U2Comment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    comment_id: str
    units: dict[str, list[Proposition]]


class LabelledComment(BaseModel):
    """U3 and U4."""

    model_config = ConfigDict(extra="forbid")
    comment_id: str
    labels: dict[str, Label]


class Envelope(BaseModel):
    """The file around the comments. `unit` is absent from U1 files (`LabelsFile`)."""

    model_config = ConfigDict(extra="forbid")
    set_id: str
    unit: Literal["u2", "u3", "u4"] | None = None
    comments: list[Any]


CommentRead = LabelComment | U2Comment | LabelledComment


class _Keys(dict[str, Any]):
    """A JSON object that remembers keys it saw more than once."""

    repeated: list[str]


def _pairs(pairs: list[tuple[str, Any]]) -> _Keys:
    out = _Keys()
    out.repeated = []
    for k, v in pairs:
        if k in out:
            out.repeated.append(k)
        out[k] = v
    return out


def _errors(err: ValidationError) -> str:
    """Field paths and error types only: never the input values."""
    return "; ".join(
        f"{'.'.join(str(x) for x in e['loc']) or '(top)'}: {e['type']}" for e in err.errors()
    )


# --- parsing ---


@dataclass
class Parsed:
    """A labels file, split per comment. `comments` keeps the file's order; `failed` maps a
    comment ID (or `#<index>` when it has none) to its problems."""

    set_id: str
    unit: Unit
    comments: dict[str, CommentRead] = field(default_factory=dict)
    failed: dict[str, list[str]] = field(default_factory=dict)


def parse(body: str, unit: Unit, set_id: str) -> Parsed:
    """Validate the envelope and every comment against `unit`'s schema. Raises `ReadError`
    only when the envelope is wrong; a comment's own problems go to `failed`."""
    try:
        raw = json.loads(body, object_pairs_hook=_pairs)
    except ValueError as err:
        raise ReadError(f"not JSON ({type(err).__name__})") from None
    if not isinstance(raw, dict):
        raise ReadError("not a JSON object")
    if raw.repeated:
        raise ReadError(f"repeated top-level keys: {', '.join(sorted(set(raw.repeated)))}")
    try:
        env = Envelope.model_validate(raw)
    except ValidationError as err:
        raise ReadError(f"invalid file: {_errors(err)}") from None
    want_unit = None if unit == Unit.u1 else unit.value
    if env.unit != want_unit:
        raise ReadError(f"the file's unit is {env.unit or '(none)'}, not {unit}")
    if env.set_id != set_id:
        raise ReadError(f"the file is for set {env.set_id}, not {set_id}")
    model: type[BaseModel] = {
        Unit.u1: LabelComment,
        Unit.u2: U2Comment,
        Unit.u3: LabelledComment,
        Unit.u4: LabelledComment,
    }[unit]
    out = Parsed(set_id=set_id, unit=unit)
    for i, c in enumerate(raw["comments"]):  # the raw objects keep their repeated keys
        cid = c.get("comment_id") if isinstance(c, dict) else None
        name = cid if isinstance(cid, str) and cid else f"#{i}"
        problems: list[str] = []
        if name in out.comments or name in out.failed:
            out.failed.setdefault(name, []).append("the comment appears more than once")
            out.comments.pop(name, None)
            continue
        if not isinstance(c, dict):
            out.failed[name] = ["not a JSON object"]
            continue
        problems += [f"repeated key {k}" for k in sorted(set(c.repeated))]
        inner = c.get("labels") if unit in (Unit.u3, Unit.u4) else c.get("units")
        if isinstance(inner, _Keys):
            problems += [f"{k}: repeated unit ID" for k in sorted(set(inner.repeated))]
        try:
            read = model.model_validate(c)
        except ValidationError as err:
            problems.append(_errors(err))
            read = None
        if problems or read is None:
            out.failed[name] = problems
        else:
            out.comments[name] = read
    return out


# --- grid checks (U2 to U4) ---


def grid_problems(read: CommentRead, grid: CommentGrid, unit: Unit) -> list[str]:
    """Unknown unit IDs (including another comment's), and for U3 and U4 completeness.
    Repeated IDs are caught in `parse`. U1 has no grid: its check is the quote location."""
    if unit == Unit.u1:
        return []
    if isinstance(read, U2Comment):
        given = list(read.units)
    elif isinstance(read, LabelledComment):
        given = list(read.labels)
    else:
        raise TypeError(f"a {unit} read can't be a U1 labels comment")
    known = unit_ids(grid, unit)
    known_set, given_set = set(known), set(given)
    problems = [
        f"{u}: not a unit of this comment's {unit} grid" for u in given if u not in known_set
    ]
    if unit in (Unit.u3, Unit.u4):
        missing = [u for u in known if u not in given_set]
        if missing:
            problems.append(f"{len(missing)} units have no label (first: {missing[0]})")
    return problems


# --- what a read counts as (A's units, design Decision 6) ---


def positives(read: CommentRead, unit: Unit) -> dict[tuple[str, Kind], int]:
    """(unit ID, kind) -> count. U2 counts propositions per (sentence, kind); U3 and U4 give
    1 per positive (unit, kind). Not for U1 (occurrences are matched by AM-02)."""
    out: dict[tuple[str, Kind], int] = {}
    if isinstance(read, U2Comment):
        for uid, props in read.units.items():
            for p in props:
                out[(uid, p.kind)] = out.get((uid, p.kind), 0) + 1
    elif isinstance(read, LabelledComment):
        for uid, label in read.labels.items():
            for k in label.kinds():
                out[(uid, k)] = 1
    else:
        raise TypeError("positives() is for U2 to U4")
    return out
