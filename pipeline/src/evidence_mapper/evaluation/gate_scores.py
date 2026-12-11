"""Holdout gate scores per variant (spec 009 FR-2 to FR-6, AC-2 to AC-4; plan 009 §2; design §6).

Each function returns `Metric`s: a name, a variant, the §6.3 `Item`s of its denominator, and
the raw counts a §8.1 minimum needs. `assess` (uncertainty.py) turns items into figures; the
gate rows take C run 1's (spec 009 Open question 1).

**Mapping is the pool's** (plan 009 §2). Predictions are matched to gold occurrences with the
AM-02 matcher through `score_extraction`, exactly as `annotate.pool.map_variant` does, so every
group pair met here is one the pool knew about.

**Readings fixed here, before scoring (plan 009 §2; design §6.2).**
- Extraction precision excludes duplicates by both rules (plan decision 3): exact repeat
  predictions (spec 007's scorer, which built the pool) and unmatched predictions that are an
  AM-02 candidate for a gold restatement span (design §6.1). Each rule alone is reported too.
- Canonicalization: a predicted same-cluster occurrence pair with both ends matched is
  `EQUIVALENT` when both gold occurrences share a gold group; otherwise it takes its group
  pair's pass 3 label. A cross-group pair inside one comment, or across kinds, is never
  equivalent under the rubric (restatements are pass 1) and counts as 0 without a label. Pairs
  with an unmatched end are counted and left out. For variants other than C, a pair's weight
  is its group pair's stratum weight (S1: 1; S2: pool ÷ drawn); an S2 pair left undrawn is
  unlabeled and counted, never guessed.
- Retrieval: the gate row is C run 1, `issue_filtered` mode, at the frozen K = 20, over
  **group pairs** (AM-05 counts raw labeled group pairs, ADR 0022 item 15). Relevant =
  pass 3 `EQUIVALENT`, `DIRECT_CONFLICT`, `PARTIAL_OR_QUALIFIED_CONFLICT` or
  `RELATED_COMPATIBLE`, with both groups extracted (some member matched), S5 excluded. Found
  = matched members in one predicted proposition, or a proposition pair at rank ≤ K. The
  occurrence-pair version adds pass 2 within-group pairs at weight 1.
- Direct-conflict precision (gate row): C's predicted `DIRECT_CONFLICT` group pairs, mapped as
  the pool maps them, labeled exhaustively in S1. Pairs the pool couldn't hold (same comment,
  across kinds) are counted and left out.
- Conditional classification (B's P1 and C's P2 on the drawn pool, gold text in): per-label
  precision and recall, weighted, S5 excluded. A predicted `INDETERMINATE` or a missing
  prediction is left out of precision and is a miss for recall. The coverage floor and the
  direct-conflict precision on gold text come from here.
"""

from __future__ import annotations

import itertools
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from evidence_mapper.annotate import pool as pool_mod
from evidence_mapper.annotate.match import candidate, page_tokens, span_tokens
from evidence_mapper.annotate.models import PairLabel
from evidence_mapper.annotate.pairs import pair_id
from evidence_mapper.evaluation.extraction import (
    CommentExtraction,
    ScoredItem,
    score_extraction,
)
from evidence_mapper.evaluation.gate_inputs import GATE_RUN, POOL_CLASSIFIERS, GateInputs
from evidence_mapper.evaluation.uncertainty import Item
from evidence_mapper.runs.chain import ChainOutput

GPair = pool_mod.GPair
EQ = PairLabel.EQUIVALENT.value
DC = PairLabel.DIRECT_CONFLICT.value
PC = PairLabel.PARTIAL_OR_QUALIFIED_CONFLICT.value
RC = PairLabel.RELATED_COMPATIBLE.value
IND = PairLabel.INDETERMINATE.value
CONFLICT = frozenset({DC, PC})
RELEVANT = frozenset({EQ, DC, PC, RC})
DECISIVE = (EQ, DC, PC, RC, PairLabel.UNRELATED.value)
FROZEN_K = 20
K_GRID = (5, 10, 20, 50)
GATE_MODE = "issue_filtered"
UNWEIGHTED_STRATUM = "S5"


