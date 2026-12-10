"""Pass 1 adjudication (spec 006, FR-5; AC-13; rubric §5, SiLab §7.9).

`agree1` lists every disagreement between the two annotators as an adjudication item, in the
gitignored adjudication file (reasons are free text and may quote a comment), and writes a
local side-by-side page (escaped, strict CSP). Items:

- `keep`: an occurrence only one annotator marked. Final value `keep` or `drop`.
- `base`: for each matched pair, whose record supplies everything not decided by another item
  (statement, scope, recommendation fields, links). Pre-filled `a` (decided by `default`).
- `span`: the matched spans differ. Final value `a` or `b`.
- `kind`, `evidence_status`, `issue_primary`, `issue_secondary`: the values differ. Final
  value is a valid value for the field, or `INDETERMINATE` (rubric §5: when the annotators
  can't agree and the lead doesn't decide). `issue_secondary` also takes `none`.

`adjudicate` refuses any item without a final value, a reason and who decided, then builds
the adjudicated set from the raw records and the decisions. Raw records are only read; their
hashes are checked before and after. An occurrence with an `INDETERMINATE` field keeps the
base value, is marked `uncertain`, and its item IDs are listed in the committed summary.
"""

import html
import json
from collections import Counter
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from evidence_mapper.annotate import ls_import
from evidence_mapper.annotate.agreement import Pass1Agreement
from evidence_mapper.annotate.inputs import (
    AnnotateError,
    IssueList,
    adjudication_path,
    annotations_dir,
    manifests_dir,
    work_dir,
)
from evidence_mapper.annotate.models import (
    INDETERMINATE,
    AdjudicationRecord,
    EvidenceLink,
    EvidenceStatus,
    Kind,
    Occurrence,
    PremiseLink,
)
from evidence_mapper.split.text import sha256_bytes, sha256_file

ADJUDICATED = "adjudicated"
FIELDS = ("kind", "evidence_status", "issue_primary", "issue_secondary")
NO_SECONDARY = "none"
CSP = "default-src 'none'; style-src 'unsafe-inline'"


class AdjudicationFile(BaseModel):
    set_id: str
    annotator_a: str
    annotator_b: str
    items: list[AdjudicationRecord]


class RawSet(BaseModel):
    occurrences: list[Occurrence]
    evidence_links: list[EvidenceLink]
    premise_links: list[PremiseLink]


def load_raw(data_dir: Path, set_id: str, annotator: str) -> RawSet:
    out: dict[str, list[Any]] = {}
    models = {
        "occurrences": Occurrence,
        "evidence_links": EvidenceLink,
        "premise_links": PremiseLink,
    }
    for kind, model in models.items():
        path = ls_import.raw_path(data_dir, set_id, annotator, 1, kind)
        if not path.is_file():
            raise AnnotateError(f"No pass 1 records for {annotator} in set {set_id}")
        out[kind] = [
            model.model_validate_json(line) for line in path.read_text().splitlines() if line
        ]
    return RawSet.model_validate(out)


def raw_hashes(data_dir: Path, set_id: str, annotators: list[str]) -> dict[str, str]:
    return {
        p.name: sha256_file(p)
        for who in annotators
        for kind in ls_import.RECORD_FILES
        if (p := ls_import.raw_path(data_dir, set_id, who, 1, kind)).is_file()
    }


def _value(o: Occurrence, field: str) -> Any:
    v = getattr(o, field)
    return v.value if hasattr(v, "value") else v


def _spans(o: Occurrence) -> list[dict[str, Any]]:
    return [loc.model_dump() for loc in o.spans]


def disagreement_items(agreement: Pass1Agreement, a: RawSet, b: RawSet) -> list[AdjudicationRecord]:
    occ_a = {o.occurrence_id: o for o in a.occurrences}
    occ_b = {o.occurrence_id: o for o in b.occurrences}
    items: list[AdjudicationRecord] = []
    for _, oid in agreement.only_a:
        items.append(AdjudicationRecord(item_id=f"keep:a:{oid}", field="keep", value_a=oid))
    for _, oid in agreement.only_b:
        items.append(AdjudicationRecord(item_id=f"keep:b:{oid}", field="keep", value_b=oid))
    for m in agreement.matches:
        x, y = occ_a[m.a], occ_b[m.b]
        key = f"match:{m.a}|{m.b}"
        items.append(
            AdjudicationRecord(
                item_id=f"{key}:base",
                field="base",
                value_a=m.a,
                value_b=m.b,
                final_value="a",
                reason="default",
                decided_by="default",
            )
        )
        if _spans(x) != _spans(y):
            items.append(
                AdjudicationRecord(
                    item_id=f"{key}:span", field="span", value_a=_spans(x), value_b=_spans(y)
                )
            )
        for f in FIELDS:
            va, vb = _value(x, f), _value(y, f)
            if va != vb:
                items.append(
                    AdjudicationRecord(item_id=f"{key}:{f}", field=f, value_a=va, value_b=vb)
                )
    return items


