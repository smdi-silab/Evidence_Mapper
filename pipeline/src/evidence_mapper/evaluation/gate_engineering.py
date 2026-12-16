"""Validity, stability, cost and the non-gate field rows (spec 009 FR-7, FR-8; plan 009 §2).

**Output validity (gate row).** Each call is one item: valid after ≤ 2 retries (its record's
`schema_valid`), with every comment whose text is in the call as units (design §6.3). The gate
row pools C run 1's E1, Q and P2 calls (plan 009 §2, set before scoring).

The call records hold only generic block IDs ("A", "B") for Q and P2, so each call's items are
found by rebuilding its request from the stored E1 outputs and matching the record's
`data_sha256` (the hash of its data blocks). E1 calls name their chunk, `<comment>#<n>`. A
record no rebuilt request matches is refused for the gate run; nothing is guessed. Q's
candidates need the pinned embedding model (the `embed` extra), as on the run.

**Stability (MI-07)** over C's three runs, each pair of runs:
- occurrence-set Jaccard: AM-02 matches m between the runs' predictions, m ÷ (|r| + |s| − m);
- cluster pairwise F1: over occurrence pairs matched in both runs, co-membership of a predicted
  proposition in one run against the other (undefined when neither run merges any);
- pair-label κ: group pairs both runs labeled (mapped to gold as the pool maps them) with a
  single label each, Cohen's κ and raw agreement.

**Cost.** Measured dollars and tokens per variant and stage from the run manifests. The per
1,000 comments projection (labeled **projection**): (a) the holdout's mean cost per comment
× 1,000; (b) the holdout's cost per character of annotated text × the docket's mean characters
per distinct submission (every cluster representative's full frozen text) × 1,000.

**Field rows (FR-8; not gate rows)**, on C-type runs (E1 outputs), over matched occurrences:
- scope: per field, the same status, and the same value (case- and space-insensitive) where
  both are explicit;
- evidence status: four-way accuracy, with a confusion matrix;
- evidence links: a predicted quote is located in its comment's task text with the frozen
  span verifier; it matches a gold link when their locators overlap on the same document and
  page; precision over located predicted links, recall over gold locator links; citation-only
  links are counted, not matched; explicit vs inferred agreement on matched links;
- premise links: E1 produces none, so the row is reported as not produced;
- issue coverage: holdout issues (gold primary and secondary, `UNMAPPED` excluded) with at
  least one matched prediction tagged with that issue.
"""

from __future__ import annotations

import itertools
import json
from collections import Counter, defaultdict
from decimal import Decimal
from typing import Any

from evidence_mapper.canonicalization import pairwise
from evidence_mapper.classification import pair_prompt
from evidence_mapper.evaluation import gate_scores as gs
from evidence_mapper.evaluation.extraction import score_extraction
from evidence_mapper.evaluation.gate_inputs import GATE_RUN, GateInputError, GateInputs
from evidence_mapper.evaluation.uncertainty import Item
from evidence_mapper.extraction.schemas import UNMAPPED
from evidence_mapper.extraction.spans import locate, locators
from evidence_mapper.models.client import CallRecord, ModelRequest, sha256_text
from evidence_mapper.retrieval.embed import Embedder
from evidence_mapper.runs import chain
from evidence_mapper.runs.e1 import E1Prediction
from evidence_mapper.runs.manifest import run_work_dir

STABILITY_RUNS = ("C", "C-run2", "C-run3")


def is_c_like(name: str) -> bool:
    return name in STABILITY_RUNS or name.startswith("ablation-4:")


def data_sha(req: ModelRequest) -> str:
    return sha256_text("\x00".join(f"{b.block_id}\x01{b.text}" for b in req.data_blocks))


def e1_predictions(inp: GateInputs, c: chain.ChainOutput) -> list[E1Prediction]:
    path = run_work_dir(inp.data_dir, c.run_ids["e1"]) / "e1-outputs.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return [E1Prediction.model_validate(p) for p in data["predictions"]]


# Validity