@dataclass
class Metric:
    name: str
    variant: str
    items: list[Item]
    counts: dict[str, float] = field(default_factory=dict)
    note: str | None = None


# Shared helpers


@dataclass
class Labels:
    """The pass 3 reference by group pair, with each pair's stratum weight."""

    label: dict[GPair, str]
    weight: dict[GPair, float | None]  # None: S5, never weighted into a rate
    stratum: dict[GPair, str]

    @classmethod
    def build(cls, inp: GateInputs) -> Labels:
        by_id = {r.pair_id: r for r in inp.pass3}
        label: dict[GPair, str] = {}
        weight: dict[GPair, float | None] = {}
        stratum: dict[GPair, str] = {}
        for p in inp.pool.pairs:
            g = pool_mod.gpair(p.a, p.b)
            label[g] = by_id[p.pair_id].label.value
            stratum[g] = p.stratum if p.sub is None else f"{p.stratum}:{p.sub}"
            weight[g] = stratum_weight(inp.pool, p.stratum, p.sub)
        return cls(label, weight, stratum)


def stratum_weight(pool: pool_mod.PoolFile, stratum: str, sub: str | None) -> float | None:
    """N_h ÷ n_h (design §6.2); 1 for S1; None for S5."""
    if stratum == UNWEIGHTED_STRATUM:
        return None
    s = pool.strata[stratum]
    if sub is not None:
        s = s.sub[sub]
    return s.pool / s.drawn if s.drawn else None


def gold_items(inp: GateInputs) -> list[ScoredItem]:
    return [
        ScoredItem(
            occurrence_id=o.occurrence_id, comment_id=o.comment_id, kind=o.kind, spans=o.spans
        )
        for o in inp.occurrences
    ]


@dataclass
class Extracted:
    results: list[CommentExtraction]
    pred_gold: dict[str, str]  # prediction ID -> gold occurrence ID
    pred_comment: dict[str, str]

    def gold_of(self, pid: str) -> str | None:
        return self.pred_gold.get(pid)


def extract(inp: GateInputs, v: pool_mod.VariantInput) -> Extracted:
    results = score_extraction(gold_items(inp), v.occurrences, inp.pages, inp.comment_ids)
    return Extracted(
        results=results,
        pred_gold={p: g for r in results for g, p in r.matched},
        pred_comment={o.occurrence_id: o.comment_id for o in v.occurrences},
    )


def group_units(inp: GateInputs, p: GPair) -> frozenset[str]:
    return inp.gold.comments[p[0]] | inp.gold.comments[p[1]]


# Extraction (FR-3; AC-2)


def restatement_duplicates(inp: GateInputs, v: pool_mod.VariantInput, ex: Extracted) -> set[str]:
    """Unmatched predictions that are an AM-02 candidate for a gold restatement span."""
    tokens = page_tokens(inp.pages)
    rest: dict[str, list[frozenset]] = defaultdict(list)  # type: ignore[type-arg]
    for o in inp.occurrences:
        for span in o.restatement_spans:
            rest[o.comment_id].append(span_tokens(span, tokens))
    out = set()
    for p in v.occurrences:
        if p.occurrence_id in ex.pred_gold or not rest.get(p.comment_id):
            continue
        pt = span_tokens(p.spans, tokens)
        if any(candidate(rt, pt) is not None for rt in rest[p.comment_id]):
            out.add(p.occurrence_id)
    return out


