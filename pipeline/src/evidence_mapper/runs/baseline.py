"""Variant A runs on dev (spec 007 FR-7, FR-12, FR-13; plan R3, R4, R5). No model calls.

- `tune_r3`: lexicon v1's cue statistics over dev30, lexicon v2 by R3's rule (written as a
  committed file), and both scored; options for `run select R3`.
- `tune_r4`: τ_eq grid, complete-linkage clustering of gold dev30 occurrences (embedded on
  their span text: A has no normalized statements); options for `run select R4`.
- `tune_r5`: τ_r grid at the chosen τ_eq, rule labels on dev30's labeled group pairs against
  a named pass 3 label set; options for `run select R5`.
- `run_end_to_end`: A on the dev comments with a given lexicon, τ_eq, τ_r and K; extraction
  scored (reported, not used to choose).

**Readings fixed before any run (2026-12-09).**
- R3 cue precision is computed over A's sentences that AM-02 matches to a gold occurrence
  (kind is only defined there): precision = matched sentences with the cue whose gold kind
  is recommendation ÷ matched sentences with the cue. "Appears in a gold recommendation span"
  uses the same cue matcher on the span's text. Candidate tokens are the word tokens of gold
  recommendation spans.
- Sentences don't depend on the lexicon, so v1 and v2 have the same matches and recall; the
  deciding metric, kind accuracy, is what changes.
- R4's gold equivalent pairs are dev30's within-group pairs plus pass 3 `EQUIVALENT` group
  pairs. Neither pass 3 label set has any `EQUIVALENT`, which is checked, so R4 doesn't depend
  on which set is the pass 3 target. Evidence units are gold groups.
- R5's evidence units are comments: each gold `RELATED_COMPATIBLE` pair counts once under each
  distinct comment its two groups touch. A group's vector is the normalized mean of its
  members' vectors; its text for the mismatch rules is its members' quotes joined.

Score reports go only to the gitignored work dir, with hashes in the committed manifests
(FR-12); the terminal shows run IDs and paths.
"""

from __future__ import annotations

import json
import math
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evidence_mapper import __version__
from evidence_mapper.annotate import ls_import, pass3_adjudicate
from evidence_mapper.annotate.inputs import AnnotateError, IssueList, RubricInfo
from evidence_mapper.annotate.models import Kind, PairLabel, PairLabelRecord
from evidence_mapper.annotate.tasks import BuiltTask, page_texts
from evidence_mapper.canonicalization.embed_cluster import LINKAGE, cluster
from evidence_mapper.classification import rules
from evidence_mapper.evaluation.canon import gold_equivalent_pairs, score_canon
from evidence_mapper.evaluation.extraction import (
    CommentExtraction,
    ScoredItem,
    aggregate,
    score_extraction,
)
from evidence_mapper.evaluation.pairs import score_pairs
from evidence_mapper.extraction import baseline as base
from evidence_mapper.retrieval.embed import Embedder, Vector
from evidence_mapper.retrieval.topk import RetrievalItem, candidates_by_k
from evidence_mapper.runs.design import DesignInfo
from evidence_mapper.runs.dev_items import DevGold
from evidence_mapper.runs.guard import DevSelection
from evidence_mapper.runs.manifest import (
    CallStats,
    CodeInfo,
    CostInfo,
    ModelInfo,
    RunManifest,
    Timings,
    inputs_for,
    make_run_id,
    run_work_dir,
    write_manifest,
)
from evidence_mapper.runs.report import attach_reports, write_report
from evidence_mapper.runs.select import (
    R3_V1,
    R4_GRID,
    R5_DEFAULT,
    CueStats,
    Guard,
    Metric,
    OptionScores,
    r3_lexicon_v2,
    r5_grid,
)
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import git_info
from evidence_mapper.split.text import Freeze

VARIANT = "A"
DEFAULT_TAU_EQ = 0.85
DEFAULT_K = 20


@dataclass
class DevContext:
    data_dir: Path
    freeze: Freeze
    index: SplitIndex
    selection: DevSelection
    tasks: list[BuiltTask]
    gold: DevGold
    rubric: RubricInfo
    issues: IssueList
    design: DesignInfo

    @property
    def pages(self) -> dict[tuple[str, int], str]:
        out: dict[tuple[str, int], str] = {}
        for cid in self.selection.comment_ids:
            out.update(page_texts(self.freeze, cid))
        return out


# Helpers