def call_units(
    inp: GateInputs, name: str, embedder: Embedder | None
) -> dict[str, list[tuple[CallRecord, frozenset[str]]]]:
    """For a C-type run: stage -> (record, comment units) for every call."""
    c = inp.chains[name]
    ctx = inp.ctx
    checked = ctx.checked
    model = c.model_id or checked.model_id
    items = chain.c_run_items(ctx, c)
    by_id = items.by_id
    item_comment = {o.occurrence_id: o.comment_id for o in c.occurrences}
    out: dict[str, list[tuple[CallRecord, frozenset[str]]]] = {}

    e1 = inp.calls[c.run_ids["e1"]]
    out["e1"] = [(r, frozenset(b.split("#")[0] for b in r.data_block_ids)) for r in e1]

    def match(stage: str, by_sha: dict[str, frozenset[str]]) -> None:
        recs = inp.calls[c.run_ids[stage]]
        rows = []
        for r in recs:
            units = by_sha.get(r.data_sha256)
            if units is None:
                raise GateInputError(f"{name} {stage}: call {r.call_id} matches no rebuilt request")
            rows.append((r, units))
        out[stage] = rows

    if "q" in c.run_ids:
        if embedder is None:
            raise GateInputError(
                "Q's candidates need the embedding model (`uv sync --extra embed`)"
            )
        vectors = dict(
            zip(
                [it.item_id for it in items.items],
                embedder.embed([it.quotes[0] for it in items.items]),
                strict=True,
            )
        )
        m = int(checked.frozen.draft.settings["m"].value)
        cands = pairwise.candidates(items.items, items.issues, vectors, m)
        cap = checked.limits.cap("q", model)
        by_sha = {}
        for cd in cands:
            req = pairwise.request_for(model, checked.prompts["q"], by_id[cd.a], by_id[cd.b], cap)
            by_sha[data_sha(req)] = frozenset({item_comment[cd.a], item_comment[cd.b]})
        match("q", by_sha)

    for stage in ("p2", "p1"):
        if stage not in c.run_ids or c.k is None:
            continue
        prompt = checked.prompts[stage]
        cap = checked.limits.cap(stage, model)
        by_sha = {}
        for a, b in chain.at_k(c.ranks["issue_filtered"], c.k):
            ia = chain.proposition_item(a, c.propositions[a], by_id)
            ib = chain.proposition_item(b, c.propositions[b], by_id)
            units = frozenset(item_comment[m] for m in c.propositions[a] + c.propositions[b])
            by_sha[data_sha(pair_prompt.request_for(model, prompt, ia, ib, cap))] = units
        match(stage, by_sha)
    return out


def validity_metrics(inp: GateInputs, embedder: Embedder | None) -> list[gs.Metric]:
    metrics: list[gs.Metric] = []
    for name in sorted(inp.chains):
        if not is_c_like(name):
            continue
        units = call_units(inp, name, embedder)
        pooled: list[Item] = []
        for stage, rows in sorted(units.items()):
            items = [Item(int(r.schema_valid), u) for r, u in rows]
            pooled += items
            metrics.append(gs.Metric(f"output_validity.{stage}", name, items))
        metrics.append(
            gs.Metric(
                "output_validity",
                name,
                pooled,
                {"calls": len(pooled), "comments": len({c for it in pooled for c in it.units})},
            )
        )
    # Runs whose calls can't be attributed to comments: raw counts only.
    for name in sorted(inp.chains):
        if is_c_like(name):
            continue
        for stage, run_id in sorted(inp.chains[name].run_ids.items()):
            recs = inp.calls.get(run_id, [])
            if not recs or run_id in {
                inp.chains[n].run_ids.get(stage) for n in inp.chains if is_c_like(n)
            }:
                continue
            metrics.append(
                gs.Metric(
                    f"output_validity.{stage}",
                    name,
                    [],
                    {"calls": len(recs), "valid": sum(r.schema_valid for r in recs)},
                    note="comments per call not reconstructed; raw counts only",
                )
            )
    return metrics


# Stability (MI-07)


def kappa(a: list[str], b: list[str]) -> float | None:
    n = len(a)
    if n == 0:
        return None
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return None if pe == 1 else (po - pe) / (1 - pe)


