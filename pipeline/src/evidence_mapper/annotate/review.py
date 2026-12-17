"""Reviewed-draft holdout annotation (spec 006 FR-19 to FR-24; ADR 0024).

Claude Code drafts each holdout batch; the lead reviews every drafted item on a local page.

- **Labels file** (FR-19): Claude Code's draft, one entry per region, with each span given as
  its exact task text (`quote`, with `nth` when it appears more than once) or as task
  offsets. `build_draft` turns it into a Label Studio-format file, which the normal import
  (FR-3) checks and imports under the annotator `claude-draft`.
- **Items and their hash** (FR-20, FR-21): an item is one drafted occurrence with its evidence
  links and premise links. Its content hash ignores the annotator name, so a redraft that
  changes anything about the item makes an earlier answer stale.
- **Review files** (FR-20): one per batch, written by the page, gitignored (notes are free
  text). `apply_review` builds the reviewed set and the redraft list from them (FR-21).
- **Adopt** (FR-22): the reviewed set becomes the reference only when every item is answered.
- **The page** (FR-20, FR-24): a small server on 127.0.0.1 with a session token, escaped text
  and a strict CSP (SP-02). It saves each click.

Messages and logs hold IDs and counts only (SP-01).
"""

import hashlib
import html
import json
import os
import secrets
import threading
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Literal
from urllib.parse import parse_qs, urlparse

from pydantic import BaseModel, ConfigDict, Field

from evidence_mapper.annotate import adjudicate as adj_mod
from evidence_mapper.annotate import config as c
from evidence_mapper.annotate import ls_import
from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.annotate.inputs import (
    AnnotateError,
    IssueList,
    annotations_dir,
    require_holdout,
    work_dir,
)
from evidence_mapper.annotate.models import (
    EvidenceLink,
    Kind,
    Locator,
    Occurrence,
    PremiseLink,
    ScopeField,
    ScopeStatus,
)
from evidence_mapper.split.text import sha256_bytes, sha256_file, sha256_text

DRAFT_ANNOTATOR = "claude-draft"
Answer = Literal["agree", "disagree", "not_sure"]
ANSWERS: tuple[str, ...] = ("agree", "disagree", "not_sure")
MAX_BODY = 100_000


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _write_json(path: Path, data: Any) -> Path:
    """Atomic write: a reader never sees half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", "utf-8")
    os.replace(tmp, path)
    return path


# Paths (all gitignored: they hold text)


def drafts_dir(data_dir: Path, set_id: str) -> Path:
    return work_dir(data_dir, set_id) / "drafts"


def labels_path(data_dir: Path, set_id: str) -> Path:
    return drafts_dir(data_dir, set_id) / "labels.json"


def draft_path(data_dir: Path, set_id: str) -> Path:
    return drafts_dir(data_dir, set_id) / "draft.json"


def redraft_path(data_dir: Path, set_id: str) -> Path:
    return drafts_dir(data_dir, set_id) / "redraft.json"


def handled_path(data_dir: Path, set_id: str) -> Path:
    return drafts_dir(data_dir, set_id) / "handled.json"


def review_dir(data_dir: Path, set_id: str) -> Path:
    return annotations_dir(data_dir, set_id) / "review"


def review_path(data_dir: Path, set_id: str, batch: int) -> Path:
    return review_dir(data_dir, set_id) / f"batch-{batch}.json"


def reviewed_path(data_dir: Path, set_id: str, kind: str) -> Path:
    return annotations_dir(data_dir, set_id) / "reviewed" / f"{kind}.jsonl"


# FR-19: the labels file and the draft


class LabelRelation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str
    to: str  # the key of another region in the same comment


class LabelRegion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1)
    label: c.RegionLabel
    quote: str | None = None
    nth: int | None = None  # which appearance of `quote` (from 0), needed when it repeats
    start: int | None = None
    end: int | None = None
    region_id: str | None = None
    fields: dict[str, str | list[str]] = {}
    relations: list[LabelRelation] = []


class LabelComment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    comment_id: str
    regions: list[LabelRegion] = []


class LabelsFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    set_id: str
    comments: list[LabelComment]


def load_labels(path: Path) -> LabelsFile:
    if not path.is_file():
        raise AnnotateError(f"No labels file at {path}")
    try:
        return LabelsFile.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as err:
        raise AnnotateError(f"The labels file is invalid: {err}") from None


def task_texts(data_dir: Path, set_id: str) -> dict[str, str]:
    """Every built holdout task's text, by comment ID, from the batch task files."""
    manifest = tasks_mod.load_task_manifest(data_dir, set_id)
    out: dict[str, str] = {}
    for b in manifest.batches or []:
        path = tasks_mod.batch_file_path(data_dir, set_id, b.batch)
        for t in json.loads(path.read_text(encoding="utf-8")):
            out[str(t["data"]["comment_id"])] = str(t["data"]["text"])
    return out


def region_offsets(r: LabelRegion, text: str) -> tuple[int, int]:
    """A region's task offsets: from its exact quote (the `nth` appearance, from 0, required
    when the quote repeats), or from `start` and `end`. Messages hold keys only."""
    if r.quote is None:
        if r.start is None or r.end is None:
            raise AnnotateError(f"region {r.key}: give a quote, or start and end")
        return r.start, r.end
    if r.start is not None or r.end is not None:
        raise AnnotateError(f"region {r.key}: give a quote or offsets, not both")
    found = []
    pos = text.find(r.quote)
    while pos != -1 and r.quote:
        found.append(pos)
        pos = text.find(r.quote, pos + 1)
    if not found:
        raise AnnotateError(f"region {r.key}: quote not found in the task text")
    if r.nth is None and len(found) > 1:
        raise AnnotateError(f"region {r.key}: quote appears {len(found)} times; give nth")
    n = r.nth or 0
    if n >= len(found):
        raise AnnotateError(f"region {r.key}: nth {n}, but the quote appears {len(found)} times")
    return found[n], found[n] + len(r.quote)


def _region_id(comment_id: str, key: str) -> str:
    return "d" + hashlib.sha256(f"{comment_id}|{key}".encode()).hexdigest()[:9]


