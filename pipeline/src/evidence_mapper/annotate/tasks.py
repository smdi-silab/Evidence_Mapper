"""Label Studio tasks from the frozen normalized text (spec 006, FR-1; AC-1 to AC-3).

Task text: one block per page, in clustering-text order (spec 005): the body, then each
attachment by `n`, page by page. A block is a header line, `[Comment body]` or
`[Attachment n, page p]`, a newline and the page text exactly as frozen. Blocks are separated
by a blank line. Normalized text has no newlines (normalization v1), and segments are defined
by offsets, never by searching for newlines.

- Pages without a text layer aren't in pages.jsonl and so are absent.
- Attachments with a `sections` entry in the split manifest contribute only the registered
  pages (DS-03).
- Only development representatives are accepted. Every refusal is found before any file is
  written, and pages are read only for accepted comments (AM-06).
- Holdout (FR-12, FR-13): the `holdout` set is built in batches of the next marked holdout
  clusters in split order, from their representatives; no comment can be chosen. The first
  batch needs rubric v1.1 and issue list v1 and locks their hashes; every later batch checks
  them. A batch may not pass the recorded stop (holdout log, FR-15) or the last marked cluster.

The committed task manifest holds IDs, hashes and offsets only. The Label Studio task file
holds the text and goes to the gitignored data/work/.
"""

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, SerializerFunctionWrapHandler, model_serializer

from evidence_mapper import __version__
from evidence_mapper.annotate.inputs import (
    AnnotateError,
    IssueList,
    RubricInfo,
    is_holdout,
    manifests_dir,
    work_dir,
)
from evidence_mapper.split.lookup import NotInSplit, SplitIndex
from evidence_mapper.split.manifest import ClusterRecord
from evidence_mapper.split.text import Freeze, FreezeComment, sha256_text

BODY_HEADER = "[Comment body]"
BLOCK_SEPARATOR = "\n\n"
CHARS_PER_PAGE = 2900  # page-equivalent (experiment design §4)
# Holdout annotation uses these (experiment design v1 §4 step 6, §10; rubric v1.1 header).
HOLDOUT_RUBRIC_VERSION = "v1.1"
HOLDOUT_ISSUE_LIST_VERSION = "v1"

_ITEM_ID = re.compile(r'"item_id":\s*"([^"]+)"')


def attachment_header(n: int, page: int) -> str:
    return f"[Attachment {n}, page {page}]"


class Segment(BaseModel):
    """One page's text inside the task text: task offsets [task_start, task_end)."""

    doc_id: str
    page: int
    task_start: int
    task_end: int

    @property
    def length(self) -> int:
        return self.task_end - self.task_start


class TaskRecord(BaseModel):
    comment_id: str
    cluster_id: str
    text_sha256: str
    text_length: int
    page_chars: int
    segments: list[Segment]


