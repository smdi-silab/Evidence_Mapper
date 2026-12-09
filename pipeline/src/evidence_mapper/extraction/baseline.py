"""Variant A extraction (spec 007 FR-7; design §5.1; plan "Variant A", R3). No model.

Per comment, on its task text (spec 006 offsets; long attachments already cut to their DS-03
registered pages by `annotate.tasks.build_task`):

1. **Sentences** (segmenter v1), inside each task segment (one page): a boundary follows
   `.`, `!` or `?` (with any closing quotes or brackets) and whitespace, unless the word
   before the stop is a known abbreviation or a single letter, or the next character is
   lowercase or a digit. A bullet character also starts a new sentence.
2. **Boilerplate** (patterns v1, fixed, not tuned): salutations, sign-offs, thanks for the
   opportunity, subject lines, contact details, page numbers. Written before any dev run,
   from no dev text.
3. **Short sentences** of fewer than 5 word tokens are dropped (fixed, not tuned).
4. **Kind** from the cue lexicon: `recommendation` if any cue matches, else `claim`.
   Matching (matcher v1) is case-insensitive on whole word tokens, with simple inflections of
   a cue's first word (`-s`, `-es`, `-d`, `-ed`, `-ing`, and `-ing`/`-ed` after a final `e`);
   the rest of a multi-word cue must follow exactly.

Every remaining sentence is an occurrence. Its ID is the function E1 uses (TX-06), and its
span is mapped to page locators the same way.

Lexicons are committed files, `pipeline/lexicons/cues.v<n>.json` (hashed in run manifests and
the freeze). v1 is plan R3's list; v2 comes only from R3's tuning rule.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from evidence_mapper.acquisition.text import NORMALIZATION
from evidence_mapper.annotate.models import Kind, Locator
from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.extraction.schemas import occurrence_id
from evidence_mapper.extraction.spans import locators
from evidence_mapper.split.text import sha256_file

SEGMENTER_VERSION = "v1"
BOILERPLATE_VERSION = "v1"
MATCHER_VERSION = "v1"
MIN_TOKENS = 5
LEXICON_DIR = REPO_ROOT / "pipeline" / "lexicons"

_TOKEN = re.compile(r"[A-Za-z0-9]+")
_STOP = re.compile(r"[.!?][\"'”’)\]]*\s+")
_BULLET = re.compile(r"\s*[•▪●◦■□➢►]\s*")
ABBREVIATIONS = frozenset(
    [
        "u.s",
        "e.g",
        "i.e",
        "mr",
        "mrs",
        "ms",
        "dr",
        "prof",
        "no",
        "nos",
        "vs",
        "al",
        "fig",
        "figs",
        "sec",
        "secs",
        "approx",
        "inc",
        "co",
        "corp",
        "jr",
        "sr",
        "st",
        "pp",
        "vol",
        "ch",
        "para",
        "ref",
        "eq",
        "jan",
        "feb",
        "mar",
        "apr",
        "jun",
        "jul",
        "aug",
        "sep",
        "sept",
        "oct",
        "nov",
        "dec",
    ]
)
BOILERPLATE = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"^(dear|to whom it may concern|hello|greetings)\b",
        r"^(sincerely|respectfully( submitted)?|regards|best regards|kind regards|best wishes)\b",
        r"\bthank you for (the|this|your) (opportunity|consideration|time|attention)\b",
        r"\bappreciate the opportunity to (comment|submit|provide)\b",
        r"^(re|subject)\s*:",
        r"^docket (id|no|number)\b",
        r"[\w.+-]+@[\w-]+\.[\w.]+",  # an email address
        r"\(?\b\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b",  # a phone number
        r"^page \d+( of \d+)?$",
    )
)


class Lexicon(BaseModel):
    model_config = ConfigDict(frozen=True)

    version: str
    cues: list[str]
    source: str
    path: Path | None = None
    sha256: str = ""


def lexicon_path(version: str, directory: Path | None = None) -> Path:
    return (directory or LEXICON_DIR) / f"cues.{version}.json"


def load_lexicon(version: str, directory: Path | None = None) -> Lexicon:
    path = lexicon_path(version, directory)
    data = json.loads(path.read_text(encoding="utf-8"))
    return Lexicon(**data, path=path, sha256=sha256_file(path))


def write_lexicon(lexicon: Lexicon, directory: Path | None = None) -> Lexicon:
    """Exclusive create: a lexicon version is never overwritten."""
    path = lexicon_path(lexicon.version, directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"version": lexicon.version, "cues": sorted(lexicon.cues), "source": lexicon.source}
    with path.open("x", encoding="utf-8") as f:
        f.write(json.dumps(body, indent=2, sort_keys=True) + "\n")
    return load_lexicon(lexicon.version, directory)


def tokens(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(text)]


def _forms(word: str) -> set[str]:
    forms = {word, word + "s", word + "es", word + "d", word + "ed", word + "ing"}
    if word.endswith("e"):
        forms |= {word[:-1] + "ing", word[:-1] + "ed"}
    return forms


def cue_matches(cue: str, toks: list[str]) -> bool:
    words = cue.lower().split()
    first, rest = _forms(words[0]), words[1:]
    return any(t in first and toks[i + 1 : i + 1 + len(rest)] == rest for i, t in enumerate(toks))


def kind_of(text: str, lexicon: Lexicon) -> Kind:
    toks = tokens(text)
    return Kind.recommendation if any(cue_matches(c, toks) for c in lexicon.cues) else Kind.claim


def is_boilerplate(sentence: str) -> bool:
    return any(p.search(sentence.strip()) for p in BOILERPLATE)


def _is_boundary(text: str, stop: int, after: int) -> bool:
    """`stop` indexes the stop character; `after` the next sentence's first character."""
    # The word before the stop, standing alone ("mg/L." is no initial).
    word = re.search(r"(?:^|[\s(\[\"'“‘])([A-Za-z.]+)$", text[:stop])
    if word:
        w = word.group(1).lower().strip(".")
        if w in ABBREVIATIONS or (len(w) == 1 and w.isalpha()):
            return False
    nxt = text[after] if after < len(text) else ""
    return not (nxt.islower() or nxt.isdigit())


