"""Spec 007 T8: dev scoring against hand-worked values (FR-12, AC-7) and score reports
(AC-10)."""

import json
import subprocess

import pytest
from fake_annotation import AnnEnv
from test_runs_manifest import build_manifest

from evidence_mapper.annotate.models import Kind, Locator, PairLabel, PairSource
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation import pairs as pairs_mod
from evidence_mapper.evaluation.canon import gold_equivalent_pairs, score_canon
from evidence_mapper.evaluation.extraction import ScoredItem, aggregate, score_extraction
from evidence_mapper.evaluation.pairs import score_pairs
from evidence_mapper.evaluation.recall_k import recall_at_k, relevant_pairs, stratum_of
from evidence_mapper.evaluation.wilson import Rate, WeightedRate, wilson
from evidence_mapper.runs.manifest import RunManifestError, load_manifest, write_manifest
from evidence_mapper.runs.report import (
    BANNER,
    attach_reports,
    summary_lines,
    write_report,
)

# Extraction (AM-02)

TEXT = "aa bb cc dd ee ff gg hh ii jj"  # token starts: 0 3 6 9 12 15 18 21 24 27
PAGE = ("C1", 1)


def item(
    oid: str, start: int, end: int, kind: Kind = Kind.claim, comment: str = "C1"
) -> ScoredItem:
    return ScoredItem(
        occurrence_id=oid,
        comment_id=comment,
        kind=kind,
        spans=[Locator(doc_id=comment, page=1, start=start, end=end)],
    )


GOLD = [item("g1", 0, 8), item("g2", 12, 20), item("g3", 24, 29)]
PRED = [
    item("p1", 0, 8),  # matches g1
    item("p2", 12, 17, Kind.recommendation),  # matches g2 (2/3), wrong kind
    item("p3", 0, 8),  # duplicate of p1
    item("p4", 21, 23),  # "hh": no gold, invented
    item("p5", 9, 26),  # dd..ii: overlaps g2 and g3, unmatched: bad span and merged
]


def test_ac7_extraction_counts() -> None:
    results = score_extraction(GOLD, PRED, {PAGE: TEXT}, ["C1", "C2"])
    s = aggregate(results)
    assert (s.recall.x, s.recall.n) == (2, 3)
    assert (s.precision.x, s.precision.n) == (2, 4)  # 5 predictions - 1 duplicate
    assert (s.kind_accuracy.x, s.kind_accuracy.n) == (1, 2)
    assert s.errors == {
        "missed": 1,
        "invented": 1,
        "bad_span": 1,
        "merged": 1,
        "split": 1,
        "wrong_kind": 1,
    }
    c1 = results[0]
    assert c1.matched == [("g1", "p1"), ("g2", "p2")]
    assert (c1.missed, c1.invented, c1.bad_span) == (["g3"], ["p4"], ["p5"])
    assert (c1.merged, c1.split, c1.wrong_kind, c1.duplicate_ids) == (
        ["p5"],
        ["g2"],
        ["p2"],
        ["p3"],
    )
    assert s.comments == 2


def test_ac7_extraction_without_some_comments() -> None:
    results = score_extraction(GOLD, PRED, {PAGE: TEXT}, ["C1"])
    s = aggregate(results, exclude=["C1"])
    assert (s.recall.n, s.precision.n, s.comments) == (0, 0, 0)
    assert s.recall.p is None


# Canonicalization


def test_ac7_canon_pairwise() -> None:
    groups = {"G1": ["o1", "o2", "o3"], "G2": ["o4", "o5"], "G3": ["o6"]}
    comment_of = {"o1": "A", "o2": "A", "o3": "B", "o4": "B", "o5": "C", "o6": "C"}
    gold = gold_equivalent_pairs(groups, [("G2", "G3")], comment_of)
    assert len(gold) == 6
    identity = {o: o for o in comment_of}
    s = score_canon([["o1", "o2"], ["o3", "o4"], ["o5", "o6"]], gold, identity)
    assert (s.precision.x, s.precision.n) == (2, 3)
    assert (s.recall.x, s.recall.n) == (2, 6)
    assert s.f1 == pytest.approx(4 / 9)
    cross = next(p for p in s.gold_pairs if (p.a, p.b) == ("o5", "o6"))
    assert cross.groups == ("G2", "G3") and cross.comments == ("C",)