def _gold_items(gold: DevGold) -> list[ScoredItem]:
    return [
        ScoredItem(
            occurrence_id=o.occurrence_id, comment_id=o.comment_id, kind=o.kind, spans=o.spans
        )
        for o in gold.occurrences.values()
    ]


def _pred_items(preds: Sequence[base.BaselineOccurrence]) -> list[ScoredItem]:
    return [
        ScoredItem(
            occurrence_id=p.occurrence_id, comment_id=p.comment_id, kind=p.kind, spans=p.spans
        )
        for p in preds
    ]


def _normalize(v: Sequence[float]) -> Vector:
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n else list(v)


def _mean(vectors: Sequence[Vector]) -> Vector:
    return _normalize([sum(col) / len(vectors) for col in zip(*vectors, strict=True)])


def extract_all(
    ctx: DevContext, lexicon: base.Lexicon
) -> tuple[list[base.BaselineOccurrence], base.SentenceCounts]:
    preds: list[base.BaselineOccurrence] = []
    counts = base.SentenceCounts()
    for task in ctx.tasks:
        found, c = base.extract(task, lexicon)
        preds += found
        counts = counts.add(c)
    return preds, counts


def _extraction(
    ctx: DevContext, preds: list[base.BaselineOccurrence], pages: dict[tuple[str, int], str]
) -> list[CommentExtraction]:
    return score_extraction(
        _gold_items(ctx.gold), _pred_items(preds), pages, list(ctx.selection.comment_ids)
    )


def _r3_option(name: str, results: list[CommentExtraction], gold_n: int) -> OptionScores:
    agg = aggregate(results)
    return OptionScores(
        name=name,
        deciding=Metric(
            value=agg.kind_accuracy.p,
            n=agg.kind_accuracy.n,
            units={r.comment_id: len(r.matched) for r in results if r.matched},
            unit_kind="comment",
        ),
        guards={"extraction_recall": Guard(value=agg.recall.p or 0.0, n=gold_n, kind="margin")},
    )


# R3


def cue_stats(
    ctx: DevContext,
    preds: list[base.BaselineOccurrence],
    results: list[CommentExtraction],
    candidates: set[str],
) -> dict[str, CueStats]:
    task_text = {t.record.comment_id: t.text for t in ctx.tasks}
    pred_by_id = {p.occurrence_id: p for p in preds}
    matched = []  # (sentence tokens, gold kind)
    for r in results:
        for gid, pid in r.matched:
            p = pred_by_id[pid]
            text = task_text[p.comment_id][p.task_start : p.task_end]
            matched.append((base.tokens(text), ctx.gold.occurrences[gid].kind))
    rec_spans = [
        base.tokens(ctx.gold.quotes[oid])
        for oid, o in ctx.gold.occurrences.items()
        if o.kind == Kind.recommendation
    ]
    out: dict[str, CueStats] = {}
    for t in sorted(candidates):
        hits = [kind for toks, kind in matched if base.cue_matches(t, toks)]
        out[t] = CueStats(
            rec_spans=sum(1 for toks in rec_spans if base.cue_matches(t, toks)),
            sentences=len(hits),
            precision=(sum(1 for k in hits if k == Kind.recommendation) / len(hits))
            if hits
            else 0.0,
        )
    return out


@dataclass
class TuneResult:
    run_id: str
    report_hashes: dict[str, str]
    notes: list[str]


