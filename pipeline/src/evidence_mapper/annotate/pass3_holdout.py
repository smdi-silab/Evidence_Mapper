"""Holdout pass 3: blind tasks for the labeling agents and the import of their labels (spec
008 FR-5, FR-6, AC-6, AC-7; plan 008 §4; ADR 0026 items 1, 2 and 4).

**Tasks (FR-5).** Every pool pair becomes one task with a random ID (`t-` and 8 hex digits,
from the recorded seed). The order is shuffled with the same seed. A task holds the pair's
kind and, for each side, the gold group's issue and every member's statement, quote, known
scope fields and recommendation fields. It holds no pair ID, group ID, stratum, variant, rank,
prediction or score (AC-6). Tasks are written in slices of `SLICE` to the gitignored work dir,
one slice per fresh agent. The map from task ID to pair ID is kept apart, in the gitignored
annotations dir, where the agents are told not to look.

**Second reading (ADR 0026 item 4).** 50 pool pairs, drawn with `f"{seed}:second"`, get new
task IDs and a new order, in their own file for a second set of fresh agents.

**Import (FR-6, AC-7).** A labels file is a JSON list of objects with `task_id`, `label`,
`subtype`, `dimension`, `indeterminate_reason`, `uncertain` and `notes`. Every task of the
reading must be labeled once, and every record must pass `PairLabelRecord`'s checks;
otherwise nothing is written. Labels are stored as `PairLabelRecord`s under the annotator name
(`claude-draft` for the pool, `claude-draft-2` for the second reading).

Text goes only to the gitignored work and annotations dirs. The committed record
(`pass3.json`) holds seeds, counts and hashes.
"""

from __future__ import annotations

import json
import random
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from evidence_mapper.annotate.groups import Group
from evidence_mapper.annotate.inputs import (
    AnnotateError,
    RubricInfo,
    annotations_dir,
    manifests_dir,
    work_dir,
)
from evidence_mapper.annotate.ls_import import jsonl, raw_path
from evidence_mapper.annotate.models import (
    Occurrence,
    PairLabelRecord,
    PairSource,
    ScopeStatus,
)
from evidence_mapper.annotate.pool import PoolFile, PoolPair
from evidence_mapper.split.text import sha256_file

SLICE = 100
SECOND_READING = 50
FIRST = "claude-draft"
SECOND = "claude-draft-2"
READINGS = {FIRST: "first", SECOND: "second"}
SPAN_JOIN = " … "
INSTRUCTIONS = "docs/pass3-labeling-agent.md"
LABEL_FIELDS = (
    "task_id",
    "label",
    "subtype",
    "dimension",
    "indeterminate_reason",
    "uncertain",
    "notes",
)


def tasks_dir(data_dir: Path, set_id: str, reading: str) -> Path:
    return work_dir(data_dir, set_id) / "pass3" / reading


def keymap_path(data_dir: Path, set_id: str, reading: str) -> Path:
    return annotations_dir(data_dir, set_id) / "pass3" / f"keymap-{reading}.json"


def record_path(data_dir: Path, set_id: str) -> Path:
    return manifests_dir(data_dir, set_id) / "pass3.json"


# Tasks


def _member(o: Occurrence, pages: Mapping[tuple[str, int], str]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "statement": o.normalized_statement,
        "quote": SPAN_JOIN.join(pages[(s.doc_id, s.page)][s.start : s.end] for s in o.spans),
        "scope": {
            f.value: v.value
            for f, v in sorted(o.scope.items())
            if v.status != ScopeStatus.unknown and v.value
        },
    }
    for name in ("action", "target", "actor"):
        v = getattr(o, name)
        if v is not None and v.value:
            out[name] = v.value
    return out


def _side(g: Group, occ: Mapping[str, Occurrence], pages: Mapping[tuple[str, int], str]) -> dict:
    return {"issue": g.issue, "members": [_member(occ[m], pages) for m in g.members]}