def extraction_metrics(
    inp: GateInputs, name: str, v: pool_mod.VariantInput, long_comments: set[str]
) -> tuple[list[Metric], dict[str, Any]]:
    ex = extract(inp, v)
    repeats = {d for r in ex.results for d in r.duplicate_ids}
    restated = restatement_duplicates(inp, v, ex)
    gold_kind = {o.occurrence_id: o.kind.value for o in inp.occurrences}
    pred_kind = {o.occurrence_id: o.kind.value for o in v.occurrences}
    matched_g = set(ex.pred_gold.values())

    def recall(kinds: Iterable[str] | None = None, comments: set[str] | None = None) -> list[Item]:
        ks = set(kinds) if kinds else None
        return [
            Item(int(o.occurrence_id in matched_g), frozenset({o.comment_id}))
            for o in inp.occurrences
            if (ks is None or o.kind.value in ks) and (comments is None or o.comment_id in comments)
        ]

    def precision(
        excluded: set[str], kinds: Iterable[str] | None = None, comments: set[str] | None = None
    ) -> list[Item]:
        ks = set(kinds) if kinds else None
        return [
            Item(int(p.occurrence_id in ex.pred_gold), frozenset({p.comment_id}))
            for p in v.occurrences
            if p.occurrence_id not in excluded
            and (ks is None or p.kind.value in ks)
            and (comments is None or p.comment_id in comments)
        ]

    both = repeats | restated
    rec = recall()
    prec = precision(both)
    short = set(inp.comment_ids) - long_comments
    ms = [
        Metric(
            "extraction_recall",
            name,
            rec,
            {"gold_occurrences": len(rec), "comments": len({i for it in rec for i in it.units})},
        ),
        Metric(
            "extraction_precision",
            name,
            prec,
            {"predictions": len(prec), "comments": len({i for it in prec for i in it.units})},
        ),
        Metric("extraction_precision.repeats_only", name, precision(repeats)),
        Metric("extraction_precision.restatements_only", name, precision(restated)),
        Metric(
            "kind_accuracy",
            name,
            [
                Item(int(gold_kind[g] == pred_kind[p]), frozenset({ex.pred_comment[p]}))
                for p, g in ex.pred_gold.items()
            ],
        ),
    ]
    for kind in ("claim", "recommendation"):
        ms.append(Metric(f"extraction_recall.{kind}", name, recall([kind])))
        ms.append(Metric(f"extraction_precision.{kind}", name, precision(both, [kind])))
    ms.append(Metric("extraction_recall.long_attachments", name, recall(comments=long_comments)))
    ms.append(Metric("extraction_recall.other_comments", name, recall(comments=short)))
    ms.append(
        Metric(
            "extraction_precision.long_attachments", name, precision(both, comments=long_comments)
        )
    )
    ms.append(Metric("extraction_precision.other_comments", name, precision(both, comments=short)))
    # A restatement duplicate is a duplicate, not an invented or bad-span error.
    ids = {
        k: sorted(i for r in ex.results for i in getattr(r, k) if i not in restated)
        for k in ("missed", "invented", "bad_span", "merged", "split", "wrong_kind")
    }
    errors = {k: len(v) for k, v in ids.items()}
    errors["duplicate_repeats"] = len(repeats)
    errors["duplicate_restatements"] = len(restated)
    errors["duplicate_both"] = len(both)
    detail = {"errors": errors, "ids": ids | {"duplicates": sorted(both)}}
    return ms, detail


# Canonicalization (FR-4; AC-3)


