"""The guard every `g0` command runs first (g0-unit design Decision 1; AM-06).

G0 may use three groups of development comments, and nothing else:

- **dev30:** the comments of the dev30 set, for every command;
- **pilot:** the 23 comments of the four pilot sets (task10 a to d), for smoke runs only;
- **fresh:** fallback 2's fresh set: the first 10 dev clusters, in split order, that dev30
  and the pilot sets don't hold (`gate.md`, Fallback 2). It is derived from those five sets
  only, so creating a set for it later doesn't change which comments it holds.

Every comment is checked against the split index first (`annotate.tasks.refusals`): a
holdout comment, a comment outside the split or a non-representative is refused and named.
A set named `holdout` is refused by its name, before any manifest is opened. There is no
override flag.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evidence_mapper.annotate.inputs import AnnotateError, is_holdout
from evidence_mapper.annotate.inputs import set_id as make_set_id
from evidence_mapper.annotate.tasks import load_task_manifest, refusals
from evidence_mapper.split.lookup import SplitIndex

DEV30_SET = "dev30"
PILOT_SETS = ("task10", "task10b", "task10c", "task10d")
FRESH_N = 10


class G0Refusal(AnnotateError):
    """A comment or set outside what G0 may use. Nothing was read, written or called."""


class Scope(StrEnum):
    DEV30 = "dev30"
    PILOT = "pilot"
    FRESH = "fresh"


@dataclass(frozen=True)
class G0Sets:
    """Which sets define the three groups. Tests pass their own; the defaults are G0's."""

    dev30: str = DEV30_SET
    pilot: tuple[str, ...] = PILOT_SETS
    fresh_n: int = FRESH_N


@dataclass(frozen=True)
class Allowed:
    """Every comment G0 may use, with its group."""

    split_id: str
    scope: dict[str, Scope]

    def ids(self, scope: Scope) -> list[str]:
        return [c for c, s in self.scope.items() if s == scope]


def _set_comments(data_dir: Path, index: SplitIndex, set_id: str) -> list[str]:
    manifest = load_task_manifest(data_dir, set_id)
    if manifest.split_id != index.split_id:
        raise G0Refusal(f"{set_id}: built on split {manifest.split_id}, not {index.split_id}")
    return [t.comment_id for t in manifest.tasks]


def allowed(data_dir: Path, index: SplitIndex, sets: G0Sets = G0Sets()) -> Allowed:
    """The three groups, from the committed set manifests and the split index."""
    freeze_id = index.manifest.freeze_id
    scope: dict[str, Scope] = {}
    for cid in _set_comments(data_dir, index, make_set_id(freeze_id, sets.dev30)):
        scope[cid] = Scope.DEV30
    for name in sets.pilot:
        for cid in _set_comments(data_dir, index, make_set_id(freeze_id, name)):
            scope.setdefault(cid, Scope.PILOT)
    fresh = sorted(
        (c for c in index.manifest.clusters if c.side == "dev" and c.representative not in scope),
        key=lambda c: c.order,
    )[: sets.fresh_n]
    for c in fresh:
        scope[c.representative] = Scope.FRESH
    problems = refusals(index, list(scope))
    if problems:  # a set manifest holding a non-dev comment: never expected
        raise G0Refusal(_message(problems))
    return Allowed(index.split_id, scope)


def check_comments(
    data_dir: Path,
    index: SplitIndex,
    comment_ids: list[str],
    *,
    smoke: bool = False,
    sets: G0Sets = G0Sets(),
) -> list[str]:
    """Check comment IDs, in the given order. Raises `G0Refusal` naming every problem."""
    if not comment_ids:
        raise G0Refusal("No comments given")
    problems = refusals(index, comment_ids)
    if problems:
        raise G0Refusal(_message(problems))
    ok = allowed(data_dir, index, sets)
    for cid in comment_ids:
        s = ok.scope.get(cid)
        if s is None:
            problems.append(f"{cid}: not in dev30, the pilot sets or the fallback-2 fresh set")
        elif s == Scope.PILOT and not smoke:
            problems.append(f"{cid}: a pilot comment (smoke runs only)")
    if problems:
        raise G0Refusal(_message(problems))
    return list(comment_ids)


def check_set(
    data_dir: Path,
    index: SplitIndex,
    set_name: str,
    *,
    smoke: bool = False,
    sets: G0Sets = G0Sets(),
) -> list[str]:
    """A named set's comments, checked. The holdout set is refused by name, unopened."""
    sid = make_set_id(index.manifest.freeze_id, set_name)
    if is_holdout(sid):
        raise G0Refusal(_message([f"{sid}: the holdout set (G0 never touches the holdout)"]))
    return check_comments(
        data_dir, index, _set_comments(data_dir, index, sid), smoke=smoke, sets=sets
    )


def _message(problems: list[str]) -> str:
    return "Refused by the G0 guard; nothing was read or called:\n" + "\n".join(
        f"  {p}" for p in problems
    )
