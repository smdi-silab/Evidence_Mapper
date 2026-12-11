"""Spec 009 T4: holdout scoring readings on a hand-built world (FR-3 to FR-6, AC-2 to AC-4)."""

from types import SimpleNamespace
from typing import Any

import pytest

from evidence_mapper.annotate import pool as pool_mod
from evidence_mapper.annotate.groups import Group
from evidence_mapper.annotate.models import Kind, Locator, Occurrence
from evidence_mapper.evaluation import gate_scores as gs
from evidence_mapper.evaluation.extraction import ScoredItem

# Twelve four-letter words per page; word i starts at character 5 * i.
WORDS = " ".join(f"w{i:03d}" for i in range(12))
PAGES = {("c1", 1): WORDS, ("c2", 1): WORDS, ("c3", 1): WORDS}


def loc(doc: str, first: int, last: int) -> Locator:
    """Words first..last (inclusive) of a page."""
    return Locator(doc_id=doc, page=1, start=5 * first, end=5 * last + 4)


def gold(oid: str, doc: str, first: int, last: int, restate: tuple[int, int] | None = None) -> Any:
    return Occurrence.model_construct(
        occurrence_id=oid,
        comment_id=doc,
        kind=Kind.claim,
        spans=[loc(doc, first, last)],
        restatement_spans=[[loc(doc, *restate)]] if restate else [],
    )


def pred(oid: str, doc: str, first: int, last: int) -> ScoredItem:
    return ScoredItem(
        occurrence_id=oid, comment_id=doc, kind=Kind.claim, spans=[loc(doc, first, last)]
    )


def world(occs: list[Any], groups: list[Group], pool: pool_mod.PoolFile | None = None) -> Any:
    return SimpleNamespace(
        occurrences=occs,
        pages=PAGES,
        comment_ids=["c1", "c2", "c3"],
        gold=pool_mod.Gold.build(groups, occs),
        pool=pool,
        unit_stratum={},
    )


def variant(preds: list[ScoredItem], props: dict[str, list[str]] | None = None, **kw: Any) -> Any:
    return pool_mod.VariantInput(
        variant="C",
        occurrences=preds,
        propositions=props or {p.occurrence_id: [p.occurrence_id] for p in preds},
        ranks=kw.get("ranks", {}),
        k=kw.get("k"),
        labels=kw.get("labels", {}),
    )


def _metric(ms: list[gs.Metric], name: str) -> gs.Metric:
    return next(m for m in ms if m.name == name)


def test_ac2_extraction_hand_computed() -> None:
    """AC-2: recall, precision with duplicates excluded (both rules), and error counts."""
    occs = [gold("g1", "c1", 0, 3), gold("g2", "c1", 5, 7, restate=(9, 11))]
    groups = [
        Group(group_id=f"G{o.occurrence_id}", issue="i", kind=Kind.claim, members=[o.occurrence_id])
        for o in occs
    ]
    inp = world(occs, groups)
    preds = [
        pred("p1", "c1", 0, 3),  # matches g1
        pred("p1r", "c1", 0, 3),  # exact repeat of p1
        pred("p3", "c1", 9, 11),  # restates g2: duplicate (design §6.1)
        pred("p4", "c2", 0, 2),  # invented
    ]
    ms, detail = gs.extraction_metrics(inp, "C", variant(preds), set())
    rec = _metric(ms, "extraction_recall")
    assert (sum(i.y for i in rec.items), len(rec.items)) == (1, 2)
    prec = _metric(ms, "extraction_precision")
    assert (sum(i.y for i in prec.items), len(prec.items)) == (1, 2)  # p1, p4
    assert len(_metric(ms, "extraction_precision.repeats_only").items) == 3
    assert len(_metric(ms, "extraction_precision.restatements_only").items) == 3
    assert detail["errors"]["missed"] == 1 and detail["errors"]["invented"] == 1
    assert detail["errors"]["duplicate_repeats"] == 1
    assert detail["errors"]["duplicate_restatements"] == 1


