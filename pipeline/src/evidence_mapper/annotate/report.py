"""The agreement report (spec 006, FR-10), committed to
data/manifests/annotation/<set-id>/agreement.md.

The report is rendered only from `ReportSummary`, which holds IDs, versions, hashes, enum
values and numbers. No model with comment text (occurrences, links, pair labels, the
adjudication file) is part of it, so no statement, note or span can reach the report.
Every figure is shown with its numerator and denominator. A rerun on the same inputs gives a
byte-identical file (no timestamps).
"""

from pydantic import BaseModel

from evidence_mapper.annotate.agreement import (
    KAPPA_TARGET,
    MIN_PAIRS_FOR_VERDICT,
    SPAN_F1_TARGET,
    Kappa,
    Pass1Agreement,
    Pass3Agreement,
    Ratio,
    counts_by_comment,
    f1_status,
    kappa_status,
)
from evidence_mapper.annotate.timing import BUDGET_PAGE_EQUIVALENTS, Timing


class SetInfo(BaseModel):
    set_id: str
    split_id: str
    freeze_id: str
    rubric_version: str
    rubric_sha256: str
    issue_list_version: str
    issue_list_sha256: str
    tool_version: str
    comments: list[str]


class AdjudicationSummary(BaseModel):
    items: int
    items_by_field: dict[str, int]
    decided_by: dict[str, int]
    kept: int
    dropped: int
    indeterminate_items: list[str]
    occurrences: int
    adjudication_sha256: str


class ReportSummary(BaseModel):
    info: SetInfo
    pass1: Pass1Agreement | None = None
    adjudication: AdjudicationSummary | None = None
    groups: int | None = None
    pass3: Pass3Agreement | None = None
    timings: list[Timing] = []


def _r(r: Ratio) -> str:
    return f"{r.x}/{r.n}" + (f" = {r.value:.3f}" if r.value is not None else " (undefined)")


def _f(x: float | None, digits: int = 3) -> str:
    return "undefined" if x is None else f"{x:.{digits}f}"


def _kappa(k: Kappa) -> str:
    if k.kappa is None:
        return f"undefined (n = {k.n}; one category only or no items)"
    return f"{k.kappa:.3f} (95% CI {k.ci_low:.3f} to {k.ci_high:.3f}; n = {k.n})"


def _confusion(k: Kappa, a: str, b: str) -> list[str]:
    head = f"| {a} \\ {b} | " + " | ".join(k.categories) + " |"
    rows = [head, "|---|" + "---|" * len(k.categories)]
    for cat, row in zip(k.categories, k.confusion, strict=True):
        rows.append(f"| {cat} | " + " | ".join(str(v) for v in row) + " |")
    return rows


