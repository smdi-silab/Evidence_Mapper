"""Conditional pair-label scoring on dev (spec 007 FR-12, R2; design §6.2).

On gold pairs with gold occurrence text as input. A predicted `INDETERMINATE` is an
abstention: excluded from precision, counted as a miss for recall. A missing prediction
(schema failure) is counted as a miss and reported. Per-label P, R and F1 are given for the
five decisive labels; `INDETERMINATE` gets the abstention rate and the predicted labels on
gold `INDETERMINATE` pairs instead.
"""

from __future__ import annotations

from collections import Counter

from pydantic import BaseModel

from evidence_mapper.annotate.models import PairLabel
from evidence_mapper.evaluation.wilson import Rate, f1

DECISIVE = [label for label in PairLabel if label != PairLabel.INDETERMINATE]
MACRO_MIN_GOLD = 30  # R2: macro F1 over labels with at least this many gold pairs


class LabelScore(BaseModel):
    precision: Rate
    recall: Rate
    f1: float | None


class PairScore(BaseModel):
    labels: dict[str, LabelScore]
    gold_counts: dict[str, int]
    macro_f1: float | None
    macro_labels: list[str]
    false_direct_conflicts: int
    direct_conflict_precision: Rate
    conflict_coverage: Rate
    abstention: Rate
    missing: int
    on_gold_indeterminate: dict[str, int]
    confusion: dict[str, dict[str, int]]  # gold -> predicted (or "missing") -> count


def score_pairs(gold: dict[str, PairLabel], predicted: dict[str, PairLabel | None]) -> PairScore:
    """`gold` and `predicted` map pair IDs to labels; scored over the gold pairs."""
    ids = sorted(gold)
    pred = {pid: predicted.get(pid) for pid in ids}
    gold_counts = Counter(gold[p].value for p in ids)
    labels: dict[str, LabelScore] = {}
    for label in DECISIVE:
        tp = sum(1 for p in ids if gold[p] == label and pred[p] == label)
        n_pred = sum(1 for p in ids if pred[p] == label)
        n_gold = gold_counts.get(label.value, 0)
        precision, recall = Rate.of(tp, n_pred), Rate.of(tp, n_gold)
        labels[label.value] = LabelScore(
            precision=precision, recall=recall, f1=f1(precision.p, recall.p)
        )
    macro_labels = [
        lab.value for lab in DECISIVE if gold_counts.get(lab.value, 0) >= MACRO_MIN_GOLD
    ]
    f1s = [labels[lab].f1 for lab in macro_labels]
    macro = sum(x or 0.0 for x in f1s) / len(f1s) if f1s else None
    conflicts = (PairLabel.DIRECT_CONFLICT, PairLabel.PARTIAL_OR_QUALIFIED_CONFLICT)
    gold_conf = [p for p in ids if gold[p] in conflicts]
    confusion: dict[str, dict[str, int]] = {}
    for p in ids:
        row = confusion.setdefault(gold[p].value, {})
        col = pred[p].value if pred[p] is not None else "missing"
        row[col] = row.get(col, 0) + 1
    return PairScore(
        labels=labels,
        gold_counts=dict(sorted(gold_counts.items())),
        macro_f1=macro,
        macro_labels=macro_labels,
        false_direct_conflicts=sum(
            1 for p in ids if pred[p] == PairLabel.DIRECT_CONFLICT and gold[p] != pred[p]
        ),
        direct_conflict_precision=labels[PairLabel.DIRECT_CONFLICT.value].precision,
        conflict_coverage=Rate.of(
            sum(1 for p in gold_conf if pred[p] in conflicts), len(gold_conf)
        ),
        abstention=Rate.of(sum(1 for p in ids if pred[p] == PairLabel.INDETERMINATE), len(ids)),
        missing=sum(1 for p in ids if pred[p] is None),
        on_gold_indeterminate=dict(
            Counter(
                (pred[p].value if pred[p] is not None else "missing")
                for p in ids
                if gold[p] == PairLabel.INDETERMINATE
            )
        ),
        confusion=confusion,
    )