def _ids(rng: random.Random, n: int) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    while len(out) < n:
        t = f"t-{rng.getrandbits(32):08x}"
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def build_tasks(
    pairs: Sequence[PoolPair],
    groups: Mapping[str, Group],
    occ: Mapping[str, Occurrence],
    pages: Mapping[tuple[str, int], str],
    seed: str,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Shuffled tasks and the task ID -> pair ID map."""
    rng = random.Random(seed)
    order = sorted(pairs, key=lambda p: p.pair_id)
    rng.shuffle(order)
    ids = _ids(rng, len(order))
    tasks = [
        {
            "task_id": tid,
            "kind": p.kind.value,
            "A": _side(groups[p.a], occ, pages),
            "B": _side(groups[p.b], occ, pages),
        }
        for tid, p in zip(ids, order, strict=True)
    ]
    return tasks, {tid: p.pair_id for tid, p in zip(ids, order, strict=True)}


def second_sample(pool: PoolFile, seed: int, n: int = SECOND_READING) -> list[PoolPair]:
    ordered = sorted(pool.pairs, key=lambda p: p.pair_id)
    return random.Random(f"{seed}:second").sample(ordered, min(n, len(ordered)))


class TaskRecord(BaseModel):
    reading: str
    seed: str
    tasks: int
    slices: dict[str, str]  # file name -> SHA-256
    keymap_sha256: str


class ImportRecord(BaseModel):
    annotator: str
    reading: str
    labels: int
    labels_sha256: list[str]  # the agents' files, in the order given
    raw_sha256: str
    instructions_sha256: str
    rubric_version: str
    rubric_sha256: str


class Pass3Record(BaseModel):
    """Committed: seeds, counts and hashes only."""

    model_config = ConfigDict(extra="forbid")

    set_id: str
    pool_sha256: str
    instructions_sha256: str
    tasks: dict[str, TaskRecord] = {}
    imports: dict[str, ImportRecord] = {}


def load_record(data_dir: Path, set_id: str) -> Pass3Record | None:
    path = record_path(data_dir, set_id)
    if not path.is_file():
        return None
    return Pass3Record.model_validate_json(path.read_text(encoding="utf-8"))


def save_record(data_dir: Path, rec: Pass3Record) -> Path:
    path = record_path(data_dir, rec.set_id)
    path.write_text(
        json.dumps(rec.model_dump(mode="json"), indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return path


def _write_json(path: Path, data: Any) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as f:  # tasks are written once
        f.write(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    return sha256_file(path)


def write_tasks(
    data_dir: Path,
    set_id: str,
    reading: str,
    tasks: list[dict[str, Any]],
    keymap: dict[str, str],
    seed: str,
) -> TaskRecord:
    out = tasks_dir(data_dir, set_id, reading)
    if out.exists() and any(out.iterdir()):
        raise AnnotateError(f"Tasks for the {reading} reading exist already ({out})")
    slices = {}
    for n, start in enumerate(range(0, len(tasks), SLICE), start=1):
        name = f"tasks-{n:02d}.json"
        slices[name] = _write_json(out / name, tasks[start : start + SLICE])
    kp = keymap_path(data_dir, set_id, reading)
    return TaskRecord(
        reading=reading,
        seed=seed,
        tasks=len(tasks),
        slices=slices,
        keymap_sha256=_write_json(kp, keymap),
    )


# Import


def load_keymap(data_dir: Path, set_id: str, reading: str) -> dict[str, str]:
    path = keymap_path(data_dir, set_id, reading)
    if not path.is_file():
        raise AnnotateError(f"No task map for the {reading} reading: build the tasks first")
    return json.loads(path.read_text(encoding="utf-8"))


def parse_labels(
    files: Sequence[Path],
    keymap: Mapping[str, str],
    pool: PoolFile,
    annotator: str,
    rubric: RubricInfo,
) -> list[PairLabelRecord]:
    """AC-7: every task once, every record valid; otherwise `AnnotateError` naming each
    problem, and nothing is returned."""
    problems: list[str] = []
    entries: list[dict[str, Any]] = []
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as err:
            problems.append(f"{f.name}: not readable JSON ({err.__class__.__name__})")
            continue
        if not isinstance(data, list):
            problems.append(f"{f.name}: not a JSON list")
            continue
        entries += data
    by_pair = {p.pair_id: p for p in pool.pairs}
    seen: dict[str, int] = {}
    records: list[PairLabelRecord] = []
    for i, e in enumerate(entries):
        tid = e.get("task_id") if isinstance(e, dict) else None
        if tid not in keymap:
            problems.append(f"entry {i}: unknown task {tid!r}")
            continue
        seen[tid] = seen.get(tid, 0) + 1
        extra = set(e) - set(LABEL_FIELDS)
        if extra:
            problems.append(f"{tid}: unexpected fields {sorted(extra)}")
            continue
        p = by_pair[keymap[tid]]
        try:
            records.append(
                PairLabelRecord(
                    pair_id=p.pair_id,
                    a=p.a,
                    b=p.b,
                    kind=p.kind,
                    label=e.get("label"),
                    subtype=e.get("subtype"),
                    dimension=e.get("dimension"),
                    indeterminate_reason=e.get("indeterminate_reason"),
                    annotator=annotator,
                    pair_source=PairSource.pooled,
                    uncertain=bool(e.get("uncertain", False)),
                    notes=e.get("notes"),
                    rubric_version=rubric.version,
                    rubric_sha256=rubric.sha256,
                )
            )
        except ValidationError as err:
            msgs = "; ".join(x["msg"] for x in err.errors())
            problems.append(f"{tid}: invalid label ({msgs})")
    problems += [f"{t}: labeled {n} times" for t, n in sorted(seen.items()) if n > 1]
    problems += [f"{t}: not labeled" for t in sorted(set(keymap) - set(seen))]
    if problems:
        raise AnnotateError(
            "Labels refused; nothing was written:\n" + "\n".join(f"  {p}" for p in problems)
        )
    return sorted(records, key=lambda r: r.pair_id)


def write_labels(
    data_dir: Path, set_id: str, annotator: str, records: list[PairLabelRecord]
) -> tuple[Path, str]:
    path = raw_path(data_dir, set_id, annotator, 3, "pair_labels")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise AnnotateError(f"{annotator}'s pass 3 labels exist already ({path})")
    path.write_text(jsonl(records), encoding="utf-8")
    return path, sha256_file(path)


def load_labels(data_dir: Path, set_id: str, annotator: str) -> list[PairLabelRecord]:
    path = raw_path(data_dir, set_id, annotator, 3, "pair_labels")
    if not path.is_file():
        raise AnnotateError(f"No pass 3 labels from {annotator}")
    return [
        PairLabelRecord.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line
    ]