def tune_r3(ctx: DevContext, now: Callable[[], datetime] | None = None) -> TuneResult:
    now = now or (lambda: datetime.now(UTC))
    started, t0 = now(), time.monotonic()
    v1 = base.load_lexicon("v1")
    if sorted(v1.cues) != sorted(R3_V1):
        raise AnnotateError("lexicon v1 isn't plan R3's list")
    pages = ctx.pages
    preds1, counts = extract_all(ctx, v1)
    res1 = _extraction(ctx, preds1, pages)
    rec_tokens = {
        t
        for oid, o in ctx.gold.occurrences.items()
        if o.kind == Kind.recommendation
        for t in base.tokens(ctx.gold.quotes[oid])
    }
    stats = cue_stats(ctx, preds1, res1, rec_tokens | set(v1.cues))
    added, removed = r3_lexicon_v2(tuple(v1.cues), stats)
    notes = [f"R3 rule: {len(added)} cues added, {len(removed)} removed"]
    options = [_r3_option("v1", res1, len(ctx.gold.occurrences))]
    lexicons = {"v1": v1}
    results = {"v1": res1}
    if added or removed:
        cues = sorted((set(v1.cues) - set(removed)) | set(added))
        try:
            v2 = base.load_lexicon("v2")
            if sorted(v2.cues) != cues:
                raise AnnotateError("lexicon v2 exists and differs from R3's rule")
        except FileNotFoundError:
            v2 = base.write_lexicon(
                base.Lexicon(
                    version="v2",
                    cues=cues,
                    source=f"plan 007 R3 tuning round from v1: added {added}, removed {removed}",
                )
            )
        preds2, _ = extract_all(ctx, v2)
        results["v2"] = _extraction(ctx, preds2, pages)
        options.append(_r3_option("v2", results["v2"], len(ctx.gold.occurrences)))
        lexicons["v2"] = v2
    else:
        notes.append("the rule changes nothing: v1 stands without a comparison")
    run_id = make_run_id("baseline-r3", "lexicon", started)
    hashes = _finish(
        ctx,
        run_id,
        "baseline-r3",
        started,
        t0,
        now,
        versions={
            **base.versions(),
            **{f"lexicon_{k}": f"{k}:{v.sha256}" for k, v in lexicons.items()},
        },
        counts={**counts.model_dump(), "predictions_v1": len(preds1)},
        scores={
            "selection": {"R3": [o.model_dump(mode="json") for o in options]},
            "cue_stats": {k: v.model_dump() for k, v in stats.items()},
            "added": added,
            "removed": removed,
            "extraction": {k: aggregate(r).model_dump(mode="json") for k, r in results.items()},
        },
        notes="; ".join(notes),
    )
    return TuneResult(run_id, hashes, notes)


# R4


def pass3_annotators(data_dir: Path, set_id: str) -> list[str]:
    """Every annotator with raw pass 3 labels for the set."""
    suffix = ".pass3.pair_labels.jsonl"
    raw = ls_import.raw_dir(data_dir, set_id)
    return sorted(p.name[: -len(suffix)] for p in raw.glob(f"*{suffix}"))


def _no_equivalent_labels(ctx: DevContext) -> None:
    for who in pass3_annotators(ctx.data_dir, ctx.gold.set_id):
        for r in load_pass3(ctx.data_dir, ctx.gold.set_id, who):
            if r.label == PairLabel.EQUIVALENT:
                raise AnnotateError(
                    f"{who} labeled a pass 3 pair EQUIVALENT: R4's gold pairs then depend on "
                    "the pass 3 target, which isn't settled"
                )


def tune_r4(
    ctx: DevContext, embedder: Embedder, now: Callable[[], datetime] | None = None
) -> TuneResult:
    now = now or (lambda: datetime.now(UTC))
    started, t0 = now(), time.monotonic()
    _no_equivalent_labels(ctx)
    oids = sorted(ctx.gold.occurrences)
    vectors = embedder.embed([ctx.gold.quotes[o] for o in oids])
    items = [(o, ctx.gold.occurrences[o].kind, v) for o, v in zip(oids, vectors, strict=True)]
    groups = {g.group_id or "": g.members for g in ctx.gold.groups.groups}
    comment_of = {o: ctx.gold.occurrences[o].comment_id for o in oids}
    gold_pairs = gold_equivalent_pairs(groups, [], comment_of)
    units = Counter(p.groups[0] for p in gold_pairs)
    options, by_tau = [], {}
    for tau in R4_GRID:
        clusters = cluster(items, tau)
        s = score_canon(clusters, gold_pairs, {o: o for o in oids})
        by_tau[f"{tau:.2f}"] = s.model_dump(mode="json", exclude={"predicted_pairs", "found"})
        options.append(
            OptionScores(
                name=f"{tau:.2f}",
                deciding=Metric(
                    value=s.f1, n=len(gold_pairs), units=dict(units), unit_kind="group"
                ),
            )
        )
    run_id = make_run_id("baseline-r4", "tau-eq", started)
    hashes = _finish(
        ctx,
        run_id,
        "baseline-r4",
        started,
        t0,
        now,
        versions={"embedder": f"{embedder.info.name}@{embedder.info.revision}", "linkage": LINKAGE},
        counts={"gold_occurrences": len(oids), "gold_equivalent_pairs": len(gold_pairs)},
        scores={"selection": {"R4": [o.model_dump(mode="json") for o in options]}, "canon": by_tau},
        notes="R4 on gold dev30 occurrences, span text embedded; within kind, across issues",
    )
    return TuneResult(run_id, hashes, [])


