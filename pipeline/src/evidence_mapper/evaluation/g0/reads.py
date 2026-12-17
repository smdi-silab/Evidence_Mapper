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
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.models import Kind
from evidence_mapper.annotate.review import LabelComment
from evidence_mapper.evaluation.g0.grid import CommentGrid
from evidence_mapper.evaluation.g0.schemas import Label
from evidence_mapper.evaluation.g0.tasks import Unit, unit_ids


class ReadError(Exception):
    """The labels file can't be read as a whole. Nothing was recorded."""


class Reader(StrEnum):
    a = "a"  # opus (ADR 0020)
    b = "b"  # sonnet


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


SAFE_TOKEN = re.compile(r"[A-Za-z0-9_.:#-]{1,80}")


def safe(token: object) -> str:
    """A reader-chosen string (an ID, key or choice) as it may appear in a message: echoed
    only when it is a short token with no spaces, so no comment text can pass (SP-01)."""
    s = str(token)
    return s if SAFE_TOKEN.fullmatch(s) else "(not an ID)"


def _errors(err: ValidationError) -> str:
    """Field paths and error types only: never the input values. Path parts can be dict
    keys the reader chose, so they pass through `safe`."""
    return "; ".join(
        f"{'.'.join(safe(x) for x in e['loc']) or '(top)'}: {e['type']}" for e in err.errors()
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
        keys = ", ".join(sorted({safe(k) for k in raw.repeated}))
        raise ReadError(f"repeated top-level keys: {keys}")
    try:
        env = Envelope.model_validate(raw)
    except ValidationError as err:
        raise ReadError(f"invalid file: {_errors(err)}") from None
    want_unit = None if unit == Unit.u1 else unit.value
    if env.unit != want_unit:
        raise ReadError(f"the file's unit is {env.unit or '(none)'}, not {unit}")
    if env.set_id != set_id:
        raise ReadError(f"the file is for set {safe(env.set_id)}, not {set_id}")
    model: type[BaseModel] = {
        Unit.u1: LabelComment,
        Unit.u2: U2Comment,
        Unit.u3: LabelledComment,
        Unit.u4: LabelledComment,
    }[unit]
    out = Parsed(set_id=set_id, unit=unit)
    for i, c in enumerate(raw["comments"]):  # the raw objects keep their repeated keys
        cid = c.get("comment_id") if isinstance(c, dict) else None
        name = cid if isinstance(cid, str) and SAFE_TOKEN.fullmatch(cid) else f"#{i}"
        problems: list[str] = []
        if name in out.comments or name in out.failed:
            out.failed.setdefault(name, []).append("the comment appears more than once")
            out.comments.pop(name, None)
            continue
        if not isinstance(c, dict):
            out.failed[name] = ["not a JSON object"]
            continue
        problems += [f"repeated key {k}" for k in sorted({safe(k) for k in c.repeated})]
        inner = c.get("labels") if unit in (Unit.u3, Unit.u4) else c.get("units")
        if isinstance(inner, _Keys):
            problems += [
                f"{k}: repeated unit ID" for k in sorted({safe(k) for k in inner.repeated})
            ]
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
        f"{safe(u)}: not a unit of this comment's {unit} grid" for u in given if u not in known_set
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


def u1_token_problems(lc: LabelComment) -> list[str]:
    """U1 strings the pass 1 import may echo (region keys, relation targets and labels, field
    names and choice values) must be ID-like, or the comment fails without echoing them.
    Offsets aren't allowed: readers give quotes (`docs/g0/reader-u1.md`)."""
    bad = False
    for r in lc.regions:
        tokens = [r.key, *r.fields]
        tokens += [x for rel in r.relations for x in (rel.to, rel.label)]
        tokens += [x for v in r.fields.values() if isinstance(v, list) for x in v]
        bad |= any(not SAFE_TOKEN.fullmatch(t) for t in tokens) or r.region_id is not None
    return ["a region key, relation, field name or choice is not an ID-like token"] if bad else []


# --- the import record (task 4.3) ---


class KindCounts(BaseModel):
    claim: int = 0
    recommendation: int = 0

    def add(self, kind: Kind, n: int = 1) -> None:
        setattr(self, kind.value, getattr(self, kind.value) + n)


class FailedComment(BaseModel):
    comment_id: str  # or `#<index>` when the file gave none usable
    problems: list[str]  # IDs, field paths and error types only


class ReadImport(BaseModel):
    """One labels file: what it held and what passed. Counts and hashes only (SP-01)."""

    set_id: str
    unit: Unit
    reader: Reader
    model_id: str
    labels_sha256: str
    stored: str  # the kept copy, relative to the data directory (gitignored)
    grids_sha256: str | None  # U2 to U4
    rubric_version: str | None  # U1
    imported_at: str
    comments_in_file: int
    valid: list[str]
    failed: list[FailedComment]
    positives: KindCounts  # over valid comments: U1 occurrences, U2 propositions,
    # U3 and U4 positive (unit, kind)
    supersedes: list[str] = []  # comments whose earlier valid read this one replaces
    supersede_reason: str | None = None  # a short label for the lead's decision


class ReadsFile(BaseModel):
    version: str = "v1"
    imports: list[ReadImport] = []


MODEL_ID = re.compile(r"[A-Za-z0-9_.:/@\[\]-]{1,100}")


def check_model_id(model_id: str) -> None:
    if not MODEL_ID.fullmatch(model_id):
        raise ReadError("the model ID must be the session's model ID, with no spaces")


def check_comments(
    parsed: Parsed,
    set_comments: set[str],
    grids: dict[str, CommentGrid] | None,
    u1_positives: Callable[[LabelComment], KindCounts] | None = None,
) -> tuple[dict[str, KindCounts], dict[str, list[str]]]:
    """Each parsed comment against the set and its grid (U2 to U4) or its quotes (U1,
    through `u1_positives`, which raises `AnnotateError` on a problem). Returns the valid
    comments with their positive counts, and every failed comment with its problems."""
    valid: dict[str, KindCounts] = {}
    failed = {k: list(v) for k, v in parsed.failed.items()}
    for cid, read in parsed.comments.items():
        if cid not in set_comments:
            failed[cid] = ["not a comment of this set"]
            continue
        try:
            if isinstance(read, LabelComment):
                assert u1_positives is not None
                problems = u1_token_problems(read)
                if not problems:
                    valid[cid] = u1_positives(read)
            else:
                assert grids is not None
                problems = grid_problems(read, grids[cid], parsed.unit)
                if not problems:
                    counts = KindCounts()
                    for (_, kind), n in positives(read, parsed.unit).items():
                        counts.add(kind, n)
                    valid[cid] = counts
        except AnnotateError as err:
            problems = [str(err)]
        if problems:
            failed[cid] = problems
    return valid, failed


@dataclass
class Coverage:
    """One (set, unit, reader): which comments have a valid read, and which still fail."""

    valid: dict[str, str]  # comment ID -> labels file SHA-256
    failing: dict[str, int]  # comment ID -> failed attempts, for comments with no valid read
    missing: list[str]  # set comments never read

    def failed_after_reread(self) -> list[str]:
        """Comments that failed again after their one re-read (stop criterion 2)."""
        return sorted(c for c, n in self.failing.items() if n >= 2)


def coverage(
    reads: ReadsFile, set_id: str, unit: Unit, reader: Reader, set_comments: list[str]
) -> Coverage:
    valid: dict[str, str] = {}
    attempts: dict[str, int] = {}
    for imp in reads.imports:
        if (imp.set_id, imp.unit, imp.reader) != (set_id, unit, reader):
            continue
        for cid in imp.valid:
            valid[cid] = imp.labels_sha256
        for f in imp.failed:
            attempts[f.comment_id] = attempts.get(f.comment_id, 0) + 1
    failing = {c: n for c, n in attempts.items() if c not in valid and c in set(set_comments)}
    missing = [c for c in set_comments if c not in valid and c not in failing]
    return Coverage(valid, failing, missing)


def add_import(reads: ReadsFile, new: ReadImport) -> bool:
    """Append `new`. False (nothing changed) if the same file was already imported for the
    same set, unit and reader. Raises `ReadError` if it holds a comment that already has a
    valid read: a comment is re-read only after it failed, unless `new.supersedes` names it
    (a re-read the lead decided; the latest valid read is the one scored)."""
    same = [
        i
        for i in reads.imports
        if (i.set_id, i.unit, i.reader) == (new.set_id, new.unit, new.reader)
    ]
    if any(i.labels_sha256 == new.labels_sha256 for i in same):
        return False
    done = {c for i in same for c in i.valid}
    again = sorted(done & ({*new.valid} | {f.comment_id for f in new.failed}))
    if again and new.supersedes and set(again) <= set(new.supersedes):
        again = []
    if again:
        raise ReadError(
            f"already read validly for {new.unit}/{new.reader}: {', '.join(again)} "
            "(only a failed comment is re-read)"
        )
    reads.imports.append(new)
    return True