class Batch(BaseModel):
    """One holdout batch (FR-12): the clusters it covers, by split order."""

    batch: int
    created_at: str
    first_order: int
    last_order: int
    comment_ids: list[str]
    withdrawn_at: str | None = None  # FR-26: built past an early stop, never annotated

    @model_serializer(mode="wrap")
    def _omit_withdrawn(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("withdrawn_at") is None:
            data.pop("withdrawn_at", None)  # earlier manifests keep their bytes
        return data


class TaskManifest(BaseModel):
    set_id: str
    split_id: str
    freeze_id: str
    freeze_manifest_sha256: str
    rubric_version: str
    rubric_sha256: str
    issue_list_version: str
    issue_list_sha256: str
    tool_version: str
    chars_per_page: int = CHARS_PER_PAGE
    tasks: list[TaskRecord]
    batches: list[Batch] | None = None  # holdout sets only; absent from dev manifests

    @model_serializer(mode="wrap")
    def _omit_batches(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("batches") is None:
            data.pop("batches", None)
        return data

    def task(self, comment_id: str) -> TaskRecord:
        for t in self.tasks:
            if t.comment_id == comment_id:
                return t
        raise AnnotateError(f"{comment_id} is not a task in set {self.set_id}")


class BuiltTask(BaseModel):
    record: TaskRecord
    text: str


def refusals(index: SplitIndex, comment_ids: list[str]) -> list[str]:
    """Why each refused comment can't be a task (AC-2). Empty when all are accepted."""
    out = []
    for cid in comment_ids:
        try:
            a = index.assignment(cid)
        except NotInSplit:
            out.append(f"{cid}: not in split {index.split_id}")
            continue
        if a.side != "dev":
            out.append(f"{cid}: on the holdout side (dev comments only)")
        elif a.representative != cid:
            out.append(f"{cid}: not its cluster's representative (that is {a.representative})")
    if len(set(comment_ids)) != len(comment_ids):
        out.append("a comment ID is given twice")
    return out


def _page_rows(freeze: Freeze, item_ids: set[str]) -> list[dict[str, object]]:
    """pages.jsonl rows for the given items only. Other rows are skipped unparsed."""
    path = freeze.extracted_dir / "pages.jsonl"
    if not path.is_file():
        raise AnnotateError(f"No extracted pages at {path}")
    rows = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            m = _ITEM_ID.search(line[:400])
            if m and m.group(1) in item_ids:
                rows.append(json.loads(line))
    return rows


def _allowed_pages(cluster: ClusterRecord, attachment_id: str) -> set[int] | None:
    """Registered pages for a long attachment, or None when the whole attachment counts."""
    sec = cluster.sections.get(attachment_id)
    if sec is None:
        return None
    if sec.excluded or not sec.pages:
        return set()
    return {p for lo, hi in sec.pages for p in range(lo, hi + 1)}


def build_task(
    comment: FreezeComment, cluster: ClusterRecord, rows: list[dict[str, object]], long_pages: int
) -> BuiltTask:
    body = next((str(r["text"]) for r in rows if r["item_id"] == comment.comment_id), "")
    blocks: list[tuple[str, str, int, str]] = []  # (header, doc_id, page, text)
    if body:
        blocks.append((BODY_HEADER, comment.comment_id, 1, body))
    for att in comment.attachments:
        allowed = _allowed_pages(cluster, att.attachment_id)
        if allowed is None and (att.pages_total or 0) > long_pages:
            raise AnnotateError(
                f"{comment.comment_id}: attachment {att.attachment_id} has "
                f"{att.pages_total} pages but no registered sections in the split (DS-03)"
            )
        pages = sorted(
            (int(str(r["page"])), str(r["text"])) for r in rows if r["item_id"] == att.attachment_id
        )
        for page, text in pages:
            if text and (allowed is None or page in allowed):
                blocks.append((attachment_header(att.n, page), att.attachment_id, page, text))

    parts: list[str] = []
    segments: list[Segment] = []
    pos = 0
    for i, (header, doc_id, page, text) in enumerate(blocks):
        prefix = (BLOCK_SEPARATOR if i else "") + header + "\n"
        parts.append(prefix)
        pos += len(prefix)
        segments.append(Segment(doc_id=doc_id, page=page, task_start=pos, task_end=pos + len(text)))
        parts.append(text)
        pos += len(text)
    text = "".join(parts)
    return BuiltTask(
        record=TaskRecord(
            comment_id=comment.comment_id,
            cluster_id=cluster.cluster_id,
            text_sha256=sha256_text(text),
            text_length=len(text),
            page_chars=sum(s.length for s in segments),
            segments=segments,
        ),
        text=text,
    )


def _built(freeze: Freeze, index: SplitIndex, comment_ids: list[str]) -> list[BuiltTask]:
    clusters = {c.cluster_id: c for c in index.manifest.clusters}
    wanted: set[str] = set()
    for cid in comment_ids:
        wanted.add(cid)
        wanted.update(a.attachment_id for a in freeze.comments[cid].attachments)
    rows = _page_rows(freeze, wanted)
    long_pages = index.manifest.params.long_attachment_pages
    return [
        build_task(
            freeze.comments[cid], clusters[index.assignment(cid).cluster_id], rows, long_pages
        )
        for cid in comment_ids
    ]


def build_tasks(
    freeze: Freeze,
    index: SplitIndex,
    comment_ids: list[str],
    *,
    set_id: str,
    rubric: RubricInfo,
    issues: IssueList,
) -> tuple[TaskManifest, list[BuiltTask]]:
    if problems := refusals(index, comment_ids):
        raise AnnotateError("Refused: " + "; ".join(problems))
    if is_holdout(set_id):
        raise AnnotateError(f"{set_id} is the holdout set: build it with --holdout --next N")
    if index.manifest.freeze_id != freeze.freeze_id:
        raise AnnotateError(f"Split {index.split_id} is not over freeze {freeze.freeze_id}")
    built = _built(freeze, index, comment_ids)
    manifest = TaskManifest(
        set_id=set_id,
        split_id=index.split_id,
        freeze_id=freeze.freeze_id,
        freeze_manifest_sha256=freeze.manifest_sha256,
        rubric_version=rubric.version,
        rubric_sha256=rubric.sha256,
        issue_list_version=issues.version,
        issue_list_sha256=issues.sha256,
        tool_version=__version__,
        tasks=[b.record for b in built],
    )
    return manifest, built


def marked_holdout(index: SplitIndex) -> list[ClusterRecord]:
    """The holdout clusters marked for annotation, in split order (design v1 §3.2 step 5)."""
    return sorted(
        (c for c in index.manifest.clusters if c.side == "holdout" and c.annotate),
        key=lambda c: c.order,
    )


def build_holdout_batch(
    freeze: Freeze,
    index: SplitIndex,
    existing: TaskManifest | None,
    n: int,
    *,
    set_id: str,
    rubric: RubricInfo,
    issues: IssueList,
    stop_clusters: int | None,
    now: datetime | None = None,
) -> tuple[TaskManifest, list[BuiltTask], Batch]:
    """The next `n` marked holdout clusters after those already in the set (FR-12, FR-13).

    Refuses, naming the reason, before reading any page: a set that isn't the holdout, a
    rubric or issue list other than the holdout's (first batch) or changed since the first
    batch (later batches), a batch past the recorded stop or past the last marked cluster.
    """
    if not is_holdout(set_id):
        raise AnnotateError(f"{set_id} isn't the holdout set")
    if n < 1:
        raise AnnotateError("--next must be at least 1")
    if index.manifest.freeze_id != freeze.freeze_id:
        raise AnnotateError(f"Split {index.split_id} is not over freeze {freeze.freeze_id}")
    if existing is None:
        if rubric.version != HOLDOUT_RUBRIC_VERSION:
            raise AnnotateError(
                f"The holdout uses rubric {HOLDOUT_RUBRIC_VERSION}; the rubric file is "
                f"{rubric.version}"
            )
        if issues.version != HOLDOUT_ISSUE_LIST_VERSION:
            raise AnnotateError(
                f"The holdout uses issue list {HOLDOUT_ISSUE_LIST_VERSION}; got {issues.version}"
            )
    else:
        if existing.split_id != index.split_id:
            raise AnnotateError(f"Set {set_id} was built from split {existing.split_id}")
        if existing.freeze_manifest_sha256 != freeze.manifest_sha256:
            raise AnnotateError(f"Freeze {freeze.freeze_id} changed since the set was built")
        check_lock(existing, rubric, issues)
    marked = marked_holdout(index)
    built_count = len(existing.tasks) if existing else 0
    done = max((b.last_order for b in existing.batches or []), default=0) if existing else 0
    todo = [c for c in marked if c.order > done][:n]
    if len(todo) < n:
        raise AnnotateError(
            f"Only {len(todo)} marked holdout clusters remain after order {done}; "
            f"--next {n} would pass the last marked cluster"
        )
    if stop_clusters is not None and built_count + n > stop_clusters:
        raise AnnotateError(
            f"The recorded stop is {stop_clusters} clusters and {built_count} are built; "
            f"--next {n} would pass it"
        )
    comment_ids = [c.representative for c in todo]
    built = _built(freeze, index, comment_ids)
    batch = Batch(
        batch=len(existing.batches or []) + 1 if existing else 1,
        created_at=(now or datetime.now(UTC)).isoformat(timespec="seconds"),
        first_order=todo[0].order,
        last_order=todo[-1].order,
        comment_ids=comment_ids,
    )
    if existing is None:
        manifest = TaskManifest(
            set_id=set_id,
            split_id=index.split_id,
            freeze_id=freeze.freeze_id,
            freeze_manifest_sha256=freeze.manifest_sha256,
            rubric_version=rubric.version,
            rubric_sha256=rubric.sha256,
            issue_list_version=issues.version,
            issue_list_sha256=issues.sha256,
            tool_version=__version__,
            tasks=[b.record for b in built],
            batches=[batch],
        )
    else:
        manifest = existing.model_copy(
            update={
                "tasks": [*existing.tasks, *(b.record for b in built)],
                "batches": [*(existing.batches or []), batch],
            }
        )
    return manifest, built, batch


def check_lock(manifest: TaskManifest, rubric: RubricInfo, issues: IssueList) -> None:
    """The holdout's rubric and issue list are those of its first batch (FR-13)."""
    if rubric.sha256 != manifest.rubric_sha256:
        raise AnnotateError(
            f"The rubric (docs/annotation-rubric.md) changed since the first holdout batch of "
            f"{manifest.set_id}; the holdout keeps rubric {manifest.rubric_version}"
        )
    if issues.sha256 != manifest.issue_list_sha256 or issues.version != manifest.issue_list_version:
        raise AnnotateError(
            f"The issue list (issues.{issues.version}.json) differs from the one locked at the "
            f"first holdout batch of {manifest.set_id} ({manifest.issue_list_version})"
        )


def batch_file_path(data_dir: Path, set_id: str, batch: int) -> Path:
    return work_dir(data_dir, set_id) / f"pass1.batch-{batch}.tasks.json"


def write_holdout_batch(
    data_dir: Path, manifest: TaskManifest, built: list[BuiltTask], batch: Batch
) -> list[Path]:
    """Write the grown manifest and this batch's task file. Earlier tasks and batches must be
    unchanged in the manifest on disk."""
    mpath = manifest_path(data_dir, manifest.set_id)
    if mpath.is_file():
        old = TaskManifest.model_validate_json(mpath.read_text(encoding="utf-8"))
        k, b = len(old.tasks), len(old.batches or [])
        if old.tasks != manifest.tasks[:k] or (old.batches or []) != (manifest.batches or [])[:b]:
            raise AnnotateError(f"Set {manifest.set_id}: earlier batches would change")
    tpath = batch_file_path(data_dir, manifest.set_id, batch.batch)
    if tpath.exists():
        raise AnnotateError(f"Batch {batch.batch} task file already exists: {tpath}")
    mpath.parent.mkdir(parents=True, exist_ok=True)
    mpath.write_text(dump(manifest), encoding="utf-8")
    tpath.parent.mkdir(parents=True, exist_ok=True)
    ls_tasks = [{"data": {"comment_id": b.record.comment_id, "text": b.text}} for b in built]
    tpath.write_text(json.dumps(ls_tasks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return [mpath, tpath]


def manifest_path(data_dir: Path, set_id: str) -> Path:
    return manifests_dir(data_dir, set_id) / "tasks.json"


def task_file_path(data_dir: Path, set_id: str, pass_no: int) -> Path:
    return work_dir(data_dir, set_id) / f"pass{pass_no}.tasks.json"


def dump(model: BaseModel) -> str:
    """Stable JSON for committed files: a rerun on the same inputs is byte-identical."""
    return json.dumps(model.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"


def load_task_manifest_or_none(data_dir: Path, set_id: str) -> TaskManifest | None:
    path = manifest_path(data_dir, set_id)
    if not path.is_file():
        return None
    return TaskManifest.model_validate_json(path.read_text(encoding="utf-8"))


def load_task_manifest(
    data_dir: Path, set_id: str, *, include_withdrawn: bool = False
) -> TaskManifest:
    """The set's task manifest. Withdrawn holdout batches (FR-26) and their tasks are left
    out unless `include_withdrawn`: no command annotates, adopts, groups or times them."""
    path = manifest_path(data_dir, set_id)
    if not path.is_file():
        raise AnnotateError(f"No task manifest for set {set_id}: run `annotate tasks` first")
    manifest = TaskManifest.model_validate_json(path.read_text(encoding="utf-8"))
    return manifest if include_withdrawn else active(manifest)


def active(manifest: TaskManifest) -> TaskManifest:
    """The manifest without withdrawn batches and their tasks (FR-26)."""
    gone = {c for b in manifest.batches or [] if b.withdrawn_at for c in b.comment_ids}
    if not gone:
        return manifest
    return manifest.model_copy(
        update={
            "tasks": [t for t in manifest.tasks if t.comment_id not in gone],
            "batches": [b for b in manifest.batches or [] if not b.withdrawn_at],
        }
    )


def withdraw_batches_after(
    data_dir: Path, set_id: str, last_order: int, withdrawn_at: str
) -> list[int]:
    """Mark every batch that starts after `last_order` withdrawn (FR-26). Returns the batch
    numbers newly marked. Tasks, offsets and hashes are unchanged."""
    manifest = load_task_manifest(data_dir, set_id, include_withdrawn=True)
    marked = []
    batches = []
    for b in manifest.batches or []:
        if b.first_order > last_order and b.withdrawn_at is None:
            b = b.model_copy(update={"withdrawn_at": withdrawn_at})
            marked.append(b.batch)
        batches.append(b)
    if marked:
        manifest = manifest.model_copy(update={"batches": batches})
        manifest_path(data_dir, set_id).write_text(dump(manifest), encoding="utf-8")
    return marked


def write_tasks(data_dir: Path, manifest: TaskManifest, built: list[BuiltTask]) -> list[Path]:
    """Write the committed manifest and the local Label Studio task file.

    Refuses to replace a set built from different inputs: annotators may already hold its
    task file. Use a new set name instead.
    """
    mpath = manifest_path(data_dir, manifest.set_id)
    text = dump(manifest)
    if mpath.is_file() and mpath.read_text(encoding="utf-8") != text:
        raise AnnotateError(
            f"Set {manifest.set_id} already exists with different inputs; use a new set name"
        )
    mpath.parent.mkdir(parents=True, exist_ok=True)
    mpath.write_text(text, encoding="utf-8")
    tpath = task_file_path(data_dir, manifest.set_id, 1)
    tpath.parent.mkdir(parents=True, exist_ok=True)
    ls_tasks = [{"data": {"comment_id": b.record.comment_id, "text": b.text}} for b in built]
    tpath.write_text(json.dumps(ls_tasks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return [mpath, tpath]


def page_texts(freeze: Freeze, comment_id: str) -> dict[tuple[str, int], str]:
    """The frozen text of every page of one comment, by (doc_id, page). For import checks."""
    comment = freeze.comments[comment_id]
    wanted = {comment_id, *(a.attachment_id for a in comment.attachments)}
    return {
        (str(r["item_id"]), int(str(r["page"]))): str(r["text"]) for r in _page_rows(freeze, wanted)
    }
