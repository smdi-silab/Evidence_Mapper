"""Extraction scoring on dev (spec 007 FR-12; design §6.1, §6.2; AM-02).

Predictions and gold occurrences are matched with spec 006's AM-02 matcher (`annotate.match`):
same comment, Jaccard ≥ 0.5 or containment, one-to-one by maximum total Jaccard.

- Recall: matched gold ÷ gold occurrences.
- Precision: matched predictions ÷ (predictions − duplicates). A duplicate is a prediction
  whose token set equals an earlier prediction's in the same comment.
- Kind accuracy: matched pairs with the same kind ÷ matched pairs.
- Error counts (by occurrence ID, for the gitignored report):
  missed (gold unmatched); invented (an unmatched prediction sharing no token with any gold);
  bad span (an unmatched prediction that shares tokens with some gold); merged (a prediction
  overlapping two or more gold occurrences); split (a gold occurrence overlapped by two or
  more predictions); wrong kind (matched, different kind).

Results are kept per comment, so a rule can recompute them without some comments (the R0
long-letter check) and count distinct comments (R0 "enough evidence").
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from pydantic import BaseModel

from evidence_mapper.annotate.match import (
    Token,
    assign,
    candidates,
    page_tokens,
    span_tokens,
)
from evidence_mapper.annotate.models import Kind, Locator
from evidence_mapper.evaluation.wilson import Rate


class ScoredItem(BaseModel):
    """What scoring needs from an occurrence, gold or predicted."""

    occurrence_id: str
    comment_id: str
    kind: Kind
    spans: list[Locator]


class CommentExtraction(BaseModel):
    comment_id: str
    gold: int
    predictions: int
    duplicates: int
    matched: list[tuple[str, str]]  # (gold ID, prediction ID)
    same_kind: int
    missed: list[str]
    invented: list[str]
    bad_span: list[str]
    merged: list[str]
    split: list[str]
    wrong_kind: list[str]
    duplicate_ids: list[str]


class ExtractionScore(BaseModel):
    recall: Rate
    precision: Rate
    kind_accuracy: Rate
    errors: dict[str, int]
    comments: int


def score_comment(
    comment_id: str,
    gold: Sequence[ScoredItem],
    predicted: Sequence[ScoredItem],
    tokens: dict[tuple[str, int], list[int]],
) -> CommentExtraction:
    g_tok = [span_tokens(o.spans, tokens) for o in gold]
    p_all = [span_tokens(o.spans, tokens) for o in predicted]
    seen: set[frozenset[Token]] = set()
    keep: list[int] = []
    dup_ids: list[str] = []
    for i, t in enumerate(p_all):
        if t in seen:
            dup_ids.append(predicted[i].occurrence_id)
        else:
            seen.add(t)
            keep.append(i)
    p_tok = [p_all[i] for i in keep]
    preds = [predicted[i] for i in keep]
    matches = assign(candidates(g_tok, p_tok), len(g_tok), len(p_tok))
    matched_g = {m.i for m in matches}
    matched_p = {m.j for m in matches}
    unmatched_p = [j for j in range(len(preds)) if j not in matched_p]
    overlap_g = [[i for i in range(len(gold)) if g_tok[i] & p_tok[j]] for j in range(len(preds))]
    overlap_p = [[j for j in range(len(preds)) if g_tok[i] & p_tok[j]] for i in range(len(gold))]
    wrong = [preds[m.j].occurrence_id for m in matches if gold[m.i].kind != preds[m.j].kind]
    return CommentExtraction(
        comment_id=comment_id,
        gold=len(gold),
        predictions=len(predicted),
        duplicates=len(dup_ids),
        matched=[(gold[m.i].occurrence_id, preds[m.j].occurrence_id) for m in matches],
        same_kind=len(matches) - len(wrong),
        missed=[gold[i].occurrence_id for i in range(len(gold)) if i not in matched_g],
        invented=[preds[j].occurrence_id for j in unmatched_p if not overlap_g[j]],
        bad_span=[preds[j].occurrence_id for j in unmatched_p if overlap_g[j]],
        merged=[preds[j].occurrence_id for j in range(len(preds)) if len(overlap_g[j]) >= 2],
        split=[gold[i].occurrence_id for i in range(len(gold)) if len(overlap_p[i]) >= 2],
        wrong_kind=wrong,
        duplicate_ids=dup_ids,
    )


def score_extraction(
    gold: Iterable[ScoredItem],
    predicted: Iterable[ScoredItem],
    page_text: dict[tuple[str, int], str],
    comment_ids: Iterable[str],
) -> list[CommentExtraction]:
    """Per-comment results for every comment in `comment_ids` (the annotated text)."""
    tokens = page_tokens(page_text)
    by_g: dict[str, list[ScoredItem]] = {}
    by_p: dict[str, list[ScoredItem]] = {}
    for o in gold:
        by_g.setdefault(o.comment_id, []).append(o)
    for o in predicted:
        by_p.setdefault(o.comment_id, []).append(o)
    return [score_comment(c, by_g.get(c, []), by_p.get(c, []), tokens) for c in comment_ids]


ERROR_KINDS = ("missed", "invented", "bad_span", "merged", "split", "wrong_kind")


def aggregate(results: list[CommentExtraction], exclude: Iterable[str] = ()) -> ExtractionScore:
    skip = set(exclude)
    rs = [r for r in results if r.comment_id not in skip]
    matched = sum(len(r.matched) for r in rs)
    return ExtractionScore(
        recall=Rate.of(matched, sum(r.gold for r in rs)),
        precision=Rate.of(matched, sum(r.predictions - r.duplicates for r in rs)),
        kind_accuracy=Rate.of(sum(r.same_kind for r in rs), matched),
        errors={k: sum(len(getattr(r, k)) for r in rs) for k in ERROR_KINDS},
        comments=len(rs),
    )
