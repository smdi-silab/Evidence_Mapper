"""Canonicalization pairwise scoring on dev (spec 007 FR-12; design §6.2, AM-07).

Items are occurrence IDs. Gold equivalence: two gold occurrences are equivalent when they
share a gold group, or when their groups have a pass 3 `EQUIVALENT` label (a pair pass 2
missed). `gold_of` maps each predicted occurrence to its matched gold occurrence (identity
when canonicalization runs on gold occurrences, as W and Q do for selection).

- Precision: predicted same-cluster pairs that gold calls equivalent ÷ predicted
  same-cluster pairs. A pair with an unmatched end counts as not equivalent.
- Recall: gold equivalent pairs whose matched predictions share a predicted cluster ÷ gold
  equivalent pairs with both ends matched.

Each pair carries its gold groups and comments, so the R0 evidence test can count distinct
groups and concentration.
"""

from __future__ import annotations

from collections.abc import Iterable
from itertools import combinations

from pydantic import BaseModel

from evidence_mapper.evaluation.wilson import Rate, f1


class GoldPair(BaseModel):
    a: str
    b: str
    groups: tuple[str, ...]
    comments: tuple[str, ...]


class CanonScore(BaseModel):
    precision: Rate
    recall: Rate
    f1: float | None
    predicted_pairs: list[tuple[str, str, bool]]  # (a, b, gold-equivalent)
    gold_pairs: list[GoldPair]
    found: list[bool]  # parallel to gold_pairs; only pairs with both ends matched


def _key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def gold_equivalent_pairs(
    groups: dict[str, list[str]],
    equivalent_group_pairs: Iterable[tuple[str, str]],
    comment_of: dict[str, str],
) -> list[GoldPair]:
    """Every gold equivalent occurrence pair: within groups, and across groups a pass 3
    `EQUIVALENT` label joins."""
    pairs: dict[tuple[str, str], GoldPair] = {}
    for gid, members in groups.items():
        for a, b in combinations(sorted(members), 2):
            pairs[_key(a, b)] = GoldPair(
                a=a, b=b, groups=(gid,), comments=tuple(sorted({comment_of[a], comment_of[b]}))
            )
    for ga, gb in equivalent_group_pairs:
        for a in groups[ga]:
            for b in groups[gb]:
                k = _key(a, b)
                pairs[k] = GoldPair(
                    a=k[0],
                    b=k[1],
                    groups=tuple(sorted((ga, gb))),
                    comments=tuple(sorted({comment_of[a], comment_of[b]})),
                )
    return [pairs[k] for k in sorted(pairs)]


def score_canon(
    clusters: list[list[str]], gold_pairs: list[GoldPair], gold_of: dict[str, str]
) -> CanonScore:
    gold_set = {_key(p.a, p.b) for p in gold_pairs}
    cluster_of = {item: i for i, c in enumerate(clusters) for item in c}
    predicted = []
    for c in clusters:
        for a, b in combinations(sorted(c), 2):
            ga, gb = gold_of.get(a), gold_of.get(b)
            ok = ga is not None and gb is not None and _key(ga, gb) in gold_set
            predicted.append((a, b, ok))
    pred_of: dict[str, str] = {g: p for p, g in gold_of.items()}
    usable = [p for p in gold_pairs if p.a in pred_of and p.b in pred_of]
    found = [
        pred_of[p.a] in cluster_of and cluster_of.get(pred_of[p.a]) == cluster_of.get(pred_of[p.b])
        for p in usable
    ]
    precision = Rate.of(sum(1 for *_, ok in predicted if ok), len(predicted))
    recall = Rate.of(sum(found), len(usable))
    return CanonScore(
        precision=precision,
        recall=recall,
        f1=f1(precision.p, recall.p),
        predicted_pairs=predicted,
        gold_pairs=usable,
        found=found,
    )
