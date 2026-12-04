"""Turn a Claude annotator's pass 1 answers into a Label Studio 1.23.2-shaped export.

Usage: python convert.py <task-file> <answers-file> <export-file>

Quotes are resolved to code-point offsets in each task's text; a quote that is missing or
ambiguous stops the conversion, naming the comment and occurrence (never the text). The export
then goes through `evidence-mapper annotate import`, which checks every span against the freeze.
"""

import json
import sys
from pathlib import Path
from typing import Any

SCOPE_FIELDS = ["population", "timeframe", "geography", "measurement_basis", "condition", "modality"]
REC_FIELDS = ["action", "target", "actor"]


class Problem(Exception):
    pass


def find(text: str, needle: str, nth: int, start: int = 0) -> int:
    if not needle:
        raise Problem("empty quote")
    at, found = start - 1, []
    while True:
        at = text.find(needle, at + 1)
        if at < 0:
            break
        found.append(at)
    if not found:
        raise Problem("quote not found")
    if nth == 0 and len(found) > 1:
        raise Problem(f"quote occurs {len(found)} times; give nth")
    k = max(nth, 1)
    if k > len(found):
        raise Problem(f"nth {k} but the quote occurs {len(found)} times")
    return found[k - 1]


def resolve(text: str, span: dict[str, Any]) -> tuple[int, int]:
    nth = int(span.get("nth", 0))
    if "quote" in span:
        s = find(text, span["quote"], nth)
        return s, s + len(span["quote"])
    if "from" in span and "to" in span:
        s = find(text, span["from"], nth)
        e = text.find(span["to"], s)
        if e < 0:
            raise Problem("'to' not found after 'from'")
        return s, e + len(span["to"])
    raise Problem("span needs 'quote' or 'from' and 'to'")


class Builder:
    def __init__(self, text: str) -> None:
        self.text = text
        self.result: list[dict[str, Any]] = []
        self.n = 0
        self.by_span: dict[tuple[str, int, int], str] = {}

    def region(self, label: str, span: dict[str, Any], reuse: bool = False) -> tuple[str, int, int]:
        s, e = resolve(self.text, span)
        key = (label, s, e)
        if reuse and key in self.by_span:
            return self.by_span[key], s, e
        self.n += 1
        rid = f"r{self.n}"
        self.result.append(
            {
                "id": rid,
                "from_name": "region",
                "to_name": "text",
                "type": "labels",
                "origin": "manual",
                "value": {"start": s, "end": e, "text": self.text[s:e], "labels": [label]},
            }
        )
        self.by_span[key] = rid
        return rid, s, e

    def field(self, rid: str, s: int, e: int, name: str, value: Any) -> None:
        if value is None or value == [] or value == "":
            return
        if isinstance(value, list):
            kind, v = "choices", {"choices": [str(x) for x in value]}
        else:
            kind, v = "textarea", {"text": [str(value)]}
        self.result.append(
            {"id": rid, "from_name": name, "to_name": "text", "type": kind,
             "value": {"start": s, "end": e} | v, "origin": "manual"}
        )

    def relation(self, a: str, b: str, label: str) -> None:
        self.result.append(
            {"from_id": a, "to_id": b, "type": "relation", "direction": "right", "labels": [label]}
        )