def comment_result(lc: LabelComment, text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """One comment's labels as a Label Studio annotation `result` list, with the problems
    found (keys only, prefixed by the comment ID). Used by the holdout draft and by G0's U1
    import (g0-unit task 4.2)."""
    cid = lc.comment_id
    problems: list[str] = []
    result: list[dict[str, Any]] = []
    ids: dict[str, str] = {}
    for r in lc.regions:
        if r.key in ids:
            problems.append(f"{cid}: region key {r.key} repeats")
            continue
        ids[r.key] = r.region_id or _region_id(cid, r.key)
    for r in lc.regions:
        try:
            s, e = region_offsets(r, text)
        except AnnotateError as err:
            problems.append(f"{cid}: {err}")
            continue
        rid = ids[r.key]
        span = {"start": s, "end": e}
        result.append(
            {
                "id": rid,
                "from_name": c.REGION,
                "to_name": c.TEXT,
                "type": "labels",
                "origin": "manual",
                "value": span | {"text": text[s:e], "labels": [r.label.value]},
            }
        )
        for name, v in r.fields.items():
            kind = "choices" if isinstance(v, list) else "textarea"
            value = span | ({"choices": v} if kind == "choices" else {"text": [v]})
            result.append(
                {
                    "id": rid,
                    "from_name": name,
                    "to_name": c.TEXT,
                    "type": kind,
                    "origin": "manual",
                    "value": value,
                }
            )
        for rel in r.relations:
            if rel.to not in ids:
                problems.append(f"{cid}: region {r.key} relates to unknown key {rel.to}")
                continue
            result.append(
                {
                    "from_id": rid,
                    "to_id": ids[rel.to],
                    "type": "relation",
                    "direction": "right",
                    "labels": [rel.label],
                }
            )
    return result, problems


def _task(n: int, cid: str, text: str, result: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "id": n,
        "data": {"comment_id": cid, "text": text},
        "annotations": [{"id": n, "result": result, "was_cancelled": False, "lead_time": None}],
    }


def build_draft(data_dir: Path, labels: LabelsFile) -> list[dict[str, Any]]:
    """A Label Studio-format export for every built task, in batch order. Every built task
    must be in the labels file (an empty `regions` list is zero occurrences), so a batch not
    yet drafted can't be imported as empty by mistake."""
    require_holdout(labels.set_id, "draft")
    texts = task_texts(data_dir, labels.set_id)
    by_id = {lc.comment_id: lc for lc in labels.comments}
    problems = [f"{cid}: not a built task" for cid in by_id if cid not in texts]
    problems += [f"{cid}: built but not in the labels file" for cid in texts if cid not in by_id]
    tasks: list[dict[str, Any]] = []
    for n, (cid, text) in enumerate(texts.items(), start=1):
        lc = by_id.get(cid)
        if lc is None:
            continue
        result, found = comment_result(lc, text)
        problems += found
        tasks.append(_task(n, cid, text, result))
    if problems:
        raise AnnotateError("Draft refused, nothing written:\n  " + "\n  ".join(problems))
    return tasks


def labels_comment_result(
    lc: LabelComment,
    record: tasks_mod.TaskRecord,
    text: str,
    page_text: dict[tuple[str, int], str],
    *,
    annotator: str,
    rubric_version: str,
    issues: IssueList,
    quotes_only: bool = False,
) -> ls_import.ImportResult:
    """One comment's labels straight to rubric §6 records, through the same quote location
    and pass 1 checks as a draft import, for any set (G0 reads dev sets; g0-unit task 4.2).
    `text` must be the task text `record` was built from. With `quotes_only`, a region given
    by offsets is refused. Raises `AnnotateError` listing the problems (IDs only)."""
    if lc.comment_id != record.comment_id:
        raise AnnotateError(f"{lc.comment_id}: labels for another task ({record.comment_id})")
    if sha256_text(text) != record.text_sha256:
        raise AnnotateError(f"{lc.comment_id}: task text differs from the task record's hash")
    problems: list[str] = []
    if quotes_only:
        problems += [
            f"{lc.comment_id}: region {r.key}: give a quote, not offsets"
            for r in lc.regions
            if r.quote is None or r.start is not None or r.end is not None
        ]
    result, found = comment_result(lc, text)
    problems += found
    if not problems:
        try:
            regions, relations, _ = ls_import._parse_task(
                _task(1, lc.comment_id, text, result), record, page_text
            )
            return ls_import.build_records(
                lc.comment_id,
                regions,
                relations,
                annotator=annotator,
                rubric_version=rubric_version,
                issues=issues,
            )
        except ls_import.ImportProblem as err:
            problems.append(f"{lc.comment_id}: {err}")
    raise AnnotateError("; ".join(problems))


def write_draft(data_dir: Path, set_id: str, tasks: list[dict[str, Any]]) -> Path:
    path = draft_path(data_dir, set_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")
    return path


# Items and their content hash (FR-20, FR-21)


class Item(BaseModel):
    occurrence: Occurrence
    evidence: list[EvidenceLink]
    premises: list[PremiseLink]
    sha256: str


def _dump(r: BaseModel) -> dict[str, Any]:
    d: dict[str, Any] = r.model_dump(mode="json")
    d.pop("annotator", None)
    return d


def item_sha256(o: Occurrence, evidence: list[EvidenceLink], premises: list[PremiseLink]) -> str:
    body = {
        "occurrence": _dump(o),
        "evidence": sorted(
            (_dump(e) for e in evidence), key=lambda d: json.dumps(d, sort_keys=True)
        ),
        "premises": sorted(
            (_dump(p) for p in premises), key=lambda d: json.dumps(d, sort_keys=True)
        ),
    }
    return sha256_text(json.dumps(body, sort_keys=True, ensure_ascii=False))


def draft_items(data_dir: Path, set_id: str) -> dict[str, Item]:
    """Every drafted item, by occurrence ID, from the `claude-draft` raw records."""
    raw = adj_mod.load_raw(data_dir, set_id, DRAFT_ANNOTATOR)
    ev: dict[str, list[EvidenceLink]] = defaultdict(list)
    for e in raw.evidence_links:
        ev[e.occurrence_id].append(e)
    pr: dict[str, list[PremiseLink]] = defaultdict(list)
    for p in raw.premise_links:
        pr[p.recommendation_id].append(p)
        pr[p.claim_id].append(p)
    return {
        o.occurrence_id: Item(
            occurrence=o,
            evidence=ev[o.occurrence_id],
            premises=pr[o.occurrence_id],
            sha256=item_sha256(o, ev[o.occurrence_id], pr[o.occurrence_id]),
        )
        for o in raw.occurrences
    }


# Review files (FR-20)


class ItemAnswer(BaseModel):
    answer: Answer
    note: str | None = None
    item_sha256: str
    answered_at: str


class CommentReview(BaseModel):
    missed: str | None = None
    done: bool = False
    updated_at: str | None = None


class BatchReview(BaseModel):
    set_id: str
    batch: int
    items: dict[str, ItemAnswer] = {}
    comments: dict[str, CommentReview] = {}


def load_review(data_dir: Path, set_id: str, batch: int) -> BatchReview:
    path = review_path(data_dir, set_id, batch)
    if not path.is_file():
        return BatchReview(set_id=set_id, batch=batch)
    try:
        return BatchReview.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as err:
        raise AnnotateError(f"Review file for batch {batch} is invalid: {err}") from None


def write_review(data_dir: Path, review: BatchReview) -> Path:
    return _write_json(
        review_path(data_dir, review.set_id, review.batch), review.model_dump(mode="json")
    )


def review_sha256(data_dir: Path, set_id: str, batch: int) -> str | None:
    path = review_path(data_dir, set_id, batch)
    return sha256_file(path) if path.is_file() else None


# FR-21: applying the review


class BatchCounts(BaseModel):
    batch: int
    drafted: int = 0
    agree: int = 0
    disagree: int = 0
    not_sure: int = 0
    unreviewed: int = 0
    superseded: int = 0  # answers to items that were redrafted or removed
    missed_notes: int = 0
    comments_done: int = 0
    comments: int = 0


class RedraftEntry(BaseModel):
    key: str
    kind: Literal["disagree", "missed", "group", "flag-pair"]
    comment_id: str | None = None
    occurrence_id: str | None = None
    group_id: str | None = None
    note: str


class Outcome(BaseModel):
    occurrences: list[Occurrence] = []
    evidence_links: list[EvidenceLink] = []
    premise_links: list[PremiseLink] = []
    batches: list[BatchCounts] = []
    unreviewed: list[str] = []
    redraft: list[RedraftEntry] = []


def load_handled(data_dir: Path, set_id: str) -> set[str]:
    path = handled_path(data_dir, set_id)
    if not path.is_file():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(k) for k in data.get("handled", [])}


def _short(text: str) -> str:
    return sha256_text(text)[:12]


def apply_review(data_dir: Path, set_id: str) -> Outcome:
    """The reviewed set, per-batch counts, the unreviewed items and the redraft list. An
    answer counts only when its hash matches the item as drafted now (AC-25)."""
    require_holdout(set_id, "review-apply")
    manifest = tasks_mod.load_task_manifest(data_dir, set_id)
    items = draft_items(data_dir, set_id)
    by_comment: dict[str, list[Item]] = defaultdict(list)
    for it in items.values():
        by_comment[it.occurrence.comment_id].append(it)
    handled = load_handled(data_dir, set_id)
    out = Outcome()
    dropped: set[str] = set()
    for b in manifest.batches or []:
        review = load_review(data_dir, set_id, b.batch)
        counts = BatchCounts(batch=b.batch, comments=len(b.comment_ids))
        current = {
            it.occurrence.occurrence_id: it for cid in b.comment_ids for it in by_comment[cid]
        }
        for oid, ans in review.items.items():
            if oid not in current or current[oid].sha256 != ans.item_sha256:
                counts.superseded += 1
        for cid in b.comment_ids:
            cr = review.comments.get(cid)
            if cr is not None:
                counts.comments_done += cr.done
                if cr.missed and cr.missed.strip():
                    counts.missed_notes += 1
                    key = f"m:{cid}:{_short(cr.missed)}"
                    if key not in handled:
                        out.redraft.append(
                            RedraftEntry(key=key, kind="missed", comment_id=cid, note=cr.missed)
                        )
            for it in sorted(by_comment[cid], key=lambda i: i.occurrence.occurrence_id):
                o = it.occurrence
                counts.drafted += 1
                ans = review.items.get(o.occurrence_id)
                if ans is None or ans.item_sha256 != it.sha256:
                    counts.unreviewed += 1
                    out.unreviewed.append(o.occurrence_id)
                    continue
                if ans.answer == "disagree":
                    counts.disagree += 1
                    dropped.add(o.occurrence_id)
                    if ans.note and ans.note.strip():
                        key = f"d:{o.occurrence_id}:{it.sha256[:12]}"
                        if key not in handled:
                            out.redraft.append(
                                RedraftEntry(
                                    key=key,
                                    kind="disagree",
                                    comment_id=cid,
                                    occurrence_id=o.occurrence_id,
                                    note=ans.note,
                                )
                            )
                    continue
                if ans.answer == "not_sure":
                    counts.not_sure += 1
                    extra = f"review: {ans.note.strip()}" if ans.note and ans.note.strip() else ""
                    notes = "\n".join(x for x in (o.notes, extra) if x) or None
                    o = o.model_copy(update={"uncertain": True, "notes": notes})
                else:
                    counts.agree += 1
                out.occurrences.append(o)
                out.evidence_links.extend(it.evidence)
        out.batches.append(counts)
    kept = {o.occurrence_id for o in out.occurrences}
    seen_p: set[tuple[str, str]] = set()
    for it in items.values():
        for p in it.premises:
            k = (p.recommendation_id, p.claim_id)
            if k not in seen_p and p.recommendation_id in kept and p.claim_id in kept:
                seen_p.add(k)
                out.premise_links.append(p)
    out.redraft += _group_redrafts(data_dir, set_id, handled)
    out.occurrences.sort(key=lambda o: o.occurrence_id)
    out.evidence_links.sort(key=lambda e: (e.occurrence_id, json.dumps(e.model_dump(mode="json"))))
    out.premise_links.sort(key=lambda p: (p.recommendation_id, p.claim_id))
    return out


def _group_redrafts(data_dir: Path, set_id: str, handled: set[str]) -> list[RedraftEntry]:
    """Pass 2 answers of Change (FR-24), for Claude Code to redraft the groups."""
    from evidence_mapper.annotate import groups as groups_mod

    out = []
    rf = groups_mod.load_review(data_dir, set_id)
    for e in rf.entries if rf else []:
        if e.decision == "changed":
            key = f"g:{e.group_id}:{_short(e.reason or '')}"
            if key not in handled:
                out.append(
                    RedraftEntry(key=key, kind="group", group_id=e.group_id, note=e.reason or "")
                )
    ff = groups_mod.load_flags(data_dir, set_id)
    for p in ff.pairs if ff else []:
        if p.decision == "changed":
            key = f"f:{p.a}:{p.b}:{_short(p.reason or '')}"
            if key not in handled:
                out.append(
                    RedraftEntry(
                        key=key, kind="flag-pair", group_id=f"{p.a}|{p.b}", note=p.reason or ""
                    )
                )
    return out


def write_reviewed(data_dir: Path, set_id: str, outcome: Outcome) -> list[Path]:
    files = {
        "occurrences": ls_import.jsonl(list(outcome.occurrences)),
        "evidence_links": ls_import.jsonl(list(outcome.evidence_links)),
        "premise_links": ls_import.jsonl(list(outcome.premise_links)),
    }
    paths = []
    for kind, content in files.items():
        p = reviewed_path(data_dir, set_id, kind)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        paths.append(p)
    paths.append(
        _write_json(
            redraft_path(data_dir, set_id),
            {"set_id": set_id, "entries": [e.model_dump(mode="json") for e in outcome.redraft]},
        )
    )
    return paths


# FR-22: adopt the reviewed set


def adopt_reviewed(data_dir: Path, set_id: str, task_ids: list[str]) -> list[Path]:
    """Make the reviewed set the reference. Refuses: imports from anyone but `claude-draft`;
    a built task with no draft; any item unreviewed or answered against an older draft; an
    existing groups file (pass 2 has started)."""
    from evidence_mapper.annotate.groups import groups_path  # import cycle

    require_holdout(set_id, "adopt")
    names = adj_mod.pass1_annotators(data_dir, set_id)
    if names != [DRAFT_ANNOTATOR]:
        found = ", ".join(names) or "none"
        raise AnnotateError(
            f"Adopt --reviewed needs pass 1 imports from {DRAFT_ANNOTATOR} only; "
            f"set {set_id} has: {found} (retire the others with `annotate retire-import`)"
        )
    if groups_path(data_dir, set_id).exists():
        raise AnnotateError(f"Pass 2 has started for {set_id}: the reference set is fixed")
    entry = ls_import.load_import_manifest(data_dir, set_id).imports[f"{DRAFT_ANNOTATOR}.pass1"]
    imported = {str(t.get("comment_id")) for t in entry.timing}
    missing = [cid for cid in task_ids if cid not in imported]
    if missing:
        raise AnnotateError(
            f"{len(missing)} built tasks have no draft (first: {missing[0]}): "
            "draft and import first"
        )
    before = adj_mod.raw_hashes(data_dir, set_id, [DRAFT_ANNOTATOR])
    outcome = apply_review(data_dir, set_id)
    if outcome.unreviewed:
        raise AnnotateError(
            f"{len(outcome.unreviewed)} items aren't reviewed (first: {outcome.unreviewed[0]}): "
            "run `annotate review` for their batch"
        )
    mark = {"annotator": adj_mod.REFERENCE}
    files = {
        "occurrences": ls_import.jsonl([o.model_copy(update=mark) for o in outcome.occurrences]),
        "evidence_links": ls_import.jsonl(
            [e.model_copy(update=mark) for e in outcome.evidence_links]
        ),
        "premise_links": ls_import.jsonl(
            [p.model_copy(update=mark) for p in outcome.premise_links]
        ),
    }
    paths = []
    for kind, content in files.items():
        p = adj_mod.adjudicated_path(data_dir, set_id, kind)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        paths.append(p)
    manifest = tasks_mod.load_task_manifest(data_dir, set_id)
    reviews = {
        str(b.batch): review_sha256(data_dir, set_id, b.batch) for b in manifest.batches or []
    }
    summary = {
        "set_id": set_id,
        "annotator": DRAFT_ANNOTATOR,
        "source": "reviewed",
        "raw_sha256": before,
        "review_sha256": reviews,
        "reference_sha256": {
            p.name: sha256_bytes(files[k].encode("utf-8"))
            for k, p in zip(files, paths, strict=True)
        },
        "tasks": len(task_ids),
        "occurrences": len(outcome.occurrences),
        "claims": sum(o.kind == Kind.claim for o in outcome.occurrences),
        "recommendations": sum(o.kind == Kind.recommendation for o in outcome.occurrences),
        "evidence_links": len(outcome.evidence_links),
        "premise_links": len(outcome.premise_links),
        "flagged": sum(o.flagged for o in outcome.occurrences),
        "review": {
            k: sum(getattr(b, k) for b in outcome.batches)
            for k in ("drafted", "agree", "disagree", "not_sure", "missed_notes")
        },
    }
    sp = adj_mod.adoption_path(data_dir, set_id)
    sp.parent.mkdir(parents=True, exist_ok=True)
    sp.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return [*paths, sp]


def reviews_current(data_dir: Path, set_id: str, summary: dict[str, Any]) -> bool:
    """For a reviewed adoption: the review files are as they were when adopted."""
    for batch, sha in summary.get("review_sha256", {}).items():
        if review_sha256(data_dir, set_id, int(batch)) != sha:
            return False
    return True


# The page (FR-20, FR-24)

PAGE_CSP = (
    "default-src 'none'; script-src 'nonce-{n}'; style-src 'nonce-{n}'; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)

STYLE = """
body{font:16px/1.5 system-ui,sans-serif;margin:0;color:#222;background:#fafafa}
header{position:sticky;top:0;background:#fff;border-bottom:1px solid #ccc;padding:.6em 1em;
 display:flex;gap:1em;align-items:center;z-index:2}
header .grow{flex:1}
main{display:flex;gap:1.5em;padding:1em}
.text{flex:1.2;white-space:pre-wrap;background:#fff;border:1px solid #ddd;padding:1em;
 max-height:85vh;overflow:auto}
.cards{flex:1;max-height:85vh;overflow:auto}
.hl-claim{background:#cfe0f5;cursor:pointer}.hl-recommendation{background:#fbd9b5;cursor:pointer}
.hl-evidence{text-decoration:underline 3px #59a14f}
.hl-claim.hl-recommendation{background:#e6d0e6}
.card{background:#fff;border:2px solid #ddd;border-radius:6px;padding:.8em;margin-bottom:1em}
.card.agree{border-color:#2e7d32}.card.disagree{border-color:#c62828}
.card.not_sure{border-color:#f9a825}.card.flash{box-shadow:0 0 0 4px #90caf9}
.kind{font-weight:700;text-transform:uppercase;font-size:.8em;letter-spacing:.05em}
.quote{background:#f3f3f3;border-left:4px solid #999;padding:.4em .6em;margin:.4em 0;
 white-space:pre-wrap}
.statement{font-size:1.05em;margin:.4em 0}
dl{display:grid;grid-template-columns:max-content 1fr;gap:.1em .8em;margin:.4em 0;font-size:.9em}
dt{color:#666}dd{margin:0}
button{font-size:1em;padding:.4em .9em;margin:.2em .3em .2em 0;border-radius:4px;
 border:1px solid #888;background:#fff;cursor:pointer}
button.on{color:#fff}button.on[data-answer=agree],button.on[data-decision=kept]{background:#2e7d32}
button.on[data-answer=disagree],button.on[data-decision=changed]{background:#c62828}
button.on[data-answer=not_sure]{background:#f9a825}
textarea{width:100%;box-sizing:border-box;font:inherit;min-height:2.5em}
.status{color:#666;font-size:.9em}.err{color:#c62828}
.endbox{background:#fff;border:2px dashed #999;border-radius:6px;padding:.8em}
.help{margin:.6em 1em}.cid{margin:0 1em}
"""

SCRIPT = """
(function(){
const state=JSON.parse(document.getElementById('state').textContent);
const sections=[...document.querySelectorAll('section[data-unit]')];
let cur=0;
function show(i){cur=Math.max(0,Math.min(sections.length-1,i));
 sections.forEach((s,j)=>{s.hidden=j!==cur;});
 document.getElementById('where').textContent=
  (sections.length?(cur+1)+' of '+sections.length:'nothing to review');}
document.getElementById('prev').addEventListener('click',()=>show(cur-1));
document.getElementById('next').addEventListener('click',()=>show(cur+1));
function post(path,body){return fetch(path,{method:'POST',headers:{'Content-Type':
 'application/json','X-Review-Token':state.token},body:JSON.stringify(body)})
 .then(r=>r.json().then(j=>{if(!r.ok)throw new Error(j.error||'not saved');return j;}));}
function progress(j){if(j&&j.total!==undefined)document.getElementById('progress')
 .textContent=j.answered+' of '+j.total+' answered';}
function mark(card,attr,val){card.classList.remove('agree','disagree','not_sure');
 if(attr==='answer')card.classList.add(val);
 else card.classList.add(val==='kept'?'agree':'disagree');
 card.querySelectorAll('button['+'data-'+attr+']').forEach(b=>
  b.classList.toggle('on',b.dataset[attr]===val));}
document.querySelectorAll('.card').forEach(card=>{
 const st=card.querySelector('.status');const note=card.querySelector('textarea');
 function send(attr,val){st.textContent='saving…';st.classList.remove('err');
  const body={id:card.dataset.id,note:note.value};body[attr]=val;
  post(card.dataset.route,body).then(j=>{mark(card,attr,val);card.dataset.val=val;
   st.textContent='saved';progress(j);}).catch(e=>{st.textContent=e.message;st.classList.add('err');});}
 card.querySelectorAll('button[data-answer]').forEach(b=>b.addEventListener('click',
  ()=>send('answer',b.dataset.answer)));
 card.querySelectorAll('button[data-decision]').forEach(b=>b.addEventListener('click',
  ()=>send('decision',b.dataset.decision)));
 note.addEventListener('change',()=>{if(card.dataset.val)
  send(card.dataset.route==='/answer'?'answer':'decision',card.dataset.val);});
 if(card.dataset.val)mark(card,card.dataset.route==='/answer'?'answer':'decision',card.dataset.val);
});
document.querySelectorAll('[data-items]').forEach(el=>el.addEventListener('click',()=>{
 const id=el.dataset.items.split(' ')[0];const card=document.getElementById('card-'+id);
 if(card){card.scrollIntoView({behavior:'smooth',block:'center'});card.classList.add('flash');
  setTimeout(()=>card.classList.remove('flash'),900);}}));
document.querySelectorAll('.endbox').forEach(box=>{
 const st=box.querySelector('.status');
 function save(){st.textContent='saving…';post('/comment',{comment_id:box.dataset.cid,
  missed:box.querySelector('textarea').value,done:box.querySelector('input').checked})
  .then(j=>{st.textContent='saved';progress(j);}).catch(e=>{st.textContent=e.message;
  st.classList.add('err');});}
 box.querySelector('button').addEventListener('click',save);
 box.querySelector('input').addEventListener('change',save);});
show(0);progress(state.progress);
})();
"""


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _task_ranges(record: tasks_mod.TaskRecord, span: list[Locator]) -> list[tuple[int, int]]:
    out = []
    for loc in span:
        for s in record.segments:
            if (s.doc_id, s.page) == (loc.doc_id, loc.page):
                out.append((s.task_start + loc.start, s.task_start + loc.end))
    return out


def _highlight(text: str, marks: list[tuple[int, int, str, str]]) -> str:
    """Escaped text with highlight spans. `marks` are (start, end, css class, item ID);
    overlapping marks nest by splitting the text at every boundary."""
    cuts = sorted({0, len(text), *(m[0] for m in marks), *(m[1] for m in marks)})
    parts = []
    for a, b in zip(cuts, cuts[1:], strict=False):
        on = [m for m in marks if m[0] <= a and b <= m[1]]
        piece = _e(text[a:b])
        if on:
            classes = " ".join(sorted({m[2] for m in on}))
            items = " ".join(dict.fromkeys(m[3] for m in on if m[3]))
            parts.append(f'<span class="{classes}" data-items="{_e(items)}">{piece}</span>')
        else:
            parts.append(piece)
    return "".join(parts)


def _slice(text: str, ranges: list[tuple[int, int]]) -> str:
    return " … ".join(text[a:b] for a, b in ranges)


def _fields(o: Occurrence) -> str:
    rows = [
        ("Issue", o.issue_primary + (f" (also {o.issue_secondary})" if o.issue_secondary else ""))
    ]
    rows.append(("Evidence", o.evidence_status.value.replace("_", " ").lower()))
    for f in ScopeField:
        v = o.scope[f]
        if v.status != ScopeStatus.unknown:
            rows.append((f.value.replace("_", " "), f"{v.value or ''} ({v.status.value})"))
    for name, v in (("action", o.action), ("target", o.target), ("actor", o.actor)):
        if v is not None:
            rows.append((name, f"{v.value or '—'} ({v.status.value})"))
    if o.uncertain:
        rows.append(("Drafter", "unsure"))
    if o.notes:
        rows.append(("Drafter's note", o.notes))
    return "<dl>" + "".join(f"<dt>{_e(k)}</dt><dd>{_e(v)}</dd>" for k, v in rows) + "</dl>"


def _page(
    title: str,
    token: str,
    nonce: str,
    sections: list[str],
    progress: dict[str, int],
    help_html: str,
) -> str:
    state = json.dumps({"token": token, "progress": progress}).replace("<", "\\u003c")
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{_e(title)}</title><style nonce='{nonce}'>{STYLE}</style></head><body>"
        f"<header><strong>{_e(title)}</strong><span id='progress'></span>"
        "<span class='grow'></span><button id='prev'>← Previous</button>"
        "<span id='where'></span><button id='next'>Next →</button></header>"
        f"<p class='help'>{help_html}</p>"
        + "".join(sections)
        + f"<script type='application/json' id='state' nonce='{nonce}'>{state}</script>"
        f"<script nonce='{nonce}'>{SCRIPT}</script></body></html>"
    )


def render_batch_page(
    data_dir: Path, set_id: str, batch: int, token: str, nonce: str
) -> tuple[str, dict[str, str], list[str]]:
    """The pass 1 page for one batch. Returns the HTML, the item hashes by ID, and the
    batch's comment IDs. The passage comes before the draft on every card (ADR 0024)."""
    manifest = tasks_mod.load_task_manifest(data_dir, set_id)
    b = next((x for x in manifest.batches or [] if x.batch == batch), None)
    if b is None:
        raise AnnotateError(f"Set {set_id} has no batch {batch}")
    texts = task_texts(data_dir, set_id)
    items = draft_items(data_dir, set_id)
    review = load_review(data_dir, set_id, batch)
    hashes: dict[str, str] = {}
    sections = []
    for cid in b.comment_ids:
        record = manifest.task(cid)
        text = texts[cid]
        mine = [it for it in items.values() if it.occurrence.comment_id == cid]
        mine.sort(key=lambda it: (_task_ranges(record, it.occurrence.spans) or [(0, 0)])[0])
        marks: list[tuple[int, int, str, str]] = []
        cards = []
        for it in mine:
            o = it.occurrence
            oid = o.occurrence_id
            hashes[oid] = it.sha256
            rng = _task_ranges(record, o.spans)
            marks += [(a, z, f"hl-{o.kind.value}", oid) for a, z in rng]
            ev_html = ""
            for e in it.evidence:
                er = _task_ranges(record, e.locator or [])
                marks += [(a, z, "hl-evidence", oid) for a, z in er]
                where = _slice(text, er) if er else (e.citation_text or "")
                ev_html += (
                    f"<div class='quote'>{_e(where)}</div><div class='status'>evidence: "
                    f"{_e(e.source_type.value.replace('_', ' '))}, "
                    f"{'in the submission' if e.included else 'not included'}, "
                    f"{_e(e.link_basis.value)} link</div>"
                )
            for rs in o.restatement_spans:
                rr = _task_ranges(record, rs)
                marks += [(a, z, f"hl-{o.kind.value}", oid) for a, z in rr]
                ev_html += (
                    "<div class='status'>also said:</div>"
                    f"<div class='quote'>{_e(_slice(text, rr))}</div>"
                )
            ans = review.items.get(oid)
            val = ans.answer if ans is not None and ans.item_sha256 == it.sha256 else ""
            note = ans.note if ans is not None and ans.item_sha256 == it.sha256 else ""
            cards.append(
                f"<div class='card' id='card-{_e(oid)}' data-id='{_e(oid)}' data-route='/answer' "
                f"data-val='{_e(val)}'><div class='kind'>{_e(o.kind.value)}</div>"
                f"<div class='quote'>{_e(_slice(text, rng))}</div>"
                f"<div class='statement'>{_e(o.normalized_statement)}</div>{_fields(o)}"
                f"{ev_html}<div><button data-answer='agree'>Agree</button>"
                "<button data-answer='disagree'>Disagree</button>"
                "<button data-answer='not_sure'>Not sure</button></div>"
                "<textarea placeholder='Note (optional): what is wrong, or why unsure'>"
                f"{_e(note or '')}</textarea>"
                "<div class='status'></div></div>"
            )
        cr = review.comments.get(cid, CommentReview())
        cards.append(
            f"<div class='endbox' data-cid='{_e(cid)}'>"
            "<strong>Anything missed in this comment?</strong>"
            "<textarea placeholder='Describe what was missed (optional)'>"
            f"{_e(cr.missed or '')}</textarea>"
            f"<button>Save</button> <label><input type='checkbox'{' checked' if cr.done else ''}> "
            "Done with this comment</label><div class='status'></div></div>"
        )
        if not mine:
            cards.insert(0, "<p>No items were drafted for this comment.</p>")
        sections.append(
            f"<section data-unit='{_e(cid)}' hidden><h2 class='cid'>{_e(cid)}</h2><main>"
            f"<div class='text'>{_highlight(text, marks)}</div>"
            f"<div class='cards'>{''.join(cards)}</div></main></section>"
        )
    answered = sum(1 for oid, a in review.items.items() if hashes.get(oid) == a.item_sha256)
    page = _page(
        f"Holdout review, batch {batch}",
        token,
        nonce,
        sections,
        {"answered": answered, "total": len(hashes)},
        "Read the highlighted passage, then the draft under it. Agree if it is right, "
        "Disagree if not (a note saying what is wrong gets it redrafted), Not sure if you "
        "can't tell. Every click is saved. Blue: claims; orange: recommendations; "
        "underlined: evidence.",
    )
    return page, hashes, list(b.comment_ids)


def render_groups_page(
    data_dir: Path, set_id: str, token: str, nonce: str
) -> tuple[str, list[str], int]:
    """The pass 2 page (FR-24): each multi-member group and each flagged pair, with Keep or
    Change and a reason. Returns the HTML, the multi-member group IDs and the pair count."""
    from evidence_mapper.annotate import groups as groups_mod

    occurrences = {
        o.occurrence_id: o for o in adj_mod.load_adjudicated_occurrences(data_dir, set_id)
    }
    gf = groups_mod.load_groups(data_dir, set_id)
    ff = groups_mod.load_flags(data_dir, set_id)
    rf = groups_mod.load_review(data_dir, set_id)
    if gf is None or ff is None or rf is None:
        raise AnnotateError("No groups, flags or review file: run `annotate groups` first")
    manifest = tasks_mod.load_task_manifest(data_dir, set_id)
    texts = task_texts(data_dir, set_id)
    members = {str(g.group_id): g.members for g in gf.groups}
    decided = {e.group_id: e for e in rf.entries}

    def member_html(oid: str) -> str:
        o = occurrences[oid]
        rng = _task_ranges(manifest.task(o.comment_id), o.spans)
        return (
            f"<div class='status'>{_e(o.comment_id)} · {_e(o.kind.value)}</div>"
            f"<div class='quote'>{_e(_slice(texts[o.comment_id], rng))}</div>"
            f"<div class='statement'>{_e(o.normalized_statement)}</div>"
        )

    def card(cid: str, route: str, heading: str, body: str, val: str, reason: str) -> str:
        return (
            f"<div class='card' id='card-{_e(cid)}' data-id='{_e(cid)}' data-route='{route}' "
            f"data-val='{_e(val)}'><div class='kind'>{_e(heading)}</div>{body}"
            "<div><button data-decision='kept'>Keep</button>"
            "<button data-decision='changed'>Change</button></div>"
            f"<textarea placeholder='Why? (a few words; needed)'>{_e(reason)}</textarea>"
            "<div class='status'></div></div>"
        )

    sections = []
    multi = groups_mod.multi_member(gf)
    for gid in multi:
        e = decided.get(gid)
        body = "".join(member_html(m) for m in members[gid])
        sections.append(
            f"<section data-unit='{_e(gid)}' hidden><main><div class='cards'>"
            + card(
                gid,
                "/group",
                "These say the same thing",
                body,
                (e.decision or "") if e else "",
                (e.reason or "") if e else "",
            )
            + "</div></main></section>"
        )
    for n, p in enumerate(ff.pairs):
        body = "<p><strong>One side</strong></p>" + "".join(
            member_html(m) for m in members.get(p.a, [])
        )
        body += "<p><strong>Other side</strong></p>" + "".join(
            member_html(m) for m in members.get(p.b, [])
        )
        sections.append(
            f"<section data-unit='pair-{n}' hidden><main><div class='cards'>"
            + card(str(n), "/pair", "Flagged as related", body, p.decision or "", p.reason or "")
            + "</div></main></section>"
        )
    total = len(multi) + len(ff.pairs)
    answered = sum(1 for g in multi if decided.get(g) and decided[g].decision) + sum(
        1 for p in ff.pairs if p.decision
    )
    page = _page(
        "Holdout review, pass 2 groups",
        token,
        nonce,
        sections,
        {"answered": answered, "total": total},
        "Keep a group if every item in it says the same thing; Change it if not, saying why. "
        "For a flagged pair, Keep if the two sides really relate. Every click is saved.",
    )
    return page, multi, len(ff.pairs)


Route = Callable[[dict[str, Any]], dict[str, Any]]


class ReviewServer:
    """A local server for one review page. `routes` map POST paths to handlers that take the
    JSON body and return a JSON reply; a handler raises AnnotateError to refuse."""

    def __init__(
        self, render: Callable[[str, str], str], routes: dict[str, Route], port: int = 0
    ) -> None:
        self.token = secrets.token_urlsafe(32)
        self.render = render
        self.routes = routes
        self.lock = threading.Lock()
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return  # no request lines (they hold the token) and no text

            def _send(
                self, code: int, body: bytes, ctype: str, headers: dict[str, str] | None = None
            ) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _json(self, code: int, data: dict[str, Any]) -> None:
                self._send(code, json.dumps(data).encode(), "application/json")

            def _host_ok(self) -> bool:
                port = self.server.server_address[1]
                return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

            def do_GET(self) -> None:  # noqa: N802
                url = urlparse(self.path)
                token = parse_qs(url.query).get("t", [""])[0]
                if (
                    not self._host_ok()
                    or url.path != "/"
                    or not secrets.compare_digest(token, server.token)
                ):
                    self._send(403, b"Forbidden", "text/plain")
                    return
                nonce = secrets.token_urlsafe(16)
                with server.lock:
                    page = server.render(server.token, nonce)
                self._send(
                    200,
                    page.encode("utf-8"),
                    "text/html; charset=utf-8",
                    {"Content-Security-Policy": PAGE_CSP.format(n=nonce)},
                )

            def do_POST(self) -> None:  # noqa: N802
                token = self.headers.get("X-Review-Token", "")
                route = server.routes.get(urlparse(self.path).path)
                if not self._host_ok() or not secrets.compare_digest(token, server.token):
                    self._json(403, {"error": "forbidden"})
                    return
                if route is None:
                    self._json(404, {"error": "no such route"})
                    return
                length = int(self.headers.get("Content-Length") or 0)
                if length > MAX_BODY or "application/json" not in self.headers.get(
                    "Content-Type", ""
                ):
                    self._json(400, {"error": "bad request"})
                    return
                try:
                    body = json.loads(self.rfile.read(length) or b"{}")
                    if not isinstance(body, dict):
                        raise ValueError
                except ValueError:
                    self._json(400, {"error": "bad request"})
                    return
                try:
                    with server.lock:
                        reply = route(body)
                except AnnotateError as err:
                    self._json(400, {"error": str(err)})
                    return
                self._json(200, reply)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)

    @property
    def url(self) -> str:
        host, port = self.httpd.server_address[:2]
        return f"http://{host}:{port}/?t={self.token}"