# R5


def load_pass3(data_dir: Path, set_id: str, annotator: str) -> list[PairLabelRecord]:
    path = ls_import.raw_path(data_dir, set_id, annotator, 3, "pair_labels")
    if not path.is_file():
        raise AnnotateError(f"No pass 3 labels from {annotator} for {set_id}")
    return [PairLabelRecord.model_validate_json(x) for x in path.read_text().splitlines() if x]


def group_vectors(ctx: DevContext, embedder: Embedder) -> tuple[dict[str, Vector], dict[str, str]]:
    oids = sorted(ctx.gold.occurrences)
    vec = dict(zip(oids, embedder.embed([ctx.gold.quotes[o] for o in oids]), strict=True))
    vectors, texts = {}, {}
    for g in ctx.gold.groups.groups:
        gid = g.group_id or ""
        vectors[gid] = _mean([vec[m] for m in g.members])
        texts[gid] = " ".join(ctx.gold.quotes[m] for m in g.members)
    return vectors, texts


def tune_r5(
    ctx: DevContext,
    embedder: Embedder,
    tau_eq: float,
    pair_target: str,
    now: Callable[[], datetime] | None = None,
) -> TuneResult:
    now = now or (lambda: datetime.now(UTC))
    started, t0 = now(), time.monotonic()
    records = (
        pass3_adjudicate.load_target(ctx.data_dir, ctx.gold.set_id)
        if pair_target == pass3_adjudicate.ANNOTATOR
        else load_pass3(ctx.data_dir, ctx.gold.set_id, pair_target)
    )
    target = {r.pair_id: r.label for r in records}
    pairs = {p.pair_id: p for p in ctx.gold.pairs.pairs}
    if set(target) != set(pairs):
        raise AnnotateError(f"{pair_target}'s labels don't cover exactly the set's pairs")
    vectors, texts = group_vectors(ctx, embedder)
    group_comments = {
        g.group_id or "": {ctx.gold.occurrences[m].comment_id for m in g.members}
        for g in ctx.gold.groups.groups
    }
    units: Counter[str] = Counter()
    for pid, lab in target.items():
        if lab == PairLabel.RELATED_COMPATIBLE:
            p = pairs[pid]
            units.update(group_comments[p.a] | group_comments[p.b])
    n_rc = sum(1 for lab in target.values() if lab == PairLabel.RELATED_COMPATIBLE)
    cos = {
        pid: sum(x * y for x, y in zip(vectors[p.a], vectors[p.b], strict=True))
        for pid, p in pairs.items()
    }
    options, detail = [], {}
    grid = r5_grid(tau_eq)
    for tau_r in grid:
        pred = {
            pid: rules.label(cos[pid], texts[p.a], texts[p.b], tau_eq, tau_r)
            for pid, p in pairs.items()
        }
        s = score_pairs(target, pred)
        detail[f"{tau_r:.2f}"] = s.model_dump(mode="json")
        options.append(
            OptionScores(
                name=f"{tau_r:.2f}",
                deciding=Metric(
                    value=s.labels[PairLabel.RELATED_COMPATIBLE.value].f1,
                    n=n_rc,
                    units=dict(units),
                    unit_kind="comment",
                ),
            )
        )
    run_id = make_run_id("baseline-r5", "tau-r", started)
    hashes = _finish(
        ctx,
        run_id,
        "baseline-r5",
        started,
        t0,
        now,
        versions={
            "embedder": f"{embedder.info.name}@{embedder.info.revision}",
            "rules": rules.RULES_VERSION,
            "pass3_target": pair_target,
        },
        thresholds={"tau_eq": tau_eq, "tau_r_default": R5_DEFAULT},
        counts={"pairs": len(pairs), "gold_related_compatible": n_rc},
        scores={"selection": {"R5": [o.model_dump(mode="json") for o in options]}, "pairs": detail},
        notes=f"R5 on dev30's labeled group pairs; pass 3 target: {pair_target}",
    )
    return TuneResult(run_id, hashes, [])


# End to end


