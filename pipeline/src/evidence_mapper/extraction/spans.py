"""Span verification (spec 007 FR-2, AC-3; AM-09; plan "Span location").

E1 returns quoted text, never offsets. Each quote is located in its chunk's frozen
normalized text:

- **exact**: found once.
- **ambiguous**: found more than once. The first match at or after `after` (the previous
  occurrence's start) is taken, else the first match; the status records the ambiguity.
- **fuzzy**: no exact match, but a window of the chunk's tokens has token-set Jaccard
  ≥ `FUZZY_MIN` with the quote. Flagged, never silent.
- **rejected**: neither. The occurrence is dropped and counted.

Before matching, the quote's whitespace is collapsed to single spaces and stripped, as
normalization v1 does to the frozen text; nothing else in the quote is changed.

Matches are mapped to page locators through the task segments (task offsets → page offsets).
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict

from evidence_mapper.annotate.models import Locator
from evidence_mapper.annotate.tasks import Segment

SPAN_VERIFIER_VERSION = "v1"
FUZZY_MIN = 0.9
FUZZY_WINDOW_SLACK = 2  # window lengths tried: quote tokens ± this

SpanStatus = Literal["exact", "ambiguous", "fuzzy", "rejected"]

_WS = re.compile(r"\s+")
_TOKEN = re.compile(r"\w+")


class SpanMatch(BaseModel):
    """Where a quote was found, in task-text offsets. Offsets are None when rejected."""

    model_config = ConfigDict(frozen=True)

    status: SpanStatus
    task_start: int | None = None
    task_end: int | None = None
    matches: int = 0  # exact matches found
    jaccard: float | None = None  # fuzzy only

    @property
    def verified_exactly(self) -> bool:
        """R1 and R2 count exact and ambiguous as verified; fuzzy counts as a failure."""
        return self.status in ("exact", "ambiguous")


def clean_quote(quote: str) -> str:
    return _WS.sub(" ", quote).strip()


def _jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    return len(a & b) / len(a | b) if a or b else 0.0


def _fuzzy(quote: str, text: str) -> tuple[int, int, float] | None:
    q = frozenset(t.lower() for t in _TOKEN.findall(quote))
    if not q:
        return None
    tokens = list(_TOKEN.finditer(text))
    n = len(_TOKEN.findall(quote))
    best: tuple[int, int, float] | None = None
    for size in range(max(1, n - FUZZY_WINDOW_SLACK), n + FUZZY_WINDOW_SLACK + 1):
        for i in range(0, len(tokens) - size + 1):
            window = tokens[i : i + size]
            score = _jaccard(q, frozenset(m.group(0).lower() for m in window))
            if best is None or score > best[2]:
                best = (window[0].start(), window[-1].end(), score)
    return best if best is not None and best[2] >= FUZZY_MIN else None


def locate(quote: str, text: str, offset: int = 0, after: int | None = None) -> SpanMatch:
    """Locate `quote` in `text` (a chunk), whose first character is at task offset `offset`.
    `after` is a task offset."""
    q = clean_quote(quote)
    if not q:
        return SpanMatch(status="rejected")
    starts: list[int] = []
    i = text.find(q)
    while i != -1:
        starts.append(i)
        i = text.find(q, i + 1)
    if len(starts) == 1:
        return SpanMatch(
            status="exact",
            task_start=offset + starts[0],
            task_end=offset + starts[0] + len(q),
            matches=1,
        )
    if starts:
        floor = (after - offset) if after is not None else 0
        chosen = next((s for s in starts if s >= floor), starts[0])
        return SpanMatch(
            status="ambiguous",
            task_start=offset + chosen,
            task_end=offset + chosen + len(q),
            matches=len(starts),
        )
    found = _fuzzy(q, text)
    if found is None:
        return SpanMatch(status="rejected")
    start, end, score = found
    return SpanMatch(
        status="fuzzy", task_start=offset + start, task_end=offset + end, jaccard=round(score, 4)
    )


def locators(task_start: int, task_end: int, segments: list[Segment]) -> list[Locator]:
    """Page locators for task offsets [task_start, task_end), one per page it touches."""
    out = []
    for seg in segments:
        lo, hi = max(task_start, seg.task_start), min(task_end, seg.task_end)
        if lo < hi:
            out.append(
                Locator(
                    doc_id=seg.doc_id,
                    page=seg.page,
                    start=lo - seg.task_start,
                    end=hi - seg.task_start,
                )
            )
    return out
