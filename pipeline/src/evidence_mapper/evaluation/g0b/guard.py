"""The guard every `g0b` command runs first (g0b-acceptability design Decision 1; AM-06).

G0b may use three groups of development comments, and nothing else:

- **dev30:** the comments of the dev30 set, for A and V;
- **pilot:** the 23 comments of the four pilot sets (task10 a to d), for smoke runs only;
- **pool:** the anchor pool, every dev cluster's representative that neither dev30 nor the
  pilot sets hold (91 for split1). It is derived from those five sets and the split only.

Every comment is checked against the split index first (`annotate.tasks.refusals`): a
holdout comment, a comment outside the split or a non-representative is refused and named.
A set named `holdout` is refused by its name, before any manifest is opened. There is no
override flag.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from evidence_mapper.annotate.inputs import AnnotateError, is_holdout
from evidence_mapper.annotate.inputs import set_id as make_set_id
from evidence_mapper.annotate.tasks import load_task_manifest, refusals
from evidence_mapper.evaluation.g0.guard import DEV30_SET, PILOT_SETS
from evidence_mapper.split.lookup import SplitIndex

SPLIT_ID = "EPA-HQ-OW-2023-0222.v1.split1"  # gate.md, Inputs


class G0bRefusal(AnnotateError):
    """A comment or set outside what G0b may use. Nothing was read, written or called."""


class Scope(StrEnum):
    DEV30 = "dev30"
    PILOT = "pilot"
    POOL = "pool"


@dataclass(frozen=True)
class G0bSets:
    """Which sets define the groups. Tests pass their own; the defaults are G0b's."""

    dev30: str = DEV30_SET
    pilot: tuple[str, ...] = PILOT_SETS


@dataclass(frozen=True)
class Allowed:
    """Every comment G0b may use, with its group. `pool` is in split order."""

    split_id: str
    scope: dict[str, Scope]
    pool_order: dict[str, int]  # pool comment -> its cluster's split order

    def ids(self, scope: Scope) -> list[str]:
        ids = [c for c, s in self.scope.items() if s == scope]
        if scope == Scope.POOL:
            ids.sort(key=lambda c: self.pool_order[c])
        return ids


def _set_comments(data_dir: Path, index: SplitIndex, set_id: str) -> list[str]:
    manifest = load_task_manifest(data_dir, set_id)
    if manifest.split_id != index.split_id:
        raise G0bRefusal(f"{set_id}: built on split {manifest.split_id}, not {index.split_id}")
    return [t.comment_id for t in manifest.tasks]


def allowed(data_dir: Path, index: SplitIndex, sets: G0bSets = G0bSets()) -> Allowed:
    """The three groups, from the committed set manifests and the split index."""
    freeze_id = index.manifest.freeze_id
    scope: dict[str, Scope] = {}
    for cid in _set_comments(data_dir, index, make_set_id(freeze_id, sets.dev30)):
        scope[cid] = Scope.DEV30
    for name in sets.pilot:
        for cid in _set_comments(data_dir, index, make_set_id(freeze_id, name)):
            scope.setdefault(cid, Scope.PILOT)
    pool_order: dict[str, int] = {}
    for c in index.manifest.clusters:
        if c.side == "dev" and c.representative not in scope:
            pool_order[c.representative] = c.order
    for cid in pool_order:
        scope[cid] = Scope.POOL
    problems = refusals(index, list(scope))
    if problems:  # a set manifest holding a non-dev comment: never expected
        raise G0bRefusal(_message(problems))
    return Allowed(index.split_id, scope, pool_order)


def check_comments(
    data_dir: Path,
    index: SplitIndex,
    comment_ids: list[str],
    *,
    scopes: Iterable[Scope] = (Scope.DEV30, Scope.POOL),
    smoke: bool = False,
    sets: G0bSets = G0bSets(),
) -> list[str]:
    """Check comment IDs, in the given order, against the groups a command may use.
    Pilot comments pass only with `smoke`. Raises `G0bRefusal` naming every problem."""
    if not comment_ids:
        raise G0bRefusal("No comments given")
    problems = refusals(index, comment_ids)
    if problems:
        raise G0bRefusal(_message(problems))
    ok = allowed(data_dir, index, sets)
    wanted = set(scopes)
    for cid in comment_ids:
        s = ok.scope.get(cid)
        if s is None:
            problems.append(f"{cid}: not in dev30, the pilot sets or the anchor pool")
        elif s == Scope.PILOT and not smoke:
            problems.append(f"{cid}: a pilot comment (smoke runs only)")
        elif s != Scope.PILOT and s not in wanted:
            problems.append(f"{cid}: in {s}, which this command doesn't use")
    if problems:
        raise G0bRefusal(_message(problems))
    return list(comment_ids)


def check_set(
    data_dir: Path,
    index: SplitIndex,
    set_name: str,
    *,
    smoke: bool = False,
    sets: G0bSets = G0bSets(),
) -> list[str]:
    """A named set's comments, checked. The holdout set is refused by name, unopened."""
    sid = make_set_id(index.manifest.freeze_id, set_name)
    if is_holdout(sid):
        raise G0bRefusal(_message([f"{sid}: the holdout set (G0b never touches the holdout)"]))
    scopes = (Scope.DEV30,) if set_name == sets.dev30 else ()
    return check_comments(
        data_dir,
        index,
        _set_comments(data_dir, index, sid),
        scopes=scopes,
        smoke=smoke,
        sets=sets,
    )


def pool(data_dir: Path, index: SplitIndex, sets: G0bSets = G0bSets()) -> list[str]:
    """The anchor pool's comments, in split order."""
    return allowed(data_dir, index, sets).ids(Scope.POOL)


def _message(problems: list[str]) -> str:
    return "Refused by the G0b guard; nothing was read or called:\n" + "\n".join(
        f"  {p}" for p in problems
    )