def canon_metrics(
    inp: GateInputs, name: str, v: pool_mod.VariantInput, labels: Labels
) -> tuple[list[Metric], dict[str, Any]]:
    ex = extract(inp, v)
    occ_group = inp.gold.occ_group
    occ_comment = {o.occurrence_id: o.comment_id for o in inp.occurrences}
    occ_kind = {o.occurrence_id: o.kind for o in inp.occurrences}
    items: list[Item] = []
    unmatched_end = unlabeled = 0
    cluster_flags: dict[str, list[int]] = {}
    inspect: list[dict[str, Any]] = []
    is_c = name in pool_mod.S1_VARIANTS
    for pid, members in v.propositions.items():
        if len(members) < 2:
            continue
        ys: list[int] = []
        for a, b in itertools.combinations(sorted(members), 2):
            ga, gb = ex.gold_of(a), ex.gold_of(b)
            if ga is None or gb is None:
                unmatched_end += 1
                continue
            units = frozenset({occ_comment[ga], occ_comment[gb]})
            extra = frozenset({f"cluster:{pid}"})
            grp_a, grp_b = occ_group[ga], occ_group[gb]
            if grp_a == grp_b:
                y, w = 1, 1.0
            elif occ_comment[ga] == occ_comment[gb] or occ_kind[ga] != occ_kind[gb]:
                y, w = 0, 1.0
            else:
                g = pool_mod.gpair(grp_a, grp_b)
                lab = labels.label.get(g)
                wt = 1.0 if is_c else labels.weight.get(g)
                if lab is None or wt is None:
                    unlabeled += 1
                    continue
                y, w = int(lab == EQ), wt
            items.append(Item(y, units, w=w, extra=extra))
            ys.append(y)
        if ys:
            cluster_flags[pid] = ys
            inspect.append(
                {
                    "proposition": pid,
                    "size": len(members),
                    "scored_pairs": len(ys),
                    "non_equivalent_pairs": ys.count(0),
                }
            )
    # Gold equivalent occurrence pairs (pass 2 within-group, plus any pass 3 EQUIVALENT).
    gold_pairs: list[tuple[str, str, frozenset[str]]] = []
    by_group: dict[str, list[str]] = defaultdict(list)
    for o in inp.occurrences:
        by_group[occ_group[o.occurrence_id]].append(o.occurrence_id)
    for gid, ms in by_group.items():
        for a, b in itertools.combinations(sorted(ms), 2):
            gold_pairs.append((a, b, frozenset({f"group:{gid}"})))
    for g, lab in labels.label.items():
        if lab == EQ:
            for a in by_group[g[0]]:
                for b in by_group[g[1]]:
                    gold_pairs.append((a, b, frozenset({f"group:{g[0]}", f"group:{g[1]}"})))
    gold_groups = {lab for _, _, e in gold_pairs for lab in e}
    prop_of = {m: pid for pid, ms in v.propositions.items() for m in ms}
    g2p = {g: p for p, g in ex.pred_gold.items()}
    recall_items = []
    for a, b, extra in gold_pairs:
        pa, pb = g2p.get(a), g2p.get(b)
        if pa is None or pb is None:
            continue
        recall_items.append(
            Item(
                int(prop_of.get(pa) is not None and prop_of.get(pa) == prop_of.get(pb)),
                frozenset({occ_comment[a], occ_comment[b]}),
                extra=extra,
            )
        )
    metrics = [
        Metric(
            "canonical_precision",
            name,
            items,
            {
                "gold_equivalent_pairs": len(gold_pairs),
                "gold_groups": len(gold_groups),
                "predicted_merged_pairs": len(items),
                "predicted_clusters": len(cluster_flags),
                "unmatched_end_pairs": unmatched_end,
                "unlabeled_pairs": unlabeled,
            },
        ),
        Metric(
            "cluster_level_precision",
            name,
            [
                Item(int(0 not in ys), frozenset({f"cluster:{p}"}))
                for p, ys in cluster_flags.items()
            ],
            note="units are predicted clusters; reported, not a gate metric",
        ),
        Metric("canonical_recall", name, recall_items),
    ]
    inspect.sort(key=lambda d: (-d["size"], d["proposition"]))
    return metrics, {"inspection": inspect[:20], "unmatched_end_pairs": unmatched_end}


# Mapping predicted proposition pairs to group pairs


@dataclass
class PairMap:
    groups_of: dict[str, set[str]]  # proposition -> gold groups of its matched members

    @classmethod
    def build(cls, inp: GateInputs, v: pool_mod.VariantInput, ex: Extracted) -> PairMap:
        occ_group = inp.gold.occ_group
        out: dict[str, set[str]] = {}
        for pid, members in v.propositions.items():
            out[pid] = {occ_group[ex.pred_gold[m]] for m in members if m in ex.pred_gold}
        return cls(out)

    def expand(self, a: str, b: str) -> set[GPair]:
        return {
            pool_mod.gpair(x, y)
            for x in self.groups_of.get(a, set())
            for y in self.groups_of.get(b, set())
            if x != y
        }

    def merged(self) -> set[GPair]:
        out: set[GPair] = set()
        for gs in self.groups_of.values():
            out |= {pool_mod.gpair(x, y) for x, y in itertools.combinations(sorted(gs), 2)}
        return out


def predicted_labels(v: pool_mod.VariantInput, pm: PairMap) -> dict[GPair, set[str]]:
    """Group pair -> labels the variant gave it, at its K (as `map_variant` filters)."""
    out: dict[GPair, set[str]] = defaultdict(set)
    for key, label in v.labels.items():
        if label is None:
            continue
        a, b = key.split("|")
        rank = v.ranks.get("issue_filtered", v.ranks.get("embeddings", {})).get(key)
        if v.k is not None and rank is not None and rank > v.k:
            continue
        for g in pm.expand(a, b):
            out[g].add(label)
    return out


