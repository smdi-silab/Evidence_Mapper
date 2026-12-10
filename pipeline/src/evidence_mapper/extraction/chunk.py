"""E1 chunks (spec 007 FR-8; plan "Chunking"; R8: fixed, not tuned).

E1 runs per chunk. Each chunk lies inside one task segment (one page of the body or of an
attachment, spec 006 offsets; long attachments contribute only their DS-03 registered pages,
which `annotate.tasks.build_task` already applies). A segment longer than `MAX_CHARS` is split
into chunks of at most `MAX_CHARS` characters, without overlap.

Chunker v1 splits at the last sentence end (`.`, `!` or `?`, with any closing quote or
bracket, followed by a space) inside the limit, else at the last space, else at the limit.
Normalization v1 turns every line break into a space, so the frozen text has no paragraph
breaks to split at; sentence ends are the nearest equivalent. The single space at a split
belongs to neither chunk.

Chunk IDs are `<comment-id>#<nnn>`, in task-text order, so they are deterministic (TX-06).
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

from evidence_mapper.annotate.tasks import BuiltTask, Segment

CHUNKER_VERSION = "v1"
MAX_CHARS = 6000

_SENTENCE_END = re.compile(r"[.!?][\"'”’)\]]* ")


class Chunk(BaseModel):
    """One E1 input: task offsets [task_start, task_end), inside one segment."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str
    comment_id: str
    index: int
    doc_id: str
    page: int
    task_start: int
    task_end: int

    @property
    def length(self) -> int:
        return self.task_end - self.task_start


def _cut(text: str, start: int, end: int, max_chars: int) -> int:
    """Where to end the chunk that starts at `start` (exclusive), for a segment ending at `end`."""
    if end - start <= max_chars:
        return end
    limit = start + max_chars
    window = text[start : limit + 1]  # a sentence end may sit right at the limit
    ends = [m.end() - 1 for m in _SENTENCE_END.finditer(window)]
    if ends:
        return start + ends[-1]
    space = window.rfind(" ")
    return start + space if space > 0 else limit


def chunk_segment(
    text: str, comment_id: str, segment: Segment, first_index: int, max_chars: int = MAX_CHARS
) -> list[Chunk]:
    chunks: list[Chunk] = []
    start = segment.task_start
    while start < segment.task_end:
        end = _cut(text, start, segment.task_end, max_chars)
        index = first_index + len(chunks)
        chunks.append(
            Chunk(
                chunk_id=f"{comment_id}#{index:03d}",
                comment_id=comment_id,
                index=index,
                doc_id=segment.doc_id,
                page=segment.page,
                task_start=start,
                task_end=end,
            )
        )
        start = end
        while start < segment.task_end and text[start] == " ":
            start += 1
    return chunks


def chunk_task(task: BuiltTask, max_chars: int = MAX_CHARS) -> list[Chunk]:
    """Every chunk of one comment's task text, in order."""
    chunks: list[Chunk] = []
    for segment in task.record.segments:
        chunks += chunk_segment(task.text, task.record.comment_id, segment, len(chunks), max_chars)
    return chunks


def chunk_text(task: BuiltTask, chunk: Chunk) -> str:
    return task.text[chunk.task_start : chunk.task_end]