def sentences(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """Sentence spans (offsets into `text`) inside [start, end), whitespace stripped."""
    cuts = {start, end}
    for m in _STOP.finditer(text, start, end):
        if _is_boundary(text, m.start(), m.end()):
            cuts.add(m.end())
    for m in _BULLET.finditer(text, start, end):
        cuts |= {m.start(), m.end()}
    ordered = sorted(cuts)
    out = []
    for a, b in zip(ordered, ordered[1:], strict=False):
        piece = text[a:b]
        s = a + len(piece) - len(piece.lstrip())
        e = b - (len(piece) - len(piece.rstrip()))
        if e > s and not _BULLET.fullmatch(text[s:e]):
            out.append((s, e))
    return out


class BaselineOccurrence(BaseModel):
    model_config = ConfigDict(frozen=True)

    occurrence_id: str
    comment_id: str
    kind: Kind
    task_start: int
    task_end: int
    spans: list[Locator]


class SentenceCounts(BaseModel):
    sentences: int = 0
    boilerplate: int = 0
    short: int = 0
    kept: int = 0

    def add(self, other: SentenceCounts) -> SentenceCounts:
        return SentenceCounts(
            sentences=self.sentences + other.sentences,
            boilerplate=self.boilerplate + other.boilerplate,
            short=self.short + other.short,
            kept=self.kept + other.kept,
        )


def candidate_sentences(task: BuiltTask) -> tuple[list[tuple[int, int]], SentenceCounts]:
    """Sentences that survive the boilerplate and length filters, in text order."""
    counts = SentenceCounts()
    kept = []
    for seg in task.record.segments:
        for s, e in sentences(task.text, seg.task_start, seg.task_end):
            counts.sentences += 1
            sent = task.text[s:e]
            if is_boilerplate(sent):
                counts.boilerplate += 1
            elif len(tokens(sent)) < MIN_TOKENS:
                counts.short += 1
            else:
                kept.append((s, e))
    counts.kept = len(kept)
    return kept, counts


def extract(task: BuiltTask, lexicon: Lexicon) -> tuple[list[BaselineOccurrence], SentenceCounts]:
    cid = task.record.comment_id
    spans, counts = candidate_sentences(task)
    occurrences = [
        BaselineOccurrence(
            occurrence_id=occurrence_id(cid, s, e, NORMALIZATION),
            comment_id=cid,
            kind=kind_of(task.text[s:e], lexicon),
            task_start=s,
            task_end=e,
            spans=locators(s, e, task.record.segments),
        )
        for s, e in spans
    ]
    return occurrences, counts


def versions() -> dict[str, str]:
    return {
        "segmenter": SEGMENTER_VERSION,
        "boilerplate": BOILERPLATE_VERSION,
        "cue_matcher": MATCHER_VERSION,
        "min_tokens": str(MIN_TOKENS),
    }