def test_canon_unmatched_ends() -> None:
    gold = gold_equivalent_pairs({"G": ["g1", "g2"]}, [], {"g1": "A", "g2": "A"})
    s = score_canon([["p1", "p2", "p3"]], gold, {"p1": "g1", "p2": "g2"})
    # p1-p2 is gold-equivalent; p1-p3 and p2-p3 have an unmatched end
    assert (s.precision.x, s.precision.n) == (1, 3)
    assert (s.recall.x, s.recall.n) == (1, 1)


# Recall@K


STRATA = {
    "recommendation": (100, 10),
    "claim_within_issue": (30, 10),
    "claim_cross_issue": (1000, 2),
}


def test_ac7_weighted_recall_at_k() -> None:
    rec, claim = Kind.recommendation, Kind.claim
    labeled = [
        ("a", "b", rec, PairSource.within_issue, PairLabel.RELATED_COMPATIBLE),
        ("c", "d", rec, PairSource.cross_issue_recommendation, PairLabel.DIRECT_CONFLICT),
        ("e", "f", claim, PairSource.within_issue, PairLabel.EQUIVALENT),
        ("u", "v", claim, PairSource.within_issue, PairLabel.UNRELATED),
        ("g", "h", claim, PairSource.random_cross_issue, PairLabel.RELATED_COMPATIBLE),
    ]
    relevant = relevant_pairs(labeled, STRATA, within_group=[("x", "y"), ("x", "z")])
    assert len(relevant) == 6
    r = recall_at_k(
        10, relevant, candidates=[("b", "a"), ("g", "h")], same_cluster=[("e", "f"), ("x", "y")]
    )
    # main: x-y 1 (hit), x-z 1, a-b 10 (hit), c-d 10, e-f 3 (hit) -> 14 / 25
    assert (r.weighted.weighted_x, r.weighted.weighted_n) == (14, 25)
    assert r.weighted.p == pytest.approx(0.56)
    assert (r.weighted.raw.x, r.weighted.raw.n) == (3, 5)
    assert (r.conflicts.x, r.conflicts.n) == (0, 1)
    assert (r.cross_issue.x, r.cross_issue.n) == (1, 1)  # never weighted
    assert (r.by_stratum["recommendation"].x, r.by_stratum["recommendation"].n) == (1, 2)


def test_stratum_of_matches_the_cap() -> None:
    assert (
        stratum_of(Kind.recommendation, PairSource.cross_issue_recommendation) == "recommendation"
    )
    assert stratum_of(Kind.claim, PairSource.within_issue) == "claim_within_issue"
    assert stratum_of(Kind.claim, PairSource.random_cross_issue) == "claim_cross_issue"


# Pair labels


