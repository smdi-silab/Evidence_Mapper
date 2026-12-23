"""The model's run as the review's labels (g1r-qwen-review design Decision 2).

`qwen_labels` reads a run's `g0-outputs.json` (gitignored: it holds statements) and returns
G0b's `ReaderLabels`, so G0b's review page, review file and scoring take it unchanged:

- `propositions`: for each comment, the propositions of its valid calls, by grid sentence,
  in output order. Sentences with none are left out, so the page shows "none".
- `files`: every comment maps to the outputs file's SHA-256, so the review is bound to that
  exact file.
- `failed`: always empty.

It refuses a comment with no call, an invalid call, a sentence outside the comment's grid, a
sentence listed twice and a proposition that doesn't parse. Messages hold IDs only (SP-01).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from pydantic import ValidationError

from evidence_mapper.evaluation.g0 import reads as r
from evidence_mapper.evaluation.g0.grid import CommentGrid
from evidence_mapper.evaluation.g0b.review import ReaderLabels, ReviewError


class LabelsError(ReviewError):
    """The run's outputs can't be the review's labels. Nothing was shown or saved."""


def outputs_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def qwen_labels(
    outputs_path: Path, grids: Mapping[str, CommentGrid], comment_ids: Sequence[str]
) -> ReaderLabels:
    if not outputs_path.is_file():
        raise LabelsError(f"Refused: no outputs file at {outputs_path}")
    body = outputs_path.read_bytes()
    sha = hashlib.sha256(body).hexdigest()
    try:
        calls = json.loads(body)["calls"]
    except (ValueError, KeyError, TypeError):
        raise LabelsError(f"Refused: {outputs_path.name} isn't a run outputs file") from None
    wanted = set(comment_ids)
    by_comment: dict[str, list[dict]] = {c: [] for c in comment_ids}
    for call in calls:
        if call.get("comment_id") in wanted:
            by_comment[call["comment_id"]].append(call)
    problems: list[str] = []
    props: dict[str, dict[str, list[r.Proposition]]] = {}
    for cid in comment_ids:
        got = by_comment[cid]
        if not got:
            problems.append(f"{cid}: no call")
            continue
        bad = [c.get("call_id", "?") for c in got if not c.get("valid")]
        if bad:
            problems.append(f"{cid}: invalid call {', '.join(map(str, bad))}")
            continue
        if cid not in grids:
            problems.append(f"{cid}: no grid")
            continue
        sentences = {s.unit_id for s in grids[cid].sentences}
        units: dict[str, list[r.Proposition]] = {}
        for call in got:
            for unit in (call.get("output") or {}).get("units", []):
                uid = unit.get("unit_id")
                if uid not in sentences:
                    problems.append(
                        f"{cid}: call {call.get('call_id')} lists a sentence "
                        "outside the comment's grid"
                    )
                    continue
                if uid in units:
                    problems.append(f"{cid}: sentence {uid} listed twice")
                    continue
                try:
                    units[uid] = [r.Proposition.model_validate(p) for p in unit["propositions"]]
                except (ValidationError, KeyError, TypeError):
                    problems.append(f"{cid}: a proposition on {uid} doesn't parse")
                    units[uid] = []
        props[cid] = {u: ps for u, ps in units.items() if ps}
    if problems:
        raise LabelsError(
            "Refused: the run's outputs can't be reviewed (stop criterion 1: inputs changed):\n  "
            + "\n  ".join(problems)
        )
    return ReaderLabels(props, {c: sha for c in comment_ids}, [])


def counts(labels: ReaderLabels) -> dict[str, int]:
    """Comments, propositions by kind, and comments with at least one proposition."""
    by_kind: dict[str, int] = {}
    for units in labels.propositions.values():
        for ps in units.values():
            for p in ps:
                by_kind[p.kind.value] = by_kind.get(p.kind.value, 0) + 1
    return {
        "comments": len(labels.files),
        "propositions": sum(by_kind.values()),
        "claims": by_kind.get("claim", 0),
        "recommendations": by_kind.get("recommendation", 0),
        "comments_with_propositions": sum(
            1 for units in labels.propositions.values() if any(units.values())
        ),
    }