def _canon_world() -> Any:
    occs = [
        gold("a1", "c1", 0, 2),
        gold("a2", "c2", 0, 2),  # same group as a1
        gold("b1", "c3", 0, 2),  # other group, labeled
        gold("x1", "c1", 6, 8),  # same comment as a1, other group
    ]
    groups = [
        Group(group_id="GA", issue="i", kind=Kind.claim, members=["a1", "a2"]),
        Group(group_id="GB", issue="i", kind=Kind.claim, members=["b1"]),
        Group(group_id="GX", issue="i", kind=Kind.claim, members=["x1"]),
    ]
    return world(occs, groups)


def test_ac3_canon_within_group_cross_group_unmatched() -> None:
    """AC-3: within one gold group → EQUIVALENT; across groups → the pass 3 label; same
    comment across groups → not equivalent; an unmatched end → left out and counted."""
    inp = _canon_world()
    preds = [
        pred("pa1", "c1", 0, 2),
        pred("pa2", "c2", 0, 2),
        pred("pb1", "c3", 0, 2),
        pred("px1", "c1", 6, 8),
        pred("pz", "c3", 9, 11),  # matches nothing
    ]
    v = variant(preds, {"P": ["pa1", "pa2", "pb1", "px1", "pz"]})
    labels = gs.Labels(
        label={("GA", "GB"): "RELATED_COMPATIBLE"}, weight={("GA", "GB"): 1.0}, stratum={}
    )
    ms, detail = gs.canon_metrics(inp, "C", v, labels)
    m = _metric(ms, "canonical_precision")
    # pairs among the 4 matched: (pa1,pa2)=1, (pa1,pb1)=0 labeled, (pa1,px1)=0 same comment,
    # (pa2,pb1)=0 labeled, (pa2,px1)=0 GA-GX unlabeled → left out, (pb1,px1) unlabeled → out
    assert len(m.items) == 4 and sum(i.y for i in m.items) == 1
    assert m.counts["unmatched_end_pairs"] == 4
    assert m.counts["unlabeled_pairs"] == 2
    assert m.counts["gold_equivalent_pairs"] == 1


def test_ac4_weighted_rate_and_s5_excluded() -> None:
    """AC-4: weights are pool ÷ drawn per (sub-)stratum, S5 is never weighted, raw counts stay."""
    pf = pool_mod.PoolFile(
        set_id="s",
        seed=1,
        comments=3,
        groups_sha256="",
        step7_sha256="",
        caps={},
        same_comment_dropped=0,
        variants={},
        strata={
            "S1": pool_mod.Stratum(pool=2, drawn=2),
            "S3": pool_mod.Stratum(
                pool=50, drawn=2, sub={"rank1-5": pool_mod.Stratum(pool=40, drawn=2)}
            ),
            "S5": pool_mod.Stratum(pool=1000, drawn=1),
        },
        pairs=[],
    )
    assert gs.stratum_weight(pf, "S1", None) == 1.0
    assert gs.stratum_weight(pf, "S3", "rank1-5") == 20.0
    assert gs.stratum_weight(pf, "S5", None) is None

    inp = _canon_world()
    inp.pool = pf
    preds = [pred("pa1", "c1", 0, 2), pred("pb1", "c3", 0, 2), pred("px1", "c1", 6, 8)]
    v = variant(preds, ranks={"issue_filtered": {"pa1|pb1": 3, "pa1|px1": 30}}, k=20)
    labels = gs.Labels(
        label={("GA", "GB"): "RELATED_COMPATIBLE", ("GA", "GX"): "RELATED_COMPATIBLE"},
        weight={("GA", "GB"): 20.0, ("GA", "GX"): None},  # GA-GX sits in S5
        stratum={("GA", "GB"): "S3:rank1-5", ("GA", "GX"): "S5"},
    )
    ms, detail = gs.retrieval_metrics(inp, "C", v, labels)
    m = _metric(ms, "retrieval_recall.issue_filtered.k20")
    assert len(m.items) == 1 and m.items[0].w == pytest.approx(20.0) and m.items[0].y == 1
    s5 = _metric(ms, "retrieval_s5_sensitivity.issue_filtered.k20")
    assert s5.counts == {"s5_relevant": 1, "s5_found": 0}
