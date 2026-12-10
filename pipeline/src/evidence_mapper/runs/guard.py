"""Dev-only guard for every model command (spec 007 FR-3, AC-1; AM-06).

A run names dev sets (`--set dev30`) and/or dev comment IDs. Before anything else is read or
any model is called, every comment is checked against the split:

- a set named `holdout` is refused by its name, before its manifest is opened;
- a set built on another split is refused;
- every comment, given directly or held by a set, must be a development representative
  (`annotate.tasks.refusals`); anything else is refused and named.

There is no override flag.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from evidence_mapper.annotate.inputs import AnnotateError, is_holdout
from evidence_mapper.annotate.inputs import set_id as make_set_id
from evidence_mapper.annotate.tasks import load_task_manifest, refusals
from evidence_mapper.split.lookup import SplitIndex


class GuardRefusal(AnnotateError):
    """The run includes something that isn't a development comment. Nothing was called."""


@dataclass(frozen=True)
class DevSelection:
    """The comments a run may use, in a stable order: sets first (in task order), then
    comment IDs given directly, without repeats."""

    split_id: str
    set_ids: tuple[str, ...]
    comment_ids: tuple[str, ...]


def check_dev_only(
    data_dir: Path,
    index: SplitIndex,
    freeze_id: str,
    set_names: list[str] | None = None,
    comment_ids: list[str] | None = None,
) -> DevSelection:
    """Resolve and check a run's comments. Raises `GuardRefusal` naming every problem."""
    set_names = set_names or []
    comment_ids = comment_ids or []
    if not set_names and not comment_ids:
        raise GuardRefusal("Name a dev set (--set) or dev comment IDs")

    problems: list[str] = []
    set_ids = [make_set_id(freeze_id, name) for name in set_names]
    held = [s for s in set_ids if is_holdout(s)]
    if held:
        # Refused by name: the holdout manifest is never opened here.
        problems += [f"{s}: the holdout set (dev sets only, AM-06)" for s in held]
        raise GuardRefusal(_message(problems))

    ordered: list[str] = []
    for sid in set_ids:
        manifest = load_task_manifest(data_dir, sid)
        if manifest.split_id != index.split_id:
            problems.append(f"{sid}: built on split {manifest.split_id}, not {index.split_id}")
            continue
        ordered += [t.comment_id for t in manifest.tasks]
    seen: set[str] = set()
    unique = [c for c in [*ordered, *comment_ids] if not (c in seen or seen.add(c))]
    problems += refusals(index, unique)
    if problems:
        raise GuardRefusal(_message(problems))
    return DevSelection(index.split_id, tuple(set_ids), tuple(unique))


def _message(problems: list[str]) -> str:
    return "Refused; no model was called:\n" + "\n".join(f"  {p}" for p in problems)