def batch_server(data_dir: Path, set_id: str, batch: int, port: int = 0) -> ReviewServer:
    """The pass 1 review server for one batch (FR-20). Hashes come from the draft as it was
    when the page was last loaded, never from the browser."""
    require_holdout(set_id, "review")
    state: dict[str, Any] = {}

    def render(token: str, nonce: str) -> str:
        page, hashes, cids = render_batch_page(data_dir, set_id, batch, token, nonce)
        state["hashes"], state["cids"] = hashes, cids
        return page

    render("", "")  # validates the batch and fills the state before the first request

    def progress(review: BatchReview) -> dict[str, Any]:
        hashes = state["hashes"]
        n = sum(1 for oid, a in review.items.items() if hashes.get(oid) == a.item_sha256)
        return {"answered": n, "total": len(hashes)}

    def answer(body: dict[str, Any]) -> dict[str, Any]:
        oid, ans, note = body.get("id"), body.get("answer"), body.get("note")
        if oid not in state["hashes"]:
            raise AnnotateError("unknown item")
        if ans not in ANSWERS:
            raise AnnotateError("answer must be agree, disagree or not_sure")
        review = load_review(data_dir, set_id, batch)
        review.items[str(oid)] = ItemAnswer(
            answer=ans,
            note=(str(note).strip() or None) if note else None,
            item_sha256=state["hashes"][oid],
            answered_at=_now(),
        )
        write_review(data_dir, review)
        return progress(review)

    def comment(body: dict[str, Any]) -> dict[str, Any]:
        cid = body.get("comment_id")
        if cid not in state["cids"]:
            raise AnnotateError("unknown comment")
        missed = body.get("missed")
        review = load_review(data_dir, set_id, batch)
        review.comments[str(cid)] = CommentReview(
            missed=(str(missed).strip() or None) if missed else None,
            done=bool(body.get("done")),
            updated_at=_now(),
        )
        write_review(data_dir, review)
        return progress(review)

    return ReviewServer(render, {"/answer": answer, "/comment": comment}, port)