def ranks_by_mode(v: pool_mod.VariantInput, pm: PairMap) -> dict[str, dict[GPair, int]]:
    out: dict[str, dict[GPair, int]] = {}
    for mode, ranks in v.ranks.items():
        best: dict[GPair, int] = {}
        for key, r in ranks.items():
            a, b = key.split("|")
            for g in pm.expand(a, b):
                best[g] = min(r, best.get(g, r))
        out[mode] = best
    return out


# Retrieval (FR-5; AC-4)


def retrieval_metrics(
    inp: GateInputs, name: str, v: pool_mod.VariantInput, labels: Labels
) -> tuple[list[Metric], dict[str, Any]]:
    ex = extract(inp, v)
    pm = PairMap.build(inp, v, ex)
    merged = pm.merged()
    extracted_groups = {inp.gold.occ_group[g] for g in ex.pred_gold.values()}
    modes = ranks_by_mode(v, pm)
    relevant = [
        (g, lab, w)
        for g, lab in labels.label.items()
        if lab in RELEVANT and (w := labels.weight.get(g)) is not None
    ]
    reachable = [
        (g, lab, w)
        for g, lab, w in relevant
        if g[0] in extracted_groups and g[1] in extracted_groups
    ]
    s5_relevant = [
        g for g, lab in labels.label.items() if lab in RELEVANT and labels.weight.get(g) is None
    ]
    metrics: list[Metric] = []
    for mode, ranks in sorted(modes.items()):
        for k in K_GRID:

            def found(g: GPair, ranks: dict[GPair, int] = ranks, k: int = k) -> int:
                return int(g in merged or ranks.get(g, 10**9) <= k)

            items = [Item(found(g), group_units(inp, g), w=w) for g, _, w in reachable]
            suffix = f"{mode}.k{k}"
            counts = {
                "relevant_pairs": len(items),
                "comments": len({c for it in items for c in it.units}),
                "relevant_pairs_not_extracted": len(relevant) - len(reachable),
            }
            metrics.append(Metric(f"retrieval_recall.{suffix}", name, items, counts))
            conf = [
                Item(found(g), group_units(inp, g), w=w)
                for g, lab, w in reachable
                if lab in CONFLICT
            ]
            metrics.append(Metric(f"retrieval_recall_conflicts.{suffix}", name, conf))
            n_props = sum(1 for _ in v.propositions)
            same_kind = _same_kind_prop_pairs(v)
            cands = sum(1 for r in v.ranks.get(mode, {}).values() if r <= k)
            metrics.append(
                Metric(
                    f"candidate_efficiency.{suffix}",
                    name,
                    [],
                    {
                        "candidate_pairs": cands,
                        "same_kind_pairs": same_kind,
                        "propositions": n_props,
                    },
                    note="candidate pairs ÷ same-kind proposition pairs; a ratio, not a rate",
                )
            )
            s5_found = sum(found(g) for g in s5_relevant)
            metrics.append(
                Metric(
                    f"retrieval_s5_sensitivity.{suffix}",
                    name,
                    [],
                    {"s5_relevant": len(s5_relevant), "s5_found": s5_found},
                    note="cross-issue sample: raw counts only, never weighted (design §5.3.2)",
                )
            )
            # Occurrence-pair version: each relevant group pair's member pairs, plus pass 2
            # within-group pairs (weight 1).
            occ_items = _occurrence_pair_items(inp, ex, v, reachable, ranks, k)
            metrics.append(Metric(f"retrieval_recall_occurrence_pairs.{suffix}", name, occ_items))
    return metrics, {"relevant_s1_s4": len(relevant), "relevant_s5": len(s5_relevant)}