def stability(inp: GateInputs) -> dict[str, Any]:
    runs = {n: inp.variants[n] for n in STABILITY_RUNS}
    pms = {}
    for n, v in runs.items():
        ex = gs.extract(inp, v)
        pms[n] = (ex, gs.PairMap.build(inp, v, ex))
    out: dict[str, Any] = {}
    for r, s in itertools.combinations(STABILITY_RUNS, 2):
        vr, vs = runs[r], runs[s]
        res = score_extraction(vr.occurrences, vs.occurrences, inp.pages, inp.comment_ids)
        pairs = [(a, b) for x in res for a, b in x.matched]  # (r occ, s occ)
        m = len(pairs)
        jac = m / (len(vr.occurrences) + len(vs.occurrences) - m) if vr.occurrences else None
        prop_r = {o: p for p, ms in vr.propositions.items() for o in ms}
        prop_s = {o: p for p, ms in vs.propositions.items() for o in ms}
        tp = fp = fn = 0
        for (a1, b1), (a2, b2) in itertools.combinations(pairs, 2):
            in_r = prop_r.get(a1) is not None and prop_r.get(a1) == prop_r.get(a2)
            in_s = prop_s.get(b1) is not None and prop_s.get(b1) == prop_s.get(b2)
            tp += in_r and in_s
            fp += in_s and not in_r
            fn += in_r and not in_s
        f1 = 2 * tp / (2 * tp + fp + fn) if (tp + fp + fn) else None
        lr = gs.predicted_labels(vr, pms[r][1])
        ls = gs.predicted_labels(vs, pms[s][1])
        shared = sorted(g for g in set(lr) & set(ls) if len(lr[g]) == 1 and len(ls[g]) == 1)
        la = [next(iter(lr[g])) for g in shared]
        lb = [next(iter(ls[g])) for g in shared]
        out[f"{r}~{s}"] = {
            "occurrences": [len(vr.occurrences), len(vs.occurrences)],
            "matched": m,
            "occurrence_jaccard": jac,
            "cluster_pairwise": {"tp": tp, "fp": fp, "fn": fn, "f1": f1},
            "pair_labels": {
                "shared_group_pairs": len(shared),
                "agree": sum(x == y for x, y in zip(la, lb, strict=True)),
                "kappa": kappa(la, lb),
            },
        }
    return out


# Cost


def cost(inp: GateInputs) -> dict[str, Any]:
    per_variant: dict[str, Any] = {}
    for name, e in sorted(inp.summary.entries.items()):
        stages = {}
        for stage, run_id in sorted(e.run_ids.items()):
            m = inp.manifests[run_id]
            stages[stage] = {
                "run_id": run_id,
                "calls": m.calls.calls if m.calls else 0,
                "input_tokens": m.calls.input_tokens if m.calls else 0,
                "output_tokens": m.calls.output_tokens if m.calls else 0,
                "measured_usd": str(m.cost.measured_usd) if m.cost else "0",
            }
        per_variant[name] = {"measured_usd": str(e.measured_usd), "stages": stages}
    total = sum((Decimal(str(e.measured_usd)) for e in inp.summary.entries.values()), Decimal(0))
    holdout_chars = sum(len(t.text) for t in inp.ctx.tasks)
    n = len(inp.comment_ids)
    reps = [c.representative for c in inp.ctx.index.manifest.clusters]
    from evidence_mapper.annotate.tasks import page_texts

    docket_chars = sum(sum(len(t) for t in page_texts(inp.ctx.freeze, r).values()) for r in reps)
    c1 = Decimal(str(inp.summary.entries[GATE_RUN].measured_usd))
    per_comment = c1 / n
    per_char = c1 / holdout_chars
    return {
        "measured_total_usd": str(total),
        "variants": per_variant,
        "projection": {
            "label": "projection, not measured (SiLab §7.9)",
            "basis_run": GATE_RUN,
            "holdout_comments": n,
            "holdout_characters": holdout_chars,
            "docket_distinct_submissions": len(reps),
            "docket_mean_characters": docket_chars / len(reps),
            "per_1000_by_comment_usd": float(per_comment * 1000),
            "per_1000_by_characters_usd": float(
                per_char * Decimal(docket_chars / len(reps)) * 1000
            ),
            "assumptions": [
                "cost grows linearly with comments: P2 pairs grow with propositions × K, "
                "and Q candidates with items × M",
                "prices as in prices.v1.json on the run date",
                "the holdout's annotated text (DS-03 sections for long attachments) "
                "stands for the docket's text",
            ],
        },
    }


# Field rows (FR-8)


def _norm(v: str | None) -> str:
    return " ".join((v or "").casefold().split())


