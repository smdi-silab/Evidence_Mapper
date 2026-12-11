"""The scorecard and the gate report (spec 009 FR-9, FR-10, FR-12 to FR-16, AC-9, AC-10;
plan 009 §6).

`score` gathers every metric (gate_scores, gate_engineering, the adopted judgments), assesses
each with the §6.3 figures (one shared cluster bootstrap of the holdout), builds the seven
§8.1 rows from the gate run (C run 1) and applies §8.3. It writes the committed scorecard
(`data/manifests/gate/scorecard.v1.json`: counts, rates, intervals, IDs and hashes) and a
gitignored per-item detail file. A committed scorecard is never overwritten; `--draft` writes
to the work dir instead.

`render_blocks` regenerates the report's tables between `<!-- gate:NAME -->` and
`<!-- /gate:NAME -->` in `docs/gate-report.md`; prose outside the markers is kept.
`leaks` finds any 30-character run shared with holdout text, model output or label text
(AC-9), after collapsing whitespace and case.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evidence_mapper.evaluation import gate_engineering as ge
from evidence_mapper.evaluation import gate_scores as gs
from evidence_mapper.evaluation import judgments as jm
from evidence_mapper.evaluation import uncertainty as unc
from evidence_mapper.evaluation import verdict as vd
from evidence_mapper.evaluation.gate_inputs import GATE_RUN, GateInputError, GateInputs
from evidence_mapper.evaluation.uncertainty import Item
from evidence_mapper.retrieval.embed import Embedder
from evidence_mapper.runs.design import check_design

SCORECARD = "scorecard.v1.json"
UNLOCATED = "unlocated"  # one shared unit for E1 quotes no comment can be given (plan §5)
ADRS = ("0022", "0024", "0025", "0026", "0027")
LEAK_WINDOW = 30


def gate_dir(data_dir: Path) -> Path:
    return data_dir / "manifests" / "gate"


def work_dir(data_dir: Path) -> Path:
    return data_dir / "work" / "gate"


# Judgment metrics (FR-11)


def judgment_metrics(
    inp: GateInputs, *, provisional: bool = False
) -> tuple[list[gs.Metric], dict[str, Any]]:
    ref, keymap, rec = jm.load_reference(inp.data_dir, provisional=provisional)
    c = inp.chains[GATE_RUN]
    preds = {p.occurrence_id: p for p in ge.e1_predictions(inp, c)}
    by_pred = {k.prediction: tid for tid, k in keymap.items() if k.kind == "attribution"}
    attribution: list[Item] = []
    wrong: list[str] = []
    for pid, p in sorted(preds.items()):
        tid = by_pred.get(pid)
        ok = tid is not None and ref[tid].verdict == "yes"
        attribution.append(Item(int(ok), frozenset({p.comment_id})))
        if not ok:
            wrong.append(pid)
    attribution += [Item(0, frozenset({UNLOCATED})) for _ in range(rec.rejected_quotes)]
    real = {u for it in attribution for u in it.units if u != UNLOCATED}
    semantic = [
        Item(int(ref[tid].verdict == "yes"), frozenset({preds[k.prediction].comment_id}))
        for tid, k in sorted(keymap.items())
        if k.kind == "semantic"
    ]
    return [
        gs.Metric(
            "source_attribution",
            GATE_RUN,
            attribution,
            {"reviewed": len(attribution), "comments": len(real)},
            note=(
                f"{rec.fuzzy_predictions} fuzzy and {rec.rejected_quotes} rejected quotes count "
                "as incorrect; the rejected ones share one unit"
            ),
        ),
        gs.Metric("semantic_check", GATE_RUN, semantic, note="design §6.1: below 0.90, flag"),
    ], {"attribution_incorrect_predictions": wrong, "record": rec.model_dump(mode="json")}


# Gate rows


def _find(metrics: list[gs.Metric], name: str, variant: str = GATE_RUN) -> gs.Metric | None:
    return next((m for m in metrics if m.name == name and m.variant == variant), None)


def gate_rows(
    inp: GateInputs, metrics: list[gs.Metric], assessed: dict[tuple[str, str], unc.Uncertainty]
) -> list[vd.RowResult]:
    labels = gs.Labels.build(inp)
    conflicts = [g for g, lab in labels.label.items() if lab in gs.CONFLICT]
    conflict_comments = {c for g in conflicts for c in gs.group_units(inp, g)}
    cov = assessed.get(("conflict_coverage_floor", "C-P2"))
    sources = {
        vd.Row.extraction_recall: "extraction_recall",
        vd.Row.extraction_precision: "extraction_precision",
        vd.Row.canonical_precision: "canonical_precision",
        vd.Row.retrieval_recall: f"retrieval_recall.{gs.GATE_MODE}.k{gs.FROZEN_K}",
        vd.Row.direct_conflict_precision: "direct_conflict_precision",
        vd.Row.source_attribution: "source_attribution",
        vd.Row.output_validity: "output_validity",
    }
    rows = []
    for spec in vd.GATE_ROWS:
        m = _find(metrics, sources[spec.row])
        counts = dict(m.counts) if m else {}
        if spec.row == vd.Row.direct_conflict_precision:
            counts |= {
                "gold_conflicts": len(conflicts),
                "coverage_floor_met": int(bool(cov and cov.p is not None and cov.p >= 0.5)),
                "conflict_comments": len(conflict_comments),
            }
        u = assessed.get((sources[spec.row], GATE_RUN))
        rows.append(vd.assess_row(spec, counts, u))
    return rows


# Score


def git_state(repo: Path) -> dict[str, Any]:
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=False
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True, check=False
    ).stdout.strip()
    return {"commit": head, "worktree_clean": not dirty}


def score(
    inp: GateInputs,
    embedder: Embedder | None,
    *,
    misleading_false_merges: bool,
    false_merges_reason: str,
    b: int = unc.BOOTSTRAP_B,
    seed: int = unc.BOOTSTRAP_SEED,
    provisional: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """(scorecard, detail). Nothing is written here. `provisional`: draft only, judgments
    may be unreviewed."""
    m4, d4 = gs.score_t4(inp)
    m5, d5 = ge.score_t5(inp, embedder)
    mj, dj = judgment_metrics(inp, provisional=provisional)
    metrics = m4 + m5 + mj
    strata = dict(inp.unit_stratum) | {UNLOCATED: UNLOCATED}
    shared = unc.draws(sorted(strata), strata, b, seed)
    assessed: dict[tuple[str, str], unc.Uncertainty] = {}
    out_metrics = []
    for m in metrics:
        u = unc.assess(m.items, strata, b=b, seed=seed, shared=shared) if m.items else None
        if u is not None:
            assessed[(m.name, m.variant)] = u
        out_metrics.append(
            {
                "name": m.name,
                "variant": m.variant,
                "counts": m.counts,
                "note": m.note,
                "uncertainty": u.model_dump(mode="json") if u else None,
            }
        )
    rows = gate_rows(inp, metrics, assessed)
    outcome = vd.outcome({r.row: r.verdict for r in rows}, misleading_false_merges)
    design = check_design(inp.repo)
    p3 = json.loads(
        (inp.data_dir / "manifests" / "annotation" / inp.set_id / "pass3-adoption.json").read_text(
            "utf-8"
        )
    )
    p1 = json.loads(
        (inp.data_dir / "manifests" / "annotation" / inp.set_id / "adoption.json").read_text(
            "utf-8"
        )
    )
    card = {
        "spec": "009",
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "set_id": inp.set_id,
        "comments": len(inp.comment_ids),
        "gate_run": GATE_RUN,
        "provisional": provisional,
        "code": git_state(inp.repo),
        "design": {"version": design.version, "sha256": design.sha256, "amended_by": list(ADRS)},
        "bootstrap": {"B": b, "seed": seed, "strata": "split strata (design §3.2)"},
        "inputs_sha256": dict(sorted(inp.hashes.items())),
        "references": {
            "pass1": {"occurrences": p1["occurrences"], "review": p1["review"]},
            "pass2": {
                "groups": len(inp.groups.groups),
                "multi_member": sum(1 for g in inp.groups.groups if len(g.members) > 1),
            },
            "pass3": {
                k: p3[k]
                for k in (
                    "pairs",
                    "labels",
                    "positives",
                    "review",
                    "second_reading_pairs",
                    "second_reading_same_label",
                )
            },
            "judgments": {
                k: dj["record"][k]
                for k in (
                    "semantic_tasks",
                    "attribution_tasks",
                    "fuzzy_predictions",
                    "rejected_quotes",
                    "judgments",
                    "review",
                    "review_hours",
                )
            },
        },
        "pool_strata": {k: v.model_dump() for k, v in inp.pool.strata.items()},
        "gate": {
            "rows": [r.model_dump(mode="json") for r in rows],
            "outcome": outcome.model_dump(mode="json"),
            "false_merges_review": {
                "misleading": misleading_false_merges,
                "reason": false_merges_reason,
            },
        },
        "metrics": out_metrics,
        "rarity": d4["rarity"],
        "stability": d5["stability"],
        "cost": d5["cost"],
        "canonical_inspection": {
            n: d["canonicalization"]["inspection"]
            for n, d in d4["variants"].items()
            if "canonicalization" in d
        },
        "extraction_errors": {
            n: d["extraction"]["errors"] for n, d in d4["variants"].items() if "extraction" in d
        },
        "fields": d5["fields"],
        "conditional_confusion": {
            n: d["classification"] for n, d in d4["variants"].items() if "classification" in d
        },
        "long_attachment_comments": d4["long_attachment_comments"],
    }
    detail = {
        "extraction_ids": {
            n: d["extraction"]["ids"] for n, d in d4["variants"].items() if "extraction" in d
        },
        "false_conflict_pairs": {
            n: d["relationships"]["false_conflict_pairs"]
            for n, d in d4["variants"].items()
            if "relationships" in d
        },
        "attribution_incorrect_predictions": dj["attribution_incorrect_predictions"],
    }
    return card, detail


def write(data_dir: Path, card: dict[str, Any], detail: dict[str, Any], draft: bool) -> Path:
    path = (
        (work_dir(data_dir) / "scorecard.draft.json") if draft else gate_dir(data_dir) / SCORECARD
    )
    if not draft and path.exists():
        raise GateInputError(f"{path} exists; a rerun is a new version (v2), with a reason")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(card, indent=1, sort_keys=True, ensure_ascii=False) + "\n", "utf-8")
    dp = work_dir(data_dir) / ("detail.draft.json" if draft else "detail.json")
    dp.parent.mkdir(parents=True, exist_ok=True)
    dp.write_text(json.dumps(detail, indent=1, sort_keys=True) + "\n", "utf-8")
    return path


# Report blocks (FR-13, FR-14)


def _pct(p: float | None) -> str:
    return "–" if p is None else f"{100 * p:.1f}%"


def _iv(iv: dict[str, float] | None) -> str:
    return "–" if not iv else f"{100 * iv['low']:.1f}–{100 * iv['high']:.1f}%"


def _rate(u: dict[str, Any] | None) -> str:
    if not u or u["p"] is None:
        return "no data"
    if u["weighted"]:
        return f"{_pct(u['p'])} (weighted; raw {u['x']}/{u['n']})"
    return f"{u['x']}/{u['n']} = {_pct(u['p'])}"


def block_gate(card: dict[str, Any]) -> str:
    lines = [
        "| Row (C run 1, Qwen3 32B) | Target | Rate | Adjusted 95% | Count | Observed | "
        "Statistical | Verdict |",
        "|---|---:|---|---|---|---|---|---|",
    ]
    for r in card["gate"]["rows"]:
        u = r["uncertainty"]
        count = r["count_reading"]
        if r["unmet_minimums"]:
            count += " (unmet: " + "; ".join(r["unmet_minimums"]) + ")"
        lines.append(
            f"| {r['title']} | {_pct(r['target'])} | {_rate(u)} | "
            f"{_iv(u['adjusted'] if u else None)} | {count} | {r['observed']} | "
            f"{r['statistical'] or '–'} | **{r['label']}** |"
        )
    notes = [r["lower_bound_note"] for r in card["gate"]["rows"] if r["lower_bound_note"]]
    return "\n".join(lines + ([""] + [f"- {n}" for n in notes] if notes else []))


def block_outcome(card: dict[str, Any]) -> str:
    o = card["gate"]["outcome"]
    fm = card["gate"]["false_merges_review"]
    return "\n".join(
        [
            f"**Rule outcome (design §8.3): {o['outcome']}**",
            "",
            *[f"- {r}" for r in o["reasons"]],
            f"- False-merge review (§8.3): {'misleading' if fm['misleading'] else 'not misleading'}"
            f". {fm['reason']}",
        ]
    )


def block_uncertainty(card: dict[str, Any]) -> str:
    lines = [
        "| Metric | x | n | J | p̂ | Plain 95% | Adjusted 95% | DEFF / fallback | n_eff | "
        "Bootstrap 95% | Max error share (unit) | Leave-one-out | Flags |",
        "|---|---:|---:|---:|---|---|---|---|---:|---|---|---|---|",
    ]
    for r in card["gate"]["rows"]:
        u = r["uncertainty"]
        if not u:
            lines.append(f"| {r['title']} | | | | no data | | | | | | | | |")
            continue
        c = u["concentration"]
        flags = ", ".join(
            f
            for f, on in (("few units", u["few_units"]), ("concentrated", c["concentrated"]))
            if on
        )
        deff = u["fallback"] or (f"{u['deff']:.2f}" if u["deff"] is not None else "–")
        boot = "degenerate" if u["degenerate"] else _iv(u["bootstrap"])
        share = (
            f"{_pct(c['max_error_share'])} ({c['max_error_unit']})"
            if c["max_error_share"] is not None
            else "–"
        )
        lines.append(
            f"| {r['title']} | {u['x']} | {u['n']} | {u['J']} | {_pct(u['p'])} | "
            f"{_iv(u['plain'])} | {_iv(u['adjusted'])} | {deff} | "
            f"{u['n_eff']:.1f} | {boot} | {share} | {_iv(c['leave_one_out'])} | {flags or '–'} |"
        )
    return "\n".join(lines)


COMPARE = (
    ("Extraction recall", "extraction_recall"),
    ("Extraction precision", "extraction_precision"),
    ("Canonical precision", "canonical_precision"),
    ("Canonical recall", "canonical_recall"),
    ("Retrieval recall @20 (issue-filtered)", "retrieval_recall.issue_filtered.k20"),
    ("Retrieval recall @20 (embeddings)", "retrieval_recall.embeddings.k20"),
    ("Direct-conflict precision", "direct_conflict_precision"),
    ("Relationship recall", "relationship_recall"),
    ("Output validity", "output_validity"),
)


def _metric(card: dict[str, Any], name: str, variant: str) -> dict[str, Any] | None:
    return next((m for m in card["metrics"] if m["name"] == name and m["variant"] == variant), None)


def block_variants(card: dict[str, Any]) -> str:
    variants = sorted(
        {m["variant"] for m in card["metrics"]} - {"B-P1", "C-P2"},
        key=lambda v: (v != "C", v),
    )
    lines = [
        "| Metric | " + " | ".join(variants) + " |",
        "|---|" + "---|" * len(variants),
    ]
    for title, name in COMPARE:
        cells = []
        for v in variants:
            m = _metric(card, name, v)
            cells.append(_rate(m["uncertainty"]) if m and m["uncertainty"] else "–")
        lines.append(f"| {title} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def block_conditional(card: dict[str, Any]) -> str:
    lines = ["| Metric | B: P1 | C: P2 |", "|---|---|---|"]
    names = [f"classification_{k}.{lab}" for lab in gs.DECISIVE for k in ("precision", "recall")]
    names += ["conflict_coverage_floor", "conditional_direct_conflict_precision", "abstention_rate"]
    for n in names:
        cells = []
        for v in ("B-P1", "C-P2"):
            m = _metric(card, n, v)
            cells.append(_rate(m["uncertainty"]) if m and m["uncertainty"] else "no data")
        lines.append(f"| {n} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def block_stability(card: dict[str, Any]) -> str:
    lines = [
        "| Runs | Occurrences | Matched | Occurrence Jaccard | Cluster pairwise F1 | "
        "Shared labeled group pairs | Agree | κ |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for k, s in card["stability"].items():
        f1 = s["cluster_pairwise"]["f1"]
        kap = s["pair_labels"]["kappa"]
        jac = s["occurrence_jaccard"]
        f1s = "undefined" if f1 is None else f"{f1:.3f}"
        lines.append(
            f"| {k} | {s['occurrences'][0]} / {s['occurrences'][1]} | {s['matched']} | "
            f"{'–' if jac is None else f'{jac:.3f}'} | {f1s} | "
            f"{s['pair_labels']['shared_group_pairs']} | {s['pair_labels']['agree']} | "
            f"{'–' if kap is None else f'{kap:.3f}'} |"
        )
    return "\n".join(lines)


def block_cost(card: dict[str, Any]) -> str:
    c = card["cost"]
    lines = ["| Entry | Measured $ | Calls by stage |", "|---|---:|---|"]
    for n, v in c["variants"].items():
        calls = ", ".join(f"{s} {d['calls']}" for s, d in v["stages"].items())
        lines.append(f"| {n} | {v['measured_usd']} | {calls} |")
    p = c["projection"]
    lines += [
        f"| **Total** | **{c['measured_total_usd']}** | |",
        "",
        f"**{p['label']}.** Basis: {p['basis_run']}, {p['holdout_comments']} comments, "
        f"{p['holdout_characters']:,} characters annotated. Per 1,000 comments: "
        f"${p['per_1000_by_comment_usd']:.2f} at the holdout's mean cost per comment; "
        f"${p['per_1000_by_characters_usd']:.2f} at the docket's mean of "
        f"{p['docket_mean_characters']:,.0f} characters per distinct submission "
        f"({p['docket_distinct_submissions']} submissions).",
        "",
        *[f"- Assumption: {a}" for a in p["assumptions"]],
    ]
    return "\n".join(lines)


def block_rarity(card: dict[str, Any]) -> str:
    r = card["rarity"]
    iv = r["per_labeled_pair_interval"]
    lines = [
        f"- Conflict labels (direct or partial): **{r['conflicts_labeled']} of "
        f"{r['pairs_labeled']}** labeled pairs ({_pct(r['per_labeled_pair'])}; Wilson 95% "
        f"{_pct(iv[0]) if iv else '–'} to {_pct(iv[1]) if iv else '–'}), against AM-05's 30.",
        f"- Weighted estimate of conflict group pairs in the eligible pool (S1 to S4): "
        f"**{r['weighted_estimate_s1_s4']:.1f}**; crude range (each stratum's Wilson bounds × "
        f"its pool, summed; not a proper interval): {r['crude_range_s1_s4'][0]:.1f} to "
        f"{r['crude_range_s1_s4'][1]:.1f}.",
        "",
        "| Stratum | Pool | Labeled | Conflicts |",
        "|---|---:|---:|---:|",
    ]
    for s, v in r["strata"].items():
        lines.append(f"| {s} | {v['pool']} | {v['labeled']} | {v['conflicts']} |")
    return "\n".join(lines)


def block_references(card: dict[str, Any]) -> str:
    ref = card["references"]
    p1, p3, j = ref["pass1"], ref["pass3"], ref["judgments"]
    r1, r3, rj = p1["review"], p3["review"], j["review"]
    neg = j["judgments"].get("semantic_no", 0) + j["judgments"].get("attribution_no", 0)
    sem = next(
        (m for m in card["metrics"] if m["name"] == "semantic_check"), {"uncertainty": None}
    )["uncertainty"]
    return "\n".join(
        [
            f"1. **Pass 1 and 2 reference:** Claude-drafted, lead-reviewed (quick pass, about 90 "
            f"seconds per batch). {r1['agree']} of {r1['drafted']} items were answered Agree, and "
            "an Agree rate from a quick pass says little about draft quality (ADRs 0024, 0025). "
            f"{p1['occurrences']} occurrences; {ref['pass2']['groups']} groups, "
            f"{ref['pass2']['multi_member']} with more than one member.",
            f"2. **Pass 3 reference:** Claude-labeled; the lead reviewed the {p3['positives']} "
            f"positive labels ({r3['agree']} Agree, {r3['disagree']} Disagree, "
            f"{r3['not_sure']} Not sure); {p3['pairs'] - p3['positives']} negative labels "
            "unreviewed (ADR 0026). Unreviewed negatives can make recall read too high and S1 "
            "precision too low. The labeling agents' blindness rested on instructions only. "
            f"Second reading: the same label on {p3['second_reading_same_label']} of "
            f"{p3['second_reading_pairs']} pairs, Claude against Claude.",
            "3. **Shared blind spots (assumption):** the reference and the evaluated system both "
            "come from language models, so agreement may read higher than it would against "
            "people. No agreement between people was measured anywhere in the spike (ADR 0019).",
            f"4. **Conflicts:** {sum(p3['labels'].get(k, 0) for k in gs.CONFLICT)} conflict labels "
            "against AM-05's 30, so relationship rates are directional. The rarity figures are a "
            "finding, not evidence that conflict detection works or doesn't.",
            "5. **Parity (ablation 5, MI-06):** not run. Local hosting is untested (MI-05 open).",
            f"6. **Holdout size:** stopped at {card['comments']} comments, below the "
            "pre-registered floor of 30 (ADR 0025), so the rows needing 30 comments, "
            "15 groups or 30 conflicts can't be gate-counting.",
            "7. **Deviations:** the contamination and deviation log, in full, in the appendix.",
            "8. **Development figures:** dev annotations are Claude's (ADR 0020) and are never "
            "gate results.",
            f"9. **Reviewer judgments (ADR 0027):** Claude-judged; the lead reviewed the {neg} "
            f"negative judgments ({rj.get('agree', 0)} Agree, {rj.get('disagree', 0)} Disagree, "
            f"{rj.get('not_sure', 0)} Not sure); positive judgments unreviewed. Semantic check "
            f"on {j['semantic_tasks']} matched pairs: {_rate(sem)}"
            + (
                " (below 0.90: the matching rule should be revisited on dev; not done here)."
                if sem and sem["p"] is not None and sem["p"] < 0.9
                else "."
            ),
        ]
    )


def block_strata(card: dict[str, Any]) -> str:
    lines = ["| Stratum | Pool N_h | Drawn n_h | Weight |", "|---|---:|---:|---:|"]
    for s, v in card["pool_strata"].items():
        subs = v["sub"] or {s: v}
        for name, sv in subs.items():
            label = s if name == s else f"{s}:{name}"
            w = (
                "not weighted"
                if s == "S5"
                else (f"{sv['pool'] / sv['drawn']:.2f}" if sv["drawn"] else "–")
            )
            lines.append(f"| {label} | {sv['pool']} | {sv['drawn']} | {w} |")
    return "\n".join(lines)


BLOCKS = {
    "gate": block_gate,
    "outcome": block_outcome,
    "uncertainty": block_uncertainty,
    "references": block_references,
    "variants": block_variants,
    "conditional": block_conditional,
    "stability": block_stability,
    "cost": block_cost,
    "rarity": block_rarity,
    "strata": block_strata,
}
MARK = re.compile(r"(<!-- gate:(\w+) -->\n)(.*?)(<!-- /gate:\2 -->)", re.S)


def render_blocks(report: str, card: dict[str, Any]) -> str:
    def sub(m: re.Match[str]) -> str:
        name = m.group(2)
        if name not in BLOCKS:
            raise GateInputError(f"unknown report block {name}")
        return f"{m.group(1)}{BLOCKS[name](card)}\n{m.group(4)}"

    return MARK.sub(sub, report)


# Leak check (AC-9)


def _norm(t: str) -> str:
    return " ".join(t.casefold().split())


def corpus(inp: GateInputs) -> list[str]:
    """Holdout comment text, every E1 output, reference statements and notes, and the
    judges' notes."""
    out = [t.text for t in inp.ctx.tasks]
    for o in inp.occurrences:
        out += [o.normalized_statement, o.notes or ""]
    for r in inp.pass3:
        out.append(r.notes or "")
    for c in inp.chains.values():
        if "e1" in c.run_ids:
            for p in ge.e1_predictions(inp, c):
                out.append(json.dumps(p.output, ensure_ascii=False))
    jp = jm.work_dir(inp.data_dir) / "judgments.json"
    if jp.is_file():
        out += [r.get("note") or "" for r in json.loads(jp.read_text("utf-8"))]
    return out


def shingles(texts: list[str], n: int = LEAK_WINDOW) -> set[str]:
    s: set[str] = set()
    for t in texts:
        t = _norm(t)
        s.update(t[i : i + n] for i in range(len(t) - n + 1))
    return s


def leaks(text: str, corpus_shingles: set[str], n: int = LEAK_WINDOW) -> list[str]:
    t = _norm(text)
    hits = []
    i = 0
    while i <= len(t) - n:
        w = t[i : i + n]
        if w in corpus_shingles:
            hits.append(w)
            i += n
        else:
            i += 1
    return hits
