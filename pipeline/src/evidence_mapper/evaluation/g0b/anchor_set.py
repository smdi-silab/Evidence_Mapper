"""The G0b anchor: its selection rule and its cut grid (g0b-acceptability gate.md Data; design
Decision 2).

- **Pool:** the anchor pool's comments (guard), with their G0 grid sentence counts, in split
  order. Comments with fewer than 5 sentences are excluded.
- **Short stratum:** 5 to 40 sentences, in split order, until it holds at least 150.
- **Long stratum:** more than 40 sentences, the first 2 in split order, each cut to its
  first 60 grid sentences.
- **Cap:** an anchor above 330 sentences is refused and reported. Nothing is adjusted.

The rule uses counts only. The cut grid keeps G0's unit IDs and offsets, so a cut comment's
IDs are a prefix of its full grid's IDs. No file here holds text (SP-01).
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel

from evidence_mapper.evaluation.g0.grid import CommentGrid, GridsFile

MIN_SENTENCES = 5
SHORT_MAX = 40
SHORT_MIN_TOTAL = 150
LONG_TAKE = 2
LONG_CUT = 60
CAP = 330

ANCHOR_SET = "g0b-anchor"  # the anchor's name in set-like IDs: <freeze-id>.g0b-anchor


class AnchorRuleError(Exception):
    """The rule can't produce an anchor within its cap. Nothing is written."""


class Stratum(StrEnum):
    excluded = "excluded"  # under MIN_SENTENCES
    short = "short"
    long = "long"


class AnchorRule(BaseModel):
    min_sentences: int = MIN_SENTENCES
    short_max: int = SHORT_MAX
    short_min_total: int = SHORT_MIN_TOTAL
    long_take: int = LONG_TAKE
    long_cut: int = LONG_CUT
    cap: int = CAP


class PoolComment(BaseModel):
    comment_id: str
    order: int  # the cluster's split order
    sentences: int  # full G0 grid sentence count
    stratum: Stratum


class AnchorComment(BaseModel):
    comment_id: str
    stratum: Stratum
    sentences: int  # full grid
    kept: int  # sentences in the anchor: all of them, or the first `long_cut`
    cut: bool  # kept < sentences


class AnchorFile(BaseModel):
    split_id: str = ""
    freeze_id: str = ""
    grid_version: str = ""
    grid_code_sha256: str = ""  # evaluation/g0/grid.py
    splitter_sha256: str = ""  # extraction/baseline.py
    rule: AnchorRule
    pool: list[PoolComment]  # every pool comment, in split order
    anchor: list[AnchorComment]  # short stratum first, then long, each in split order
    short_sentences: int
    long_sentences: int  # after cuts
    total: int
    short_reached_min_total: bool  # False only if the pool ran out first
    long_found: int  # how many long comments the pool has (the rule takes up to long_take)


def apply_rule(pool: list[tuple[str, int, int]], rule: AnchorRule | None = None) -> AnchorFile:
    """`pool` is (comment ID, split order, full sentence count). Returns the anchor, or raises
    `AnchorRuleError` above the cap. Provenance fields are filled by the caller."""
    rule = rule or AnchorRule()
    ordered = sorted(pool, key=lambda p: (p[1], p[0]))
    rows: list[PoolComment] = []
    for cid, order, n in ordered:
        if n < rule.min_sentences:
            stratum = Stratum.excluded
        elif n <= rule.short_max:
            stratum = Stratum.short
        else:
            stratum = Stratum.long
        rows.append(PoolComment(comment_id=cid, order=order, sentences=n, stratum=stratum))
    short: list[AnchorComment] = []
    short_total = 0
    for p in rows:
        if p.stratum != Stratum.short or short_total >= rule.short_min_total:
            continue
        short.append(
            AnchorComment(
                comment_id=p.comment_id,
                stratum=p.stratum,
                sentences=p.sentences,
                kept=p.sentences,
                cut=False,
            )
        )
        short_total += p.sentences
    longs = [p for p in rows if p.stratum == Stratum.long]
    long: list[AnchorComment] = []
    for p in longs[: rule.long_take]:
        kept = min(p.sentences, rule.long_cut)
        long.append(
            AnchorComment(
                comment_id=p.comment_id,
                stratum=p.stratum,
                sentences=p.sentences,
                kept=kept,
                cut=kept < p.sentences,
            )
        )
    long_total = sum(a.kept for a in long)
    total = short_total + long_total
    if not short and not long:
        raise AnchorRuleError(
            f"Refused, nothing written: no pool comment has {rule.min_sentences} or more "
            "sentences, so the anchor would be empty."
        )
    if total > rule.cap:
        raise AnchorRuleError(
            f"Refused, nothing written: the anchor would hold {total} sentences "
            f"({short_total} short in {len(short)} comments, {long_total} long in "
            f"{len(long)} comments), above the cap of {rule.cap}. The lead decides."
        )
    return AnchorFile(
        rule=rule,
        pool=rows,
        anchor=short + long,
        short_sentences=short_total,
        long_sentences=long_total,
        total=total,
        short_reached_min_total=short_total >= rule.short_min_total,
        long_found=len(longs),
    )


class AnchorGridsFile(GridsFile):
    """G0's grids file for the anchor, each cut comment kept to its first sentences, with the
    anchor file it was built from. Loads as a plain `GridsFile` too."""

    anchor_sha256: str
    cuts: dict[str, int]  # cut comment -> full grid sentence count


def cut_grid(grid: CommentGrid, kept: int) -> CommentGrid:
    """The first `kept` sentences of a comment's grid, with G0's IDs and offsets unchanged.
    Passages are kept only if they end within the cut, so they stay a prefix too."""
    return CommentGrid(
        comment_id=grid.comment_id,
        text_sha256=grid.text_sha256,
        text_length=grid.text_length,
        sentences=grid.sentences[:kept],
        passages=[p for p in grid.passages if p.last_sentence < kept],
    )