def _same_kind_prop_pairs(v: pool_mod.VariantInput) -> int:
    kinds: Counter[str] = Counter()
    occ_kind = {o.occurrence_id: o.kind.value for o in v.occurrences}
    for members in v.propositions.values():
        if members:
            kinds[occ_kind.get(members[0], "?")] += 1
    return sum(n * (n - 1) // 2 for n in kinds.values())


def _occurrence_pair_items(
    inp: GateInputs,
    ex: Extracted,
    v: pool_mod.VariantInput,
    reachable: Sequence[tuple[GPair, str, float]],
    ranks: Mapping[GPair, int],
    k: int,
) -> list[Item]:
    del ranks  # occurrence pairs use the proposition ranks directly
    occ_group = inp.gold.occ_group
    occ_comment = {o.occurrence_id: o.comment_id for o in inp.occurrences}
    prop_of = {m: pid for pid, ms in v.propositions.items() for m in ms}
    g2p = {g: p for p, g in ex.pred_gold.items()}
    mode_ranks = v.ranks.get(GATE_MODE) or next(iter(v.ranks.values()), {})
    members: dict[str, list[str]] = defaultdict(list)
    for o in inp.occurrences:
        if o.occurrence_id in g2p:
            members[occ_group[o.occurrence_id]].append(o.occurrence_id)

    def hit(a: str, b: str) -> int:
        pa, pb = prop_of.get(g2p[a]), prop_of.get(g2p[b])
        if pa is None or pb is None:
            return 0
        if pa == pb:
            return 1
        key = f"{pa}|{pb}" if pa < pb else f"{pb}|{pa}"
        return int(mode_ranks.get(key, 10**9) <= k)

    items = []
    for g, _, w in reachable:
        for a in members[g[0]]:
            for b in members[g[1]]:
                items.append(Item(hit(a, b), frozenset({occ_comment[a], occ_comment[b]}), w=w))
    for ms in members.values():
        for a, b in itertools.combinations(sorted(ms), 2):
            items.append(Item(hit(a, b), frozenset({occ_comment[a], occ_comment[b]})))
    return items


# Relationships (FR-6)


def relationship_metrics(
    inp: GateInputs, name: str, v: pool_mod.VariantInput, labels: Labels, elig: set[GPair]
) -> tuple[list[Metric], dict[str, Any]]:
    ex = extract(inp, v)
    pm = PairMap.build(inp, v, ex)
    pred = predicted_labels(v, pm)
    is_c = name in pool_mod.S1_VARIANTS
    dc_items: list[Item] = []
    outside = unlabeled = 0
    false_conflicts: list[str] = []
    for g, labs in sorted(pred.items()):
        if DC not in labs:
            continue
        if g not in elig:
            outside += 1
            continue
        lab = labels.label.get(g)
        w = 1.0 if is_c else labels.weight.get(g)
        if lab is None or w is None:
            unlabeled += 1
            continue
        dc_items.append(Item(int(lab == DC), group_units(inp, g), w=w))
        if lab != DC:
            false_conflicts.append(pair_id(*g))
    rr_items = []
    for g, lab in labels.label.items():
        wg = labels.weight.get(g)
        if lab in CONFLICT and wg is not None:
            rr_items.append(
                Item(int(bool(pred.get(g, set()) & CONFLICT)), group_units(inp, g), w=wg)
            )
    metrics = [
        Metric(
            "direct_conflict_precision",
            name,
            dc_items,
            {"outside_pool_pairs": outside, "unlabeled_pairs": unlabeled},
        ),
        Metric("relationship_recall", name, rr_items),
    ]
    return metrics, {"false_conflict_pairs": false_conflicts}


def conditional_metrics(
    inp: GateInputs, name: str, c: ChainOutput, labels: Labels
) -> tuple[list[Metric], dict[str, Any]]:
    """A pool classifier (B's P1, C's P2): labels by pair ID on the drawn pool, gold text in."""
    by_id = {pair_id(*g): g for g in labels.label}
    rows = []  # (gold, predicted, weight, units)
    for pid, pred in c.labels.items():
        g = by_id[pid]
        w = labels.weight.get(g)
        if w is None:
            continue
        rows.append((labels.label[g], pred, w, group_units(inp, g)))
    metrics: list[Metric] = []
    for lab in DECISIVE:
        prec = [Item(int(gl == lab), u, w=w) for gl, pl, w, u in rows if pl == lab]
        rec = [Item(int(pl == lab), u, w=w) for gl, pl, w, u in rows if gl == lab]
        metrics.append(Metric(f"classification_precision.{lab}", name, prec))
        metrics.append(Metric(f"classification_recall.{lab}", name, rec))
    cov = [Item(int(pl in CONFLICT), u, w=w) for gl, pl, w, u in rows if gl in CONFLICT]
    metrics.append(Metric("conflict_coverage_floor", name, cov, note="proposed floor ≥ 0.5"))
    metrics.append(
        Metric(
            "conditional_direct_conflict_precision",
            name,
            [Item(int(gl == DC), u, w=w) for gl, pl, w, u in rows if pl == DC],
        )
    )
    metrics.append(
        Metric(
            "abstention_rate", name, [Item(int(pl in (IND, None)), u, w=w) for _, pl, w, u in rows]
        )
    )
    raw: dict[str, Counter[str]] = defaultdict(Counter)
    wtd: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for gl, pl, w, _ in rows:
        raw[gl][str(pl)] += 1
        wtd[gl][str(pl)] += w
    return metrics, {
        "confusion_raw": {g: dict(c) for g, c in raw.items()},
        "confusion_weighted": {g: dict(c) for g, c in wtd.items()},
        "on_gold_indeterminate": dict(raw.get(IND, Counter())),
    }


# Rarity (FR-6; design §6.2, §8.1)


def rarity(inp: GateInputs, labels: Labels) -> dict[str, Any]:
    from evidence_mapper.evaluation.uncertainty import wilson_p

    n = len(labels.label)
    x = sum(1 for lab in labels.label.values() if lab in CONFLICT)
    weighted = sum(
        w for g, lab in labels.label.items() if lab in CONFLICT and (w := labels.weight.get(g))
    )
    by_stratum: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for g, lab in labels.label.items():
        s = labels.stratum[g]
        if s.startswith(UNWEIGHTED_STRATUM):
            continue
        by_stratum[s][1] += 1
        by_stratum[s][0] += int(lab in CONFLICT)
    low = high = 0.0
    strata = {}
    for s, (xs, ns) in sorted(by_stratum.items()):
        stratum, _, sub = s.partition(":")
        st = inp.pool.strata[stratum]
        pool_n = (st.sub[sub] if sub else st).pool
        iv = wilson_p(xs / ns, ns) if ns else None
        if iv:
            low += iv[0] * pool_n
            high += iv[1] * pool_n
        strata[s] = {"conflicts": xs, "labeled": ns, "pool": pool_n}
    iv_all = wilson_p(x / n, n) if n else None
    return {
        "conflicts_labeled": x,
        "pairs_labeled": n,
        "per_labeled_pair": x / n if n else None,
        "per_labeled_pair_interval": list(iv_all) if iv_all else None,
        "weighted_estimate_s1_s4": weighted,
        "crude_range_s1_s4": [low, high],
        "strata": strata,
    }


# Everything for T4


def score_t4(inp: GateInputs) -> tuple[list[Metric], dict[str, Any]]:
    labels = Labels.build(inp)
    from evidence_mapper.evaluation.gate_inputs import eligible

    elig = eligible(inp.gold)
    long_comments = {c for c, s in inp.unit_stratum.items() if "long=yes" in s}
    metrics: list[Metric] = []
    detail: dict[str, Any] = {"variants": {}}
    for name, v in sorted(inp.variants.items()):
        d: dict[str, Any] = {}
        ms, dd = extraction_metrics(inp, name, v, long_comments)
        metrics += ms
        d["extraction"] = dd
        ms, dd = canon_metrics(inp, name, v, labels)
        metrics += ms
        d["canonicalization"] = dd
        if v.ranks:
            ms, dd = retrieval_metrics(inp, name, v, labels)
            metrics += ms
            d["retrieval"] = dd
        if v.labels:
            ms, dd = relationship_metrics(inp, name, v, labels, elig)
            metrics += ms
            d["relationships"] = dd
        detail["variants"][name] = d
    for name in POOL_CLASSIFIERS:
        if name in inp.chains:
            ms, dd = conditional_metrics(inp, name, inp.chains[name], labels)
            metrics += ms
            detail["variants"][name] = {"classification": dd}
    detail["rarity"] = rarity(inp, labels)
    detail["gate_run"] = GATE_RUN
    detail["long_attachment_comments"] = sorted(long_comments)
    return metrics, detail
