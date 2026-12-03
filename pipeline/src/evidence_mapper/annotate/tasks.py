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

The committed task manifest holds IDs, hashes and offsets only. The Label Studio task file
holds the text and goes to the gitignored data/work/.
"""

import json
import re
from pathlib import Path

from pydantic import BaseModel

from evidence_mapper import __version__
from evidence_mapper.annotate.inputs import (
    AnnotateError,
    IssueList,
    RubricInfo,
    manifests_dir,
    work_dir,
)
from evidence_mapper.split.lookup import NotInSplit, SplitIndex
from evidence_mapper.split.manifest import ClusterRecord
from evidence_mapper.split.text import Freeze, FreezeComment, sha256_text

BODY_HEADER = "[Comment body]"
BLOCK_SEPARATOR = "\n\n"
CHARS_PER_PAGE = 2900  # page-equivalent (experiment design §4)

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
    if index.manifest.freeze_id != freeze.freeze_id:
        raise AnnotateError(f"Split {index.split_id} is not over freeze {freeze.freeze_id}")
    clusters = {c.cluster_id: c for c in index.manifest.clusters}
    wanted: set[str] = set()
    for cid in comment_ids:
        wanted.add(cid)
        wanted.update(a.attachment_id for a in freeze.comments[cid].attachments)
    rows = _page_rows(freeze, wanted)
    long_pages = index.manifest.params.long_attachment_pages
    built = [
        build_task(
            freeze.comments[cid], clusters[index.assignment(cid).cluster_id], rows, long_pages
        )
        for cid in comment_ids
    ]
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


def manifest_path(data_dir: Path, set_id: str) -> Path:
    return manifests_dir(data_dir, set_id) / "tasks.json"


def task_file_path(data_dir: Path, set_id: str, pass_no: int) -> Path:
    return work_dir(data_dir, set_id) / f"pass{pass_no}.tasks.json"


def dump(model: BaseModel) -> str:
    """Stable JSON for committed files: a rerun on the same inputs is byte-identical."""
    return json.dumps(model.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"


def load_task_manifest(data_dir: Path, set_id: str) -> TaskManifest:
    path = manifest_path(data_dir, set_id)
    if not path.is_file():
        raise AnnotateError(f"No task manifest for set {set_id}: run `annotate tasks` first")
    return TaskManifest.model_validate_json(path.read_text(encoding="utf-8"))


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