def convert_task(task: dict[str, Any], answer: dict[str, Any]) -> list[dict[str, Any]]:
    b = Builder(task["data"]["text"])
    occ_ids: dict[str, str] = {}
    pending: list[tuple[str, Any]] = []
    for o in answer.get("occurrences", []):
        oid = o.get("id", "?")
        try:
            label = {"claim": "CLAIM", "recommendation": "RECOMMENDATION"}[o["kind"]]
            rid, s, e = b.region(label, o["span"])
            occ_ids[oid] = rid
            b.field(rid, s, e, "statement", o.get("statement"))
            b.field(rid, s, e, "issue_primary", [o["issue_primary"]] if o.get("issue_primary") else None)
            b.field(rid, s, e, "issue_secondary", [o["issue_secondary"]] if o.get("issue_secondary") else None)
            b.field(rid, s, e, "evidence_status", [o["evidence_status"]] if o.get("evidence_status") else None)
            for f in SCOPE_FIELDS:
                sc = (o.get("scope") or {}).get(f) or {}
                if f == "modality":
                    b.field(rid, s, e, f"scope_{f}_value", [sc["value"]] if sc.get("value") else None)
                else:
                    b.field(rid, s, e, f"scope_{f}_value", sc.get("value"))
                b.field(rid, s, e, f"scope_{f}_status", [sc.get("status") or "unknown"])
                if sc.get("span"):
                    pending.append(("scope", (rid, f, sc["span"])))
            if label == "RECOMMENDATION":
                for f in REC_FIELDS:
                    rv = o.get(f) or {}
                    b.field(rid, s, e, f"{f}_value", rv.get("value"))
                    b.field(rid, s, e, f"{f}_status", [rv.get("status") or "unknown"])
            if o.get("uncertain"):
                b.field(rid, s, e, "uncertain", ["uncertain"])
            b.field(rid, s, e, "notes", o.get("notes"))
            for r in o.get("restatements") or []:
                pending.append(("restates", (rid, r)))
            for p in o.get("premises") or []:
                pending.append(("premise", (rid, p)))
        except (Problem, KeyError) as err:
            raise Problem(f"{answer.get('comment_id')} occurrence {oid}: {err}") from err
    for kind, args in pending:
        try:
            if kind == "scope":
                rid, f, span = args
                sid, _, _ = b.region("SCOPE_SPAN", span)
                b.relation(sid, rid, f"scope:{f}")
            elif kind == "restates":
                rid, span = args
                sid, _, _ = b.region("RESTATEMENT", span)
                b.relation(sid, rid, "restates")
            else:
                rid, p = args
                claim = occ_ids[p["claim"]]
                b.relation(rid, claim, "justified_by")
                if p.get("cue"):
                    cid, _, _ = b.region("CUE", p["cue"], reuse=True)
                    b.relation(cid, claim, "cue")
        except (Problem, KeyError) as err:
            raise Problem(f"{answer.get('comment_id')} {kind}: {err}") from err
    for i, ev in enumerate(answer.get("evidence", []), start=1):
        try:
            eid, s, e = b.region("EVIDENCE", ev["span"])
            b.field(eid, s, e, "source_type", [ev["source_type"]])
            b.field(eid, s, e, "included", ["included" if ev["included"] else "not_included"])
            b.field(eid, s, e, "link_basis", [ev["link_basis"]])
            for oid in ev["supports"]:
                b.relation(eid, occ_ids[oid], "evidence_for")
        except (Problem, KeyError) as err:
            raise Problem(f"{answer.get('comment_id')} evidence {i}: {err}") from err
    # dedupe identical cue relations (a cue shared by two premises to the same claim)
    seen, out = set(), []
    for r in b.result:
        key = json.dumps(r, sort_keys=True)
        if r.get("type") == "relation" and key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def main() -> None:
    task_file, answers_file, export_file = map(Path, sys.argv[1:4])
    tasks = json.loads(task_file.read_text(encoding="utf-8"))
    answers = {a["comment_id"]: a for a in json.loads(answers_file.read_text(encoding="utf-8"))}
    export, problems = [], []
    for i, task in enumerate(tasks, start=1):
        cid = task["data"]["comment_id"]
        if cid not in answers:
            problems.append(f"{cid}: no answer")
            continue
        try:
            result = convert_task(task, answers[cid])
        except Problem as err:
            problems.append(str(err))
            continue
        export.append(
            {
                "id": i,
                "data": task["data"],
                "annotations": [
                    {
                        "id": i,
                        "result": result,
                        "was_cancelled": False,
                        "lead_time": None,
                        "created_at": "2026-12-04T00:00:00Z",
                        "updated_at": "2026-12-04T00:00:00Z",
                    }
                ],
            }
        )
    if problems:
        sys.exit("Not converted:\n" + "\n".join(f"- {p}" for p in problems))
    export_file.parent.mkdir(parents=True, exist_ok=True)
    export_file.write_text(json.dumps(export, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Wrote {export_file}: {len(export)} tasks")


if __name__ == "__main__":
    main()