def run_end_to_end(
    ctx: DevContext,
    embedder: Embedder,
    lexicon: base.Lexicon,
    tau_eq: float,
    tau_r: float,
    k: int,
    now: Callable[[], datetime] | None = None,
) -> TuneResult:
    """A on the dev comments. Outputs (IDs, kinds, offsets, clusters, labels) go to the work
    dir; extraction is scored and reported, never used to choose."""
    now = now or (lambda: datetime.now(UTC))
    started, t0 = now(), time.monotonic()
    preds, counts = extract_all(ctx, lexicon)
    task_text = {t.record.comment_id: t.text for t in ctx.tasks}
    texts = {p.occurrence_id: task_text[p.comment_id][p.task_start : p.task_end] for p in preds}
    vectors = dict(zip(texts, embedder.embed(list(texts.values())), strict=True))
    clusters = cluster([(p.occurrence_id, p.kind, vectors[p.occurrence_id]) for p in preds], tau_eq)
    kind_of = {p.occurrence_id: p.kind for p in preds}
    canon = {f"c{n:04d}": members for n, members in enumerate(clusters, start=1)}
    canon_vec = {cid: _mean([vectors[m] for m in ms]) for cid, ms in canon.items()}
    canon_text = {cid: " ".join(texts[m] for m in ms) for cid, ms in canon.items()}
    items = [
        RetrievalItem(item_id=cid, kind=kind_of[ms[0]], issues=frozenset(), vector=canon_vec[cid])
        for cid, ms in canon.items()
    ]
    cands = sorted(candidates_by_k(items, "embeddings", ks=(k,))[k])
    labels = {
        f"{a}|{b}": rules.label(
            sum(x * y for x, y in zip(canon_vec[a], canon_vec[b], strict=True)),
            canon_text[a],
            canon_text[b],
            tau_eq,
            tau_r,
        ).value
        for a, b in cands
    }
    results = _extraction(ctx, preds, ctx.pages)
    run_id = make_run_id("baseline", f"a-{lexicon.version}", started)
    work = run_work_dir(ctx.data_dir, run_id)
    work.mkdir(parents=True, exist_ok=True)
    (work / "outputs.json").write_text(
        json.dumps(
            {
                "occurrences": [p.model_dump(mode="json") for p in preds],
                "clusters": canon,
                "pair_labels": labels,
            },
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    hashes = _finish(
        ctx,
        run_id,
        "baseline",
        started,
        t0,
        now,
        versions={
            **base.versions(),
            "lexicon": f"{lexicon.version}:{lexicon.sha256}",
            "embedder": f"{embedder.info.name}@{embedder.info.revision}",
            "linkage": LINKAGE,
            "rules": rules.RULES_VERSION,
        },
        thresholds={"tau_eq": tau_eq, "tau_r": tau_r},
        k=k,
        counts={
            **counts.model_dump(),
            "predictions": len(preds),
            "clusters": len(canon),
            "candidate_pairs": len(cands),
            **{f"label_{lab}": n for lab, n in sorted(Counter(labels.values()).items())},
        },
        scores={"extraction": aggregate(results).model_dump(mode="json")},
        notes="Variant A end to end; extraction scored and reported, not used to choose",
    )
    return TuneResult(run_id, hashes, [])


# Manifest and report


def _finish(
    ctx: DevContext,
    run_id: str,
    stage: str,
    started: datetime,
    t0: float,
    now: Callable[[], datetime],
    *,
    versions: dict[str, str],
    counts: dict[str, Any],
    scores: dict[str, Any],
    notes: str,
    thresholds: dict[str, float] | None = None,
    k: int | None = None,
    variant: str = VARIANT,
) -> dict[str, str]:
    git = git_info()
    manifest = RunManifest(
        run_id=run_id,
        phase=None,
        stage=stage,
        variant=variant,
        inputs=inputs_for(
            ctx.data_dir, ctx.freeze, ctx.index, ctx.selection, ctx.rubric, ctx.issues
        ),
        design=ctx.design,
        code=CodeInfo(
            commit=git.code_commit, worktree_clean=git.worktree_clean, tool_version=__version__
        ),
        model=ModelInfo(model_id=None, adapter=None, parameters={}),
        thresholds=thresholds or {},
        k=k,
        versions=versions,
        calls=CallStats(),
        counts={key: int(v) for key, v in counts.items()},
        cost=CostInfo(
            price_file_sha256=None, budget_usd=None, estimated_usd=None, measured_usd=None
        ),
        timings=Timings(
            started_at=started.isoformat(),
            finished_at=now().isoformat(),
            wall_ms=int(round((time.monotonic() - t0) * 1000)),
        ),
        notes=notes,
    )
    write_manifest(ctx.data_dir, manifest)
    hashes = write_report(ctx.data_dir, run_id, "report", scores)
    attach_reports(ctx.data_dir, run_id, hashes)
    return hashes