def groups_server(data_dir: Path, set_id: str, port: int = 0) -> ReviewServer:
    """The pass 2 review server (FR-24). Writes the groups-review file and the flag pairs'
    decisions, the files `groups-review` checks (FR-17)."""
    from evidence_mapper.annotate import groups as groups_mod

    require_holdout(set_id, "review")
    state: dict[str, Any] = {}

    def render(token: str, nonce: str) -> str:
        page, multi, pairs = render_groups_page(data_dir, set_id, token, nonce)
        state["multi"], state["pairs"] = multi, pairs
        return page

    render("", "")

    def decision(body: dict[str, Any]) -> tuple[str, str]:
        d, reason = body.get("decision"), str(body.get("note") or "").strip()
        if d not in ("kept", "changed"):
            raise AnnotateError("decision must be kept or changed")
        if not reason:
            raise AnnotateError("say why in the box first")
        return str(d), reason

    def progress() -> dict[str, Any]:
        rf = groups_mod.load_review(data_dir, set_id)
        ff = groups_mod.load_flags(data_dir, set_id)
        n = sum(
            1 for e in (rf.entries if rf else []) if e.decision and e.group_id in state["multi"]
        )
        n += sum(1 for p in (ff.pairs if ff else []) if p.decision)
        return {"answered": n, "total": len(state["multi"]) + state["pairs"]}

    def group(body: dict[str, Any]) -> dict[str, Any]:
        gid = body.get("id")
        if gid not in state["multi"]:
            raise AnnotateError("unknown group")
        d, reason = decision(body)
        rf = groups_mod.load_review(data_dir, set_id)
        if rf is None:
            raise AnnotateError("No review file: run `annotate groups` first")
        entries = [
            e.model_copy(update={"decision": d, "reason": reason}) if e.group_id == gid else e
            for e in rf.entries
        ]
        groups_mod.write_review(data_dir, rf.model_copy(update={"entries": entries}))
        return progress()

    def pair(body: dict[str, Any]) -> dict[str, Any]:
        try:
            n = int(body.get("id", -1))
        except (TypeError, ValueError):
            raise AnnotateError("unknown pair") from None
        ff = groups_mod.load_flags(data_dir, set_id)
        if ff is None or not 0 <= n < len(ff.pairs):
            raise AnnotateError("unknown pair")
        d, reason = decision(body)
        pairs = list(ff.pairs)
        pairs[n] = pairs[n].model_copy(update={"decision": d, "reason": reason})
        groups_mod.write_flags(data_dir, ff.model_copy(update={"pairs": pairs}))
        return progress()

    return ReviewServer(render, {"/group": group, "/pair": pair}, port)