def field_metrics(inp: GateInputs, name: str) -> tuple[list[gs.Metric], dict[str, Any]]:
    c = inp.chains[name]
    v = inp.variants[name]
    preds = {p.occurrence_id: p for p in e1_predictions(inp, c)}
    ex = gs.extract(inp, v)
    gold = {o.occurrence_id: o for o in inp.occurrences}
    tasks = {t.record.comment_id: t for t in inp.ctx.tasks}
    metrics: list[gs.Metric] = []
    detail: dict[str, Any] = {}

    # Scope
    fields = ("population", "timeframe", "geography", "measurement_basis", "condition", "modality")
    for f in fields:
        items = []
        for pid, gid in ex.pred_gold.items():
            g = gold[gid]
            pv = (preds[pid].output.get("scope") or {}).get(f) or {}
            gv = g.scope.get(f)  # type: ignore[call-overload]
            g_status = gv.status.value if gv else "unknown"
            p_status = pv.get("status", "unknown")
            same = g_status == p_status
            if same and g_status == "explicit":
                same = _norm(gv.value if gv else None) == _norm(pv.get("value"))
            items.append(Item(int(same), frozenset({g.comment_id})))
        metrics.append(gs.Metric(f"scope_agreement.{f}", name, items))

    # Evidence status
    conf: dict[str, Counter[str]] = defaultdict(Counter)
    st_items = []
    for pid, gid in ex.pred_gold.items():
        gstat = gold[gid].evidence_status.value
        pstat = preds[pid].output.get("evidence_status", "?")
        conf[gstat][pstat] += 1
        st_items.append(Item(int(gstat == pstat), frozenset({gold[gid].comment_id})))
    metrics.append(gs.Metric("evidence_status_accuracy", name, st_items))
    detail["evidence_status_confusion"] = {k: dict(v) for k, v in conf.items()}

    # Evidence links
    gl_by_occ = defaultdict(list)
    for link in inp.evidence_links:
        gl_by_occ[link.occurrence_id].append(link)
    prec_items, rec_items, basis_items = [], [], []
    citation_only_pred = citation_only_gold = unlocated = 0

    def overlaps(a: list[Any], b: list[Any]) -> bool:
        return any(
            x.doc_id == y.doc_id and x.page == y.page and x.start < y.end and y.start < x.end
            for x in a
            for y in b
        )

    for pid, gid in ex.pred_gold.items():
        g = gold[gid]
        task = tasks[g.comment_id]
        glinks = [lk for lk in gl_by_occ.get(gid, []) if lk.locator]
        citation_only_gold += sum(1 for lk in gl_by_occ.get(gid, []) if not lk.locator)
        plinks = []
        for ev in preds[pid].output.get("evidence") or []:
            if not ev.get("quote"):
                citation_only_pred += 1
                continue
            m = locate(ev["quote"], task.text)
            if m.task_start is None or m.task_end is None:
                unlocated += 1
                continue
            plinks.append((locators(m.task_start, m.task_end, task.record.segments), ev))
        unit = frozenset({g.comment_id})
        for locs, ev in plinks:
            hits = [lk for lk in glinks if overlaps(locs, lk.locator)]
            prec_items.append(Item(int(bool(hits)), unit))
            if hits:
                basis_items.append(
                    Item(int(hits[0].link_basis.value == ev.get("link_basis")), unit)
                )
        for lk in glinks:
            rec_items.append(Item(int(any(overlaps(locs, lk.locator) for locs, _ in plinks)), unit))
    metrics += [
        gs.Metric("evidence_link_precision", name, prec_items),
        gs.Metric("evidence_link_recall", name, rec_items),
        gs.Metric("evidence_link_basis_agreement", name, basis_items),
    ]
    detail["evidence_links"] = {
        "citation_only_predicted": citation_only_pred,
        "citation_only_gold": citation_only_gold,
        "predicted_quotes_unlocated": unlocated,
        "premise_links_gold": len(inp.premise_links),
        "premise_links_predicted": "not produced (E1 has no premise output)",
    }

    # Issue coverage
    issue_comments: dict[str, set[str]] = defaultdict(set)
    for o in inp.occurrences:
        for i in (o.issue_primary, o.issue_secondary):
            if i and i != UNMAPPED:
                issue_comments[i].add(o.comment_id)
    tagged: set[str] = set()
    for pid in ex.pred_gold:
        out = preds[pid].output
        tagged |= {i for i in (out.get("issue_primary"), out.get("issue_secondary")) if i}
    cov = [Item(int(i in tagged), frozenset(cs)) for i, cs in sorted(issue_comments.items())]
    metrics.append(gs.Metric("issue_coverage", name, cov))
    detail["issues_missed"] = sorted(i for i in issue_comments if i not in tagged)
    return metrics, detail


def score_t5(inp: GateInputs, embedder: Embedder | None) -> tuple[list[gs.Metric], dict[str, Any]]:
    metrics = validity_metrics(inp, embedder)
    detail: dict[str, Any] = {"stability": stability(inp), "cost": cost(inp), "fields": {}}
    for name in sorted(inp.variants):
        if is_c_like(name):
            ms, d = field_metrics(inp, name)
            metrics += ms
            detail["fields"][name] = d
    return metrics, detail
