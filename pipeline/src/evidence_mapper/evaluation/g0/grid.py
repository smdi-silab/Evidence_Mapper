"""G0 grids and the anchor order (g0-unit design Decision 2; gate.md Inputs and Data).

- **U2 and U3 (sentences):** `sentences()` from `extraction/baseline.py` over each segment of
  the task text, as `candidate_sentences()` calls it but with no boilerplate or length
  filter, so every sentence is on the grid. IDs `<comment-id>#s<nnnn>`, in text order.
- **U4 (passages):** consecutive grid sentences packed greedily, in text order, into passages
  of at most 800 characters (first sentence start to last sentence end). A passage never
  crosses a segment (page). A sentence over 800 characters is a passage by itself. Every
  passage is a run of whole sentences. IDs `<comment-id>#p<nnnn>`.
- **U1:** no grid.

The grids file holds IDs, offsets and counts, never text (SP-01).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from pydantic import BaseModel

from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.extraction import baseline
from evidence_mapper.extraction.baseline import SEGMENTER_VERSION, sentences

GRID_VERSION = "v1"
PASSAGE_MAX_CHARS = 800

ANCHOR_MIN_SENTENCES = 5  # comments with fewer are skipped
ANCHOR_TAKE = 8
ANCHOR_MIN_TOTAL = 60  # keep adding until the anchor holds at least this many sentences
ANCHOR_MAX = 12


class Sentence(BaseModel):
    unit_id: str
    segment: int  # index into the task's segments
    start: int  # task offsets [start, end)
    end: int


class Passage(BaseModel):
    unit_id: str
    segment: int
    start: int
    end: int
    first_sentence: int  # index into the comment's sentences, inclusive
    last_sentence: int  # inclusive


class CommentGrid(BaseModel):
    comment_id: str
    text_sha256: str
    text_length: int
    sentences: list[Sentence]
    passages: list[Passage]


class GridCounts(BaseModel):
    comments: int
    sentences: int
    passages: int


class GridsFile(BaseModel):
    set_id: str
    split_id: str
    freeze_id: str
    grid_version: str = GRID_VERSION
    splitter: str  # `sentences()` from extraction/baseline.py, by segmenter version
    splitter_sha256: str  # extraction/baseline.py
    grid_code_sha256: str  # this file
    passage_max_chars: int = PASSAGE_MAX_CHARS
    counts: GridCounts
    comments: list[CommentGrid]

    def comment(self, comment_id: str) -> CommentGrid:
        for c in self.comments:
            if c.comment_id == comment_id:
                return c
        raise KeyError(comment_id)


def sentence_id(comment_id: str, n: int) -> str:
    return f"{comment_id}#s{n:04d}"


def passage_id(comment_id: str, n: int) -> str:
    return f"{comment_id}#p{n:04d}"


def sentence_grid(task: BuiltTask) -> list[Sentence]:
    """Every sentence of every segment, in text order, unfiltered."""
    cid = task.record.comment_id
    out: list[Sentence] = []
    for i, seg in enumerate(task.record.segments):
        for s, e in sentences(task.text, seg.task_start, seg.task_end):
            out.append(Sentence(unit_id=sentence_id(cid, len(out) + 1), segment=i, start=s, end=e))
    return out


def passage_grid(
    comment_id: str, sents: list[Sentence], max_chars: int = PASSAGE_MAX_CHARS
) -> list[Passage]:
    """Greedy packing of whole sentences, never across a segment."""
    out: list[Passage] = []
    first: int | None = None

    def close(last: int) -> None:
        assert first is not None
        a, b = sents[first], sents[last]
        out.append(
            Passage(
                unit_id=passage_id(comment_id, len(out) + 1),
                segment=a.segment,
                start=a.start,
                end=b.end,
                first_sentence=first,
                last_sentence=last,
            )
        )

    for i, s in enumerate(sents):
        if first is not None:
            head = sents[first]
            if s.segment == head.segment and s.end - head.start <= max_chars:
                continue
            close(i - 1)
        first = i
    if first is not None:
        close(len(sents) - 1)
    return out


def comment_grid(task: BuiltTask, max_chars: int = PASSAGE_MAX_CHARS) -> CommentGrid:
    cid = task.record.comment_id
    sents = sentence_grid(task)
    return CommentGrid(
        comment_id=cid,
        text_sha256=task.record.text_sha256,
        text_length=task.record.text_length,
        sentences=sents,
        passages=passage_grid(cid, sents, max_chars),
    )


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_grids(set_id: str, split_id: str, freeze_id: str, tasks: list[BuiltTask]) -> GridsFile:
    grids = [comment_grid(t) for t in tasks]
    return GridsFile(
        set_id=set_id,
        split_id=split_id,
        freeze_id=freeze_id,
        splitter=f"extraction.baseline.sentences@{SEGMENTER_VERSION}",
        splitter_sha256=_sha256(Path(baseline.__file__)),
        grid_code_sha256=_sha256(Path(__file__)),
        counts=GridCounts(
            comments=len(grids),
            sentences=sum(len(g.sentences) for g in grids),
            passages=sum(len(g.passages) for g in grids),
        ),
        comments=grids,
    )


# --- the anchor order (gate.md Data) ---


class AnchorRule(BaseModel):
    min_sentences: int = ANCHOR_MIN_SENTENCES
    take: int = ANCHOR_TAKE
    min_total: int = ANCHOR_MIN_TOTAL
    max_comments: int = ANCHOR_MAX


class RankedComment(BaseModel):
    comment_id: str
    sentences: int


class AnchorFile(BaseModel):
    set_id: str
    grids_sha256: str
    rule: AnchorRule
    order: list[RankedComment]  # every eligible comment, fewest sentences first
    anchor: list[str]  # the first k of `order`; replacements take the next in `order`
    anchor_sentences: int
    skipped: list[str]  # under min_sentences
    reached_min_total: bool


def anchor_order(counts: dict[str, int], rule: AnchorRule | None = None) -> AnchorFile:
    """Rank by sentence count (ties by comment ID), skip short ones, take 8, extend to 60
    sentences up to 12. Uses counts only. `set_id` and `grids_sha256` are filled by the
    caller."""
    rule = rule or AnchorRule()
    skipped = sorted(c for c, n in counts.items() if n < rule.min_sentences)
    ranked = sorted(
        (RankedComment(comment_id=c, sentences=n) for c, n in counts.items() if c not in skipped),
        key=lambda r: (r.sentences, r.comment_id),
    )
    k = min(rule.take, len(ranked))
    while (
        k < min(rule.max_comments, len(ranked))
        and sum(r.sentences for r in ranked[:k]) < rule.min_total
    ):
        k += 1
    total = sum(r.sentences for r in ranked[:k])
    return AnchorFile(
        set_id="",
        grids_sha256="",
        rule=rule,
        order=ranked,
        anchor=[r.comment_id for r in ranked[:k]],
        anchor_sentences=total,
        skipped=skipped,
        reached_min_total=total >= rule.min_total,
    )