def test_ac7_conditional_pair_scores(monkeypatch: pytest.MonkeyPatch) -> None:
    L = PairLabel
    gold = {
        "p1": L.EQUIVALENT,
        "p2": L.RELATED_COMPATIBLE,
        "p3": L.RELATED_COMPATIBLE,
        "p4": L.DIRECT_CONFLICT,
        "p5": L.UNRELATED,
        "p6": L.INDETERMINATE,
        "p7": L.RELATED_COMPATIBLE,
    }
    pred = {
        "p1": L.EQUIVALENT,
        "p2": L.RELATED_COMPATIBLE,
        "p3": L.INDETERMINATE,
        "p4": L.RELATED_COMPATIBLE,
        "p5": L.DIRECT_CONFLICT,
        "p6": L.UNRELATED,
        "p7": None,
    }
    s = score_pairs(gold, pred)
    rc = s.labels["RELATED_COMPATIBLE"]
    assert (rc.precision.x, rc.precision.n, rc.recall.x, rc.recall.n) == (1, 2, 1, 3)
    assert rc.f1 == pytest.approx(0.4)
    assert s.false_direct_conflicts == 1
    assert (s.direct_conflict_precision.x, s.direct_conflict_precision.n) == (0, 1)
    assert (s.conflict_coverage.x, s.conflict_coverage.n) == (0, 1)
    assert (s.abstention.x, s.abstention.n) == (1, 7)
    assert s.missing == 1
    assert s.on_gold_indeterminate == {"UNRELATED": 1}
    assert s.confusion["RELATED_COMPATIBLE"] == {
        "RELATED_COMPATIBLE": 1,
        "INDETERMINATE": 1,
        "missing": 1,
    }
    assert s.macro_f1 is None  # no label has 30 gold pairs
    monkeypatch.setattr(pairs_mod, "MACRO_MIN_GOLD", 1)
    s1 = score_pairs(gold, pred)
    assert s1.macro_labels == ["EQUIVALENT", "DIRECT_CONFLICT", "RELATED_COMPATIBLE", "UNRELATED"]
    assert s1.macro_f1 == pytest.approx((1.0 + 0.0 + 0.4 + 0.0) / 4)


# Wilson


def test_ac7_wilson() -> None:
    low, high = wilson(2, 400)  # type: ignore[misc]
    assert (round(low, 4), round(high, 4)) == (0.0014, 0.018)  # design §4.3: 0.14% to 1.8%
    assert round(wilson(0, 10)[1], 3) == 0.278  # type: ignore[index]  # design §5.3.2
    assert wilson(0, 0) is None
    r = Rate.of(1, 195)
    assert (round(r.low, 4), round(r.high, 4)) == (0.0009, 0.0285)  # type: ignore[arg-type]  # design: 0.09% to 2.8%
    w = WeightedRate.of([(True, 2.0), (False, 3.0)])
    assert (w.weighted_x, w.weighted_n, w.p) == (2.0, 5.0, 0.4)


# Reports (AC-10)


def test_ac10_report_gitignored_hash_in_manifest_no_score_on_stdout(ann_env: AnnEnv) -> None:
    manifest = build_manifest(ann_env)
    write_manifest(ann_env.data_dir, manifest)
    scores = {"recall": {"x": 7, "n": 9, "p": 0.777777123}}
    hashes = write_report(ann_env.data_dir, manifest.run_id, "e1-score", scores)
    attach_reports(ann_env.data_dir, manifest.run_id, hashes)

    work = ann_env.data_dir / "work" / "runs" / manifest.run_id
    assert sorted(p.name for p in work.iterdir()) == ["e1-score.json", "e1-score.md"]
    assert json.loads((work / "e1-score.json").read_text())["banner"] == BANNER
    assert BANNER in (work / "e1-score.md").read_text()
    assert load_manifest(ann_env.data_dir, manifest.run_id).reports == {
        **manifest.reports,
        **hashes,
    }
    committed = (ann_env.data_dir / "manifests" / "runs" / f"{manifest.run_id}.json").read_text()
    assert "0.777777123" not in committed

    rel = f"data/work/runs/{manifest.run_id}/e1-score.json"
    ignored = subprocess.run(["git", "check-ignore", "-q", rel], cwd=REPO_ROOT, check=False)
    assert ignored.returncode == 0, f"{rel} isn't gitignored"

    shown = "\n".join(summary_lines(ann_env.data_dir, manifest.run_id, hashes))
    assert "0.777" not in shown and "recall" not in shown and "7 / 9" not in shown
    assert manifest.run_id in shown and "e1-score.json" in shown

    # Append-only: the same hashes again are fine; a changed report is refused.
    attach_reports(ann_env.data_dir, manifest.run_id, hashes)
    with pytest.raises(RunManifestError, match="never replaced"):
        attach_reports(ann_env.data_dir, manifest.run_id, {"e1-score.json": "0" * 64})
