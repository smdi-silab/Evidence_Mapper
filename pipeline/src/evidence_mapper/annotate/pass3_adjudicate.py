"""Pass 3 adjudication on a dev set (the lead's decision, 2026-12-09; rubric §5).

Two annotators' pass 3 labels are merged into one target: a pair where they agree on label,
subtype, dimension and indeterminate reason keeps that label; every other pair takes the
adjudicator's decision, given with a reason (as pass 1's adjudication records do).
Decisions must cover exactly the disagreements.

Outputs:
- `data/annotations/dev/<set>/adjudicated/pass3.pair_labels.jsonl` (gitignored): one record
  per pair, annotator `adjudicated`; `uncertain` if either annotator or the decision said so;
  no notes.
- `data/annotations/dev/<set>/adjudication.pass3.json` (gitignored): one record per
  disagreement, with both raw values, the final value, the reason and who decided.
- `data/manifests/annotation/<set>/pass3-adjudication.json` (committed): counts and hashes
  only.

Holdout sets are refused (their pass 3 belongs to a later spec).
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from evidence_mapper.annotate import ls_import
from evidence_mapper.annotate.adjudicate import ADJUDICATED
from evidence_mapper.annotate.inputs import (
    AnnotateError,
    annotations_dir,
    manifests_dir,
    refuse_holdout,
)
from evidence_mapper.annotate.models import (
    AdjudicationRecord,
    Dimension,
    IndeterminateReason,
    PairLabel,
    PairLabelRecord,
    Subtype,
)
from evidence_mapper.split.text import sha256_file

ANNOTATOR = "adjudicated"


class Pass3Decision(BaseModel):
    pair_id: str
    label: PairLabel
    subtype: Subtype | None = None
    dimension: Dimension | None = None
    indeterminate_reason: IndeterminateReason | None = None
    uncertain: bool = False
    reason: str


class Pass3Decisions(BaseModel):
    decided_by: str
    decided_on: str
    rubric: str
    decisions: list[Pass3Decision]


def _key(r: PairLabelRecord | Pass3Decision) -> tuple[Any, ...]:
    return (r.label, r.subtype, r.dimension, r.indeterminate_reason)


def _value(r: PairLabelRecord | Pass3Decision) -> dict[str, Any]:
    return {
        "label": r.label.value,
        "subtype": r.subtype and r.subtype.value,
        "dimension": r.dimension and r.dimension.value,
        "indeterminate_reason": r.indeterminate_reason and r.indeterminate_reason.value,
    }


def disagreements(a: list[PairLabelRecord], b: list[PairLabelRecord]) -> list[str]:
    ra, rb = {r.pair_id: r for r in a}, {r.pair_id: r for r in b}
    if set(ra) != set(rb):
        raise AnnotateError("The two annotators labeled different pairs")
    return sorted(p for p in ra if _key(ra[p]) != _key(rb[p]))


def build(
    a: list[PairLabelRecord], b: list[PairLabelRecord], decisions: Pass3Decisions
) -> tuple[list[PairLabelRecord], list[AdjudicationRecord]]:
    ra, rb = {r.pair_id: r for r in a}, {r.pair_id: r for r in b}
    todo = set(disagreements(a, b))
    by_pair = {d.pair_id: d for d in decisions.decisions}
    if set(by_pair) != todo or len(by_pair) != len(decisions.decisions):
        missing, extra = sorted(todo - set(by_pair)), sorted(set(by_pair) - todo)
        raise AnnotateError(
            f"Decisions must cover exactly the disagreements: missing {missing}, "
            f"not disagreements {extra}"
        )
    records, adj = [], []
    for pid in sorted(ra, key=lambda p: ra[p].pair_id):
        x, y = ra[pid], rb[pid]
        d = by_pair.get(pid)
        src = d if d is not None else x
        records.append(
            PairLabelRecord(
                pair_id=pid,
                a=x.a,
                b=x.b,
                kind=x.kind,
                label=src.label,
                subtype=src.subtype,
                dimension=src.dimension,
                indeterminate_reason=src.indeterminate_reason,
                annotator=ANNOTATOR,
                pair_source=x.pair_source,
                uncertain=x.uncertain or y.uncertain or (d is not None and d.uncertain),
                rubric_version=x.rubric_version,
            )
        )
        if d is not None:
            adj.append(
                AdjudicationRecord(
                    item_id=pid,
                    field="pair_label",
                    value_a=_value(x),
                    value_b=_value(y),
                    final_value=_value(d),
                    reason=d.reason,
                    decided_by=decisions.decided_by,
                )
            )
    return records, adj


def target_path(data_dir: Path, set_id: str) -> Path:
    return annotations_dir(data_dir, set_id) / ADJUDICATED / "pass3.pair_labels.jsonl"


def adjudicate(
    data_dir: Path, set_id: str, annotator_a: str, annotator_b: str, decisions_path: Path
) -> dict[str, Any]:
    refuse_holdout(set_id, "annotate adjudicate3")
    paths = [
        ls_import.raw_path(data_dir, set_id, w, 3, "pair_labels")
        for w in (annotator_a, annotator_b)
    ]
    for p in paths:
        if not p.is_file():
            raise AnnotateError(f"No pass 3 labels at {p}")
    a, b = (
        [PairLabelRecord.model_validate_json(x) for x in p.read_text().splitlines() if x]
        for p in paths
    )
    decisions = Pass3Decisions.model_validate_json(decisions_path.read_text(encoding="utf-8"))
    records, adj = build(a, b, decisions)

    out = target_path(data_dir, set_id)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(ls_import.jsonl(records), encoding="utf-8")
    adj_path = annotations_dir(data_dir, set_id) / "adjudication.pass3.json"
    adj_path.write_text(
        json.dumps([r.model_dump(mode="json") for r in adj], indent=1) + "\n", encoding="utf-8"
    )
    agreed_label = sum(1 for r in adj if r.value_a["label"] == r.value_b["label"])
    summary: dict[str, Any] = {
        "set_id": set_id,
        "annotators": [annotator_a, annotator_b],
        "decided_by": decisions.decided_by,
        "decided_on": decisions.decided_on,
        "rubric": decisions.rubric,
        "pairs": len(records),
        "disagreements": len(adj),
        "label_disagreements": len(adj) - agreed_label,
        "field_only_disagreements": agreed_label,
        "final_took_a_label": sum(1 for r in adj if r.final_value["label"] == r.value_a["label"]),
        "final_took_b_label": sum(1 for r in adj if r.final_value["label"] == r.value_b["label"]),
        "final_labels": dict(sorted(Counter(r.label.value for r in records).items())),
        "raw_sha256": {
            w: sha256_file(p) for w, p in zip((annotator_a, annotator_b), paths, strict=True)
        },
        "decisions_sha256": sha256_file(decisions_path),
        "target_sha256": sha256_file(out),
        "adjudication_sha256": sha256_file(adj_path),
    }
    mpath = manifests_dir(data_dir, set_id) / "pass3-adjudication.json"
    mpath.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary["manifest_path"] = str(mpath)
    return summary


def load_target(data_dir: Path, set_id: str) -> list[PairLabelRecord]:
    path = target_path(data_dir, set_id)
    if not path.is_file():
        raise AnnotateError(f"No adjudicated pass 3 labels for {set_id}: run annotate adjudicate3")
    return [PairLabelRecord.model_validate_json(x) for x in path.read_text().splitlines() if x]