def render(s: ReportSummary) -> str:
    i = s.info
    out = [
        f"# Agreement report: {i.set_id}",
        "",
        "> **Development pilot (register task 10).** Agreement here is a check before scaling "
        "annotation (AM-03, design §7). It never counts toward the gate (MI-04, SiLab §7.8). "
        "IDs and numbers only (SP-01).",
        "",
        "## Inputs",
        "",
        f"- **Split:** `{i.split_id}` (freeze `{i.freeze_id}`)",
        f"- **Rubric:** {i.rubric_version}, SHA-256 `{i.rubric_sha256}`",
        f"- **Issue list:** {i.issue_list_version}, SHA-256 `{i.issue_list_sha256}`",
        f"- **Comments ({len(i.comments)}):** " + ", ".join(f"`{c}`" for c in i.comments),
        f"- **Tool:** evidence-mapper {i.tool_version}",
        "",
    ]
    if s.pass1 is not None:
        p = s.pass1
        out += [
            "## Pass 1: occurrences",
            "",
            f"Annotator A: `{p.annotator_a}` ({p.overall.n_a} occurrences); annotator B: "
            f"`{p.annotator_b}` ({p.overall.n_b}). Matching: AM-02 (design §6.1), token "
            "Jaccard ≥ 0.5 or containment ≥ 30%, one-to-one assignment maximizing total "
            "Jaccard, within each comment.",
            "",
            "| Measure | Value | Threshold | Status |",
            "|---|---|---|---|",
            f"| Span F1, all | {_r(p.overall.f1)} | ≥ {SPAN_F1_TARGET:.2f} | "
            f"{f1_status(p.overall.f1)} |",
        ]
        for k, v in p.per_kind.items():
            out.append(f"| Span F1, {k}s (matched within kind) | {_r(v.f1)} | — | — |")
        out += [
            f"| Kind agreement (matched pairs) | {_r(p.kind_agreement)} | — | — |",
            f"| Evidence status agreement (matched pairs) | {_r(p.evidence_status.observed)} "
            "| — | — |",
            f"| Evidence status κ (four-way) | {_kappa(p.evidence_status)} | — | — |",
            f"| Primary issue agreement (matched pairs) | {_r(p.issue_agreement)} | — | — |",
            "",
            "### Disagreements",
            "",
            "With A as the reference: a *merge* is one B occurrence that is a candidate for two "
            "or more A occurrences; a *split* is one A occurrence with two or more B candidates "
            "(design §6.1).",
            "",
            "| Type | Count | By comment |",
            "|---|---|---|",
        ]
        types = {
            "Only A": p.only_a,
            "Only B": p.only_b,
            "Merge": [(m.comment_id, m.one) for m in p.merges],
            "Split": [(m.comment_id, m.one) for m in p.splits],
        }
        for name, items in types.items():
            by = ", ".join(f"`{c}` {n}" for c, n in counts_by_comment(items).items()) or "—"
            out.append(f"| {name} | {len(items)} | {by} |")
        out.append("")
        for name, items in types.items():
            if items:
                out.append(f"- **{name}:** " + ", ".join(f"`{oid}` ({cid})" for cid, oid in items))
        mism = [m for m in p.matches if m.containment]
        out += [
            f"- **Matched by containment only:** {len(mism)} of {len(p.matches)}",
            "",
        ]
    if s.adjudication is not None:
        a = s.adjudication
        out += [
            "## Adjudication",
            "",
            f"- Items: {a.items} ("
            + ", ".join(f"{k} {v}" for k, v in a.items_by_field.items())
            + ")",
            "- Decided by: " + ", ".join(f"{k} {v}" for k, v in a.decided_by.items()),
            f"- Unmatched occurrences kept: {a.kept}; dropped: {a.dropped}",
            f"- Indeterminate items: {len(a.indeterminate_items)}"
            + (
                ": " + ", ".join(f"`{x}`" for x in a.indeterminate_items)
                if a.indeterminate_items
                else ""
            ),
            f"- Adjudicated occurrences: {a.occurrences}",
            f"- Adjudication file SHA-256: `{a.adjudication_sha256}`",
            "",
        ]
    if s.groups is not None:
        out += ["## Pass 2: groups", "", f"- Reviewed groups: {s.groups}", ""]
    if s.pass3 is not None:
        q = s.pass3
        status = kappa_status(q.six)
        out += [
            "## Pass 3: pair labels",
            "",
            f"Pairs labeled by both: {q.pairs} ("
            + ", ".join(f"{k} {v}" for k, v in q.by_source.items())
            + f"); labeled by one only: {q.only_one}. Distinct groups touched: "
            f"{q.distinct_groups}.",
            "",
            "| Measure | Value | Threshold | Status |",
            "|---|---|---|---|",
            f"| κ, six labels | {_kappa(q.six)} | ≥ {KAPPA_TARGET} | {status} |",
            f"| κ, collapsed (conflict / compatible / other) | {_kappa(q.collapsed)} | — | — |",
            f"| Raw agreement, six labels | {_r(q.six.observed)} | — | — |",
            f"| Raw agreement, collapsed | {_r(q.collapsed.observed)} | — | — |",
            "",
            f"Method: {q.six.method}. Pairs share groups, so they aren't independent "
            "(AM-11): the interval is too narrow.",
        ]
        if q.pairs < MIN_PAIRS_FOR_VERDICT:
            out.append("")
            out.append(
                f"With {q.pairs} pairs (fewer than {MIN_PAIRS_FOR_VERDICT}), κ is a **check, "
                "not a verdict** (design §7): read the disagreements."
            )
        out += ["", "Confusion matrix (six labels; rows A, columns B):", ""]
        out += _confusion(q.six, "A", "B")
        out += [""]
    if s.timings:
        out += [
            "## Timing (assumption A-05)",
            "",
            "From Label Studio's `lead_time` (seconds with the task open; may include idle "
            "time). Page-equivalent: 2,900 characters of page text, headers excluded.",
            "",
            "| Annotator | Pass | Tasks | Minutes | Page-equivalents | Minutes per page | "
            "Minutes per task | Edited after submission | No lead time |",
            "|---|---|---|---|---|---|---|---|---|",
        ]
        for t in s.timings:
            out.append(
                f"| `{t.annotator}` | {t.pass_no} | {t.tasks} | "
                f"{f'{t.minutes:.1f}' if t.timed_tasks else 'none recorded'} | "
                f"{t.page_equivalents:.2f} | {_f(t.minutes_per_page, 2)} | "
                f"{_f(t.minutes_per_task, 2)} | {len(t.edited)} | {len(t.missing_lead_time)} |"
            )
        out.append("")
        for t in s.timings:
            if t.pass_no == 1 and t.projected_hours is not None:
                out.append(
                    f"- **Projection (an estimate, not a measurement):** at `{t.annotator}`'s "
                    f"pilot rate, pass 1 on the design §4 budget of about "
                    f"{BUDGET_PAGE_EQUIVALENTS} page-equivalents takes about "
                    f"{t.projected_hours:.1f} hours, before adjudication."
                )
            if t.edited:
                out.append(
                    f"- `{t.annotator}` pass {t.pass_no}: edited after submission, lead time "
                    "may be inflated: " + ", ".join(f"`{x}`" for x in t.edited)
                )
        out.append("")
    return "\n".join(out).rstrip() + "\n"