def merge_decisions(
    new: list[AdjudicationRecord], old: AdjudicationFile | None
) -> list[AdjudicationRecord]:
    """Keep decisions already recorded for items that still exist."""
    if old is None:
        return new
    previous = {i.item_id: i for i in old.items}
    out = []
    for item in new:
        p = previous.get(item.item_id)
        if p is not None and p.value_a == item.value_a and p.value_b == item.value_b:
            item = item.model_copy(
                update={
                    "final_value": p.final_value,
                    "reason": p.reason,
                    "decided_by": p.decided_by,
                }
            )
        out.append(item)
    return out


def load_adjudication(data_dir: Path, set_id: str) -> AdjudicationFile | None:
    path = adjudication_path(data_dir, set_id)
    if not path.is_file():
        return None
    try:
        return AdjudicationFile.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as err:
        raise AnnotateError(f"Adjudication file for {set_id} is invalid: {err}") from None


def write_adjudication(data_dir: Path, adj: AdjudicationFile) -> Path:
    path = adjudication_path(data_dir, adj.set_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(adj.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return path


def _allowed(field: str, issues: IssueList) -> set[str]:
    if field == "keep":
        return {"keep", "drop"}
    if field in ("base", "span"):
        return {"a", "b"}
    if field == "kind":
        return {k.value for k in Kind} | {INDETERMINATE}
    if field == "evidence_status":
        return {s.value for s in EvidenceStatus} | {INDETERMINATE}
    if field == "issue_primary":
        return set(issues.choices()) | {INDETERMINATE}
    if field == "issue_secondary":
        return set(issues.choices()) | {INDETERMINATE, NO_SECONDARY}
    return set()


def check_decided(adj: AdjudicationFile, issues: IssueList) -> list[str]:
    problems = []
    for item in adj.items:
        if not item.decided:
            problems.append(f"{item.item_id}: needs final_value, reason and decided_by")
        elif str(item.final_value) not in _allowed(item.field, issues):
            problems.append(f"{item.item_id}: {item.final_value!r} isn't allowed for {item.field}")
    return problems


class Adjudicated(BaseModel):
    occurrences: list[Occurrence]
    evidence_links: list[EvidenceLink]
    premise_links: list[PremiseLink]
    indeterminate: list[str]
    dropped_links: int


def build_adjudicated(adj: AdjudicationFile, a: RawSet, b: RawSet) -> Adjudicated:
    occ = {
        "a": {o.occurrence_id: o for o in a.occurrences},
        "b": {o.occurrence_id: o for o in b.occurrences},
    }
    raw = {"a": a, "b": b}
    items = {i.item_id: i for i in adj.items}
    final: dict[str, Occurrence] = {}
    id_map: dict[str, dict[str, str]] = {"a": {}, "b": {}}
    base_of: dict[str, str] = {}  # final ID -> side whose links it takes
    indeterminate: list[str] = []

    def put(o: Occurrence, side: str, sources: dict[str, str]) -> None:
        if o.occurrence_id in final:
            raise AnnotateError(f"Two adjudicated occurrences share the ID {o.occurrence_id}")
        final[o.occurrence_id] = o
        base_of[o.occurrence_id] = side
        for s, oid in sources.items():
            id_map[s][oid] = o.occurrence_id

    for item in adj.items:
        if item.field == "keep" and item.final_value == "keep":
            side = "a" if item.value_a else "b"
            oid = item.value_a or item.value_b
            o = occ[side][oid]
            put(o.model_copy(update={"annotator": ADJUDICATED}), side, {side: oid})
        elif item.field == "base":
            key = item.item_id.removesuffix(":base")
            ids = {"a": item.value_a, "b": item.value_b}
            base = str(item.final_value)
            rec = occ[base][ids[base]]
            update: dict[str, Any] = {"annotator": ADJUDICATED}
            span_item = items.get(f"{key}:span")
            span_side = str(span_item.final_value) if span_item else base
            update["spans"] = occ[span_side][ids[span_side]].spans
            update["occurrence_id"] = ids[span_side]
            for f in ("kind", "evidence_status", "issue_primary", "issue_secondary"):
                fi = items.get(f"{key}:{f}")
                if fi is None:
                    continue
                if fi.final_value == INDETERMINATE:
                    indeterminate.append(fi.item_id)
                    update["uncertain"] = True
                elif f == "issue_secondary" and fi.final_value == NO_SECONDARY:
                    update[f] = None
                else:
                    update[f] = fi.final_value
            data = rec.model_dump() | update
            if data["kind"] == Kind.claim:
                data |= {"action": None, "target": None, "actor": None}
            elif data["action"] is None:
                other = occ["b" if base == "a" else "a"][ids["b" if base == "a" else "a"]]
                data |= {"action": other.action, "target": other.target, "actor": other.actor}
            put(Occurrence.model_validate(data), base, ids)

    dropped = 0
    evidence: list[EvidenceLink] = []
    for side in ("a", "b"):
        for link in raw[side].evidence_links:
            fid = id_map[side].get(link.occurrence_id)
            if fid is None:
                dropped += 1
            elif base_of[fid] == side:
                evidence.append(
                    link.model_copy(update={"occurrence_id": fid, "annotator": ADJUDICATED})
                )
    premises: dict[tuple[str, str], PremiseLink] = {}
    for side in ("a", "b"):
        for link in raw[side].premise_links:
            rid = id_map[side].get(link.recommendation_id)
            cid = id_map[side].get(link.claim_id)
            if rid is None or cid is None:
                dropped += 1
            elif base_of[rid] == side:
                premises.setdefault(
                    (rid, cid),
                    link.model_copy(
                        update={"recommendation_id": rid, "claim_id": cid, "annotator": ADJUDICATED}
                    ),
                )
    return Adjudicated(
        occurrences=sorted(final.values(), key=lambda o: o.occurrence_id),
        evidence_links=sorted(evidence, key=lambda e: (e.occurrence_id, e.model_dump_json())),
        premise_links=[premises[k] for k in sorted(premises)],
        indeterminate=sorted(indeterminate),
        dropped_links=dropped,
    )


def adjudicated_path(data_dir: Path, set_id: str, kind: str) -> Path:
    return annotations_dir(data_dir, set_id) / ADJUDICATED / f"pass1.{kind}.jsonl"


def load_adjudicated_occurrences(data_dir: Path, set_id: str) -> list[Occurrence]:
    path = adjudicated_path(data_dir, set_id, "occurrences")
    if not path.is_file():
        raise AnnotateError(f"No adjudicated pass 1 set for {set_id}: run `annotate adjudicate`")
    return [Occurrence.model_validate_json(line) for line in path.read_text().splitlines() if line]


def summary_path(data_dir: Path, set_id: str) -> Path:
    return manifests_dir(data_dir, set_id) / "adjudication.json"


def write_adjudicated(
    data_dir: Path, adj: AdjudicationFile, result: Adjudicated, raw_before: dict[str, str]
) -> list[Path]:
    files = {
        "occurrences": ls_import.jsonl(list(result.occurrences)),
        "evidence_links": ls_import.jsonl(list(result.evidence_links)),
        "premise_links": ls_import.jsonl(list(result.premise_links)),
    }
    paths = []
    for kind, content in files.items():
        p = adjudicated_path(data_dir, adj.set_id, kind)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        paths.append(p)
    raw_after = raw_hashes(data_dir, adj.set_id, [adj.annotator_a, adj.annotator_b])
    if raw_after != raw_before:
        raise AnnotateError("Raw records changed during adjudication")  # never expected
    summary = {
        "set_id": adj.set_id,
        "annotator_a": adj.annotator_a,
        "annotator_b": adj.annotator_b,
        "adjudication_sha256": sha256_file(adjudication_path(data_dir, adj.set_id)),
        "raw_sha256": raw_after,
        "adjudicated_sha256": {
            p.name: sha256_bytes(files[k].encode("utf-8"))
            for k, p in zip(files, paths, strict=True)
        },
        "items": len(adj.items),
        "items_by_field": dict(sorted(Counter(i.field for i in adj.items).items())),
        "decided_by": dict(sorted(Counter(str(i.decided_by) for i in adj.items).items())),
        "kept": sum(i.field == "keep" and i.final_value == "keep" for i in adj.items),
        "dropped": sum(i.field == "keep" and i.final_value == "drop" for i in adj.items),
        "indeterminate_items": result.indeterminate,
        "occurrences": len(result.occurrences),
        "evidence_links": len(result.evidence_links),
        "premise_links": len(result.premise_links),
        "dropped_links": result.dropped_links,
    }
    sp = summary_path(data_dir, adj.set_id)
    sp.parent.mkdir(parents=True, exist_ok=True)
    sp.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return [*paths, sp]


# The local page


def _span_text(spans: list[dict[str, Any]], pages: dict[tuple[str, int], str]) -> str:
    return " … ".join(pages.get((s["doc_id"], s["page"]), "")[s["start"] : s["end"]] for s in spans)


def render_page(
    adj: AdjudicationFile,
    a: RawSet,
    b: RawSet,
    pages: dict[str, dict[tuple[str, int], str]],
) -> str:
    """Side-by-side disagreements. Holds comment text: write only under data/work/."""
    occ_a = {o.occurrence_id: o for o in a.occurrences}
    occ_b = {o.occurrence_id: o for o in b.occurrences}
    e = html.escape

    def card(o: Occurrence | None) -> str:
        if o is None:
            return "<div><em>none</em></div>"
        text = _span_text(_spans(o), pages.get(o.comment_id, {}))
        scope = "; ".join(f"{f}: {e(str(v.value or '—'))} ({v.status})" for f, v in o.scope.items())
        return (
            f"<div><p><b>{e(o.kind)}</b> · {e(o.evidence_status)} · {e(o.issue_primary)}"
            f"{' / ' + e(o.issue_secondary) if o.issue_secondary else ''}</p>"
            f"<blockquote>{e(text)}</blockquote><p>{e(o.normalized_statement)}</p>"
            f"<p class=s>{scope}</p><p class=s>{e(o.notes or '')}</p></div>"
        )

    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">',
        f"<title>Adjudication {e(adj.set_id)}</title>",
        "<style>body{font-family:sans-serif;margin:1.5rem}"
        ".item{border-top:2px solid #444;margin-top:1.5rem}"
        ".cols{display:grid;grid-template-columns:1fr 1fr;gap:1rem}"
        ".cols div{border:1px solid #ccc;padding:.5rem;white-space:pre-wrap}"
        ".s{font-size:.8rem;color:#444}</style></head><body>",
        f"<h1>Pass 1 disagreements: {e(adj.set_id)}</h1>",
        f"<p>A = {e(adj.annotator_a)}, B = {e(adj.annotator_b)}. Record each decision in "
        "the adjudication file: <code>final_value</code>, <code>reason</code>, "
        "<code>decided_by</code>.</p>",
    ]
    for item in adj.items:
        if item.field == "base" and not any(
            i.item_id.startswith(item.item_id.removesuffix("base")) and i.field != "base"
            for i in adj.items
        ):
            continue  # matched pairs that agree on everything compared
        if item.field == "keep":
            left = card(occ_a.get(item.value_a)) if item.value_a else card(None)
            right = card(occ_b.get(item.value_b)) if item.value_b else card(None)
        else:
            left = (
                card(occ_a.get(item.value_a))
                if item.field == "base"
                else (f"<div>{e(json.dumps(item.value_a))}</div>")
            )
            right = (
                card(occ_b.get(item.value_b))
                if item.field == "base"
                else (f"<div>{e(json.dumps(item.value_b))}</div>")
            )
            if item.field == "span":
                key = item.item_id.removesuffix(":span").removeprefix("match:").split("|")
                cid = occ_a[key[0]].comment_id
                left = f"<div>{e(_span_text(item.value_a, pages.get(cid, {})))}</div>"
                right = f"<div>{e(_span_text(item.value_b, pages.get(cid, {})))}</div>"
        decided = f" — decided: {e(str(item.final_value))}" if item.decided else ""
        parts.append(
            f'<div class="item"><h2>{e(item.item_id)} ({e(item.field)}){decided}</h2>'
            f'<div class="cols">{left}{right}</div></div>'
        )
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


def page_path(data_dir: Path, set_id: str) -> Path:
    return work_dir(data_dir, set_id) / "adjudication.html"


# Holdout: one annotator's labels as the reference (FR-14)

REFERENCE = "reference"


def adoption_path(data_dir: Path, set_id: str) -> Path:
    """Committed: which annotator's raw records became the reference, by hash."""
    return manifests_dir(data_dir, set_id) / "adoption.json"


def pass1_annotators(data_dir: Path, set_id: str) -> list[str]:
    imports = ls_import.load_import_manifest(data_dir, set_id)
    return sorted({e.annotator for e in imports.imports.values() if e.pass_no == 1})


def adopt(data_dir: Path, set_id: str, annotator: str, task_ids: list[str]) -> list[Path]:
    """Copy one annotator's raw pass 1 records to the adjudicated location, marked
    `reference`, with no adjudication between people (design v1 §4 step 6). Raw records are
    only read; their hashes are checked before and after.

    Refuses: imports from more than one annotator, or none from this one; a task with no
    import (a later batch not yet exported and imported); an existing groups file (pass 2
    has started, so the reference is fixed)."""
    from evidence_mapper.annotate.groups import groups_path  # import cycle: groups imports us

    names = pass1_annotators(data_dir, set_id)
    if names != [annotator]:
        found = ", ".join(names) or "none"
        raise AnnotateError(
            f"Adopt needs pass 1 imports from {annotator} only; set {set_id} has: {found}"
        )
    if groups_path(data_dir, set_id).exists():
        raise AnnotateError(f"Pass 2 has started for {set_id}: the reference set is fixed")
    entry = ls_import.load_import_manifest(data_dir, set_id).imports[f"{annotator}.pass1"]
    imported = {str(t.get("comment_id")) for t in entry.timing}
    missing = [cid for cid in task_ids if cid not in imported]
    if missing:
        raise AnnotateError(
            f"{len(missing)} built tasks have no import (first: {missing[0]}): export the "
            "Label Studio project and run `annotate import --replace` first"
        )
    before = raw_hashes(data_dir, set_id, [annotator])
    raw = load_raw(data_dir, set_id, annotator)
    mark = {"annotator": REFERENCE}
    files = {
        "occurrences": ls_import.jsonl([o.model_copy(update=mark) for o in raw.occurrences]),
        "evidence_links": ls_import.jsonl([e.model_copy(update=mark) for e in raw.evidence_links]),
        "premise_links": ls_import.jsonl([p.model_copy(update=mark) for p in raw.premise_links]),
    }
    paths = []
    for kind, content in files.items():
        p = adjudicated_path(data_dir, set_id, kind)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        paths.append(p)
    if raw_hashes(data_dir, set_id, [annotator]) != before:
        raise AnnotateError("Raw records changed during adoption")  # never expected
    summary = {
        "set_id": set_id,
        "annotator": annotator,
        "raw_sha256": before,
        "reference_sha256": {
            p.name: sha256_bytes(files[k].encode("utf-8"))
            for k, p in zip(files, paths, strict=True)
        },
        "tasks": len(task_ids),
        "occurrences": len(raw.occurrences),
        "claims": sum(o.kind == Kind.claim for o in raw.occurrences),
        "recommendations": sum(o.kind == Kind.recommendation for o in raw.occurrences),
        "evidence_links": len(raw.evidence_links),
        "premise_links": len(raw.premise_links),
        "flagged": sum(o.flagged for o in raw.occurrences),
    }
    sp = adoption_path(data_dir, set_id)
    sp.parent.mkdir(parents=True, exist_ok=True)
    sp.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return [*paths, sp]


def adoption_current(data_dir: Path, set_id: str) -> bool:
    """True when the reference set was adopted from the raw records as they are now."""
    sp = adoption_path(data_dir, set_id)
    if not sp.is_file():
        return False
    summary = json.loads(sp.read_text(encoding="utf-8"))
    if summary["raw_sha256"] != raw_hashes(data_dir, set_id, [summary["annotator"]]):
        return False
    if summary.get("source") == "reviewed":  # FR-22: the reviews are as adopted, too
        from evidence_mapper.annotate.review import reviews_current  # import cycle

        return reviews_current(data_dir, set_id, summary)
    return True
