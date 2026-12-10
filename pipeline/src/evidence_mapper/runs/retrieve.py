"""R7: retrieval K on gold dev occurrences (spec 007 FR-10, FR-12, FR-13; plan R7; task T24).

`tune_r7` runs C's issue-filtered embedding top-K at K ∈ {5, 10, 20, 50} over the gold dev30
occurrences, scores weighted dev Recall@K (`evaluation.recall_k`) and writes the options for
`run select R7`. Embeddings alone are scored at the same Ks for the record (report only). No
model calls.

**Readings fixed before any scored run (2026-12-09).**
- Items are the set's adjudicated occurrences, embedded on their span text, with their primary
  and secondary issue: the same items, text and issue filter as C's candidates and R6
  (`runs.canon`).
- **No clustering.** Design §6.2 counts a relevant pair as found when its ends share a
  predicted cluster or form a candidate pair. On gold occurrences there is no predicted
  canonicalization, and using the gold groups would make every within-group pair found at
  every K. So a pair is found here only when it is a candidate pair at K: R7 measures
  retrieval alone.
- **Labeled pairs are gold group pairs** (pass 3). One is found at K when any member of one
  group and any member of the other form a candidate pair (design §6.2, "per group pair").
  Every gold occurrence must be in exactly one group, which is checked.
- **Within-group pairs** are pass 2's within-group occurrence pairs (`gold_equivalent_pairs`,
  as R4 and R6) at weight 1, found when they are a candidate pair.
- **Labels** are a named pass 3 target, `adjudicated` by default (plan amendment 6, as R5).
- **Weights** are `pairs.json`'s FR-7 strata, pool ÷ drawn; the cross-issue claim stratum is
  reported raw and stays out of the weighted rate (`evaluation.recall_k`). A pairs file
  built without a cap has no strata: every pair is then its own pool (weight 1).
- **Evidence** (R0, R7 "counts raw relevant labeled pairs"): the denominator is the relevant
  labeled pairs in the weighted rate (within-group pairs and the cross-issue stratum are not
  labeled pairs in it). Units are comments: each pair counts once under each distinct comment
  its two groups touch, as in R5.

The score report goes only to the gitignored work dir, with its hash in the committed
manifest (FR-12); the terminal shows the run ID and path.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from evidence_mapper.annotate import pass3_adjudicate
from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.evaluation.recall_k import (
    CROSS_ISSUE_STRATUM,
    WITHIN_GROUP,
    RelevantPair,
    recall_at_k,
    relevant_pairs,
)
from evidence_mapper.retrieval.embed import Embedder, Vector
from evidence_mapper.retrieval.topk import Mode, RetrievalItem, candidates_by_k
from evidence_mapper.runs.baseline import DevContext, TuneResult, _finish, load_pass3
from evidence_mapper.runs.canon import EMBED_TEXT, CanonInputs, canon_inputs, embed_items
from evidence_mapper.runs.manifest import make_run_id
from evidence_mapper.runs.select import R7_DEFAULT, R7_GRID, Metric, OptionScores

DECIDING_MODE: Mode = "issue_filtered"
MODES: tuple[Mode, ...] = ("issue_filtered", "embeddings")
UNCAPPED_STRATA = ("recommendation", "claim_within_issue", CROSS_ISSUE_STRATUM)


def group_of(ctx: DevContext, ids: list[str]) -> dict[str, str]:
    """Occurrence ID -> gold group ID; every occurrence in exactly one group."""
    out: dict[str, str] = {}
    for g in ctx.gold.groups.groups:
        for m in g.members:
            if m in out:
                raise AnnotateError(f"Occurrence {m} is in more than one gold group")
            out[m] = g.group_id or ""
    if set(out) != set(ids):
        raise AnnotateError("The gold groups don't cover exactly the set's occurrences")
    return out


def lifted(pairs: set[tuple[str, str]], groups: dict[str, str]) -> set[tuple[str, str]]:
    """Candidate occurrence pairs, plus the group pairs they link (group IDs and occurrence
    IDs are distinct, so one set holds both)."""
    out = set(pairs)
    for a, b in pairs:
        ga, gb = groups[a], groups[b]
        if ga != gb:
            out.add((ga, gb) if ga < gb else (gb, ga))
    return out


def relevant_for(
    ctx: DevContext, inp: CanonInputs, pair_target: str
) -> tuple[list[RelevantPair], Metric]:
    """The relevant pairs (labeled and within-group) and an empty deciding metric holding the
    evidence counts (n and comment units)."""
    records = (
        pass3_adjudicate.load_target(ctx.data_dir, ctx.gold.set_id)
        if pair_target == pass3_adjudicate.ANNOTATOR
        else load_pass3(ctx.data_dir, ctx.gold.set_id, pair_target)
    )
    target = {r.pair_id: r.label for r in records}
    pairs = {p.pair_id: p for p in ctx.gold.pairs.pairs}
    if set(target) != set(pairs):
        raise AnnotateError(f"{pair_target}'s labels don't cover exactly the set's pairs")
    strata = {name: (s.pool, s.drawn) for name, s in ctx.gold.pairs.strata.items()} or {
        name: (1, 1) for name in UNCAPPED_STRATA
    }
    labeled = [(p.a, p.b, p.kind, p.pair_source, target[pid]) for pid, p in sorted(pairs.items())]
    relevant = relevant_pairs(labeled, strata, [(p.a, p.b) for p in inp.gold_pairs])
    comments = {
        g.group_id or "": {ctx.gold.occurrences[m].comment_id for m in g.members}
        for g in ctx.gold.groups.groups
    }
    counted = [p for p in relevant if p.stratum not in (WITHIN_GROUP, CROSS_ISSUE_STRATUM)]
    units: Counter[str] = Counter()
    for p in counted:
        units.update(comments[p.a] | comments[p.b])
    return relevant, Metric(value=None, n=len(counted), units=dict(units), unit_kind="comment")


def r7_options(
    inp: CanonInputs,
    vectors: dict[str, Vector],
    groups: dict[str, str],
    relevant: list[RelevantPair],
    evidence: Metric,
) -> tuple[list[OptionScores], dict[str, Any]]:
    retrieval = [
        RetrievalItem(item_id=it.item_id, kind=it.kind, issues=inp.issues[it.item_id], vector=v)
        for it, v in zip(inp.items, (vectors[i] for i in inp.ids), strict=True)
    ]
    options: list[OptionScores] = []
    detail: dict[str, Any] = {}
    for mode in MODES:
        by_k = candidates_by_k(retrieval, mode, ks=R7_GRID)
        detail[mode] = {}
        for k in R7_GRID:
            res = recall_at_k(k, relevant, lifted(by_k[k], groups))
            detail[mode][str(k)] = {
                "candidates": len(by_k[k]),
                **res.model_dump(mode="json"),
            }
            if mode == DECIDING_MODE:
                options.append(
                    OptionScores(
                        name=str(k), deciding=evidence.model_copy(update={"value": res.weighted.p})
                    )
                )
    return options, detail


def tune_r7(
    ctx: DevContext,
    embedder: Embedder,
    pair_target: str = pass3_adjudicate.ANNOTATOR,
    now: Callable[[], datetime] | None = None,
) -> TuneResult:
    now = now or (lambda: datetime.now(UTC))
    started, t0 = now(), time.monotonic()
    inp = canon_inputs(ctx)
    groups = group_of(ctx, inp.ids)
    relevant, evidence = relevant_for(ctx, inp, pair_target)
    vectors = embed_items(ctx, inp, embedder)
    options, detail = r7_options(inp, vectors, groups, relevant, evidence)
    strata = Counter(p.stratum for p in relevant)
    run_id = make_run_id("retrieve-r7", "k", started)
    hashes = _finish(
        ctx,
        run_id,
        "retrieve-r7",
        started,
        t0,
        now,
        versions={
            "embedder": f"{embedder.info.name}@{embedder.info.revision}",
            "embed_text": EMBED_TEXT,
            "pass3_target": pair_target,
            "deciding_mode": DECIDING_MODE,
        },
        counts={
            "gold_occurrences": len(inp.items),
            "relevant_labeled_weighted": evidence.n,
            "relevant_cross_issue": strata[CROSS_ISSUE_STRATUM],
            "within_group_pairs": strata[WITHIN_GROUP],
            **{
                f"candidates_{m}_k{k}": detail[m][str(k)]["candidates"]
                for m in MODES
                for k in R7_GRID
            },
        },
        scores={"selection": {"R7": [o.model_dump(mode="json") for o in options]}, "r7": detail},
        notes=(
            f"R7 on gold dev30 occurrences: {DECIDING_MODE} top-K at K in {list(R7_GRID)} "
            f"(embeddings alone for the record); default K = {R7_DEFAULT}; "
            f"pass 3 target: {pair_target}"
        ),
        variant="C",
    )
    return TuneResult(run_id, hashes, [])
