"""The guard every `g1r` command runs first (g1r-qwen-review design Decision 4; AM-06).

G1r reviews dev30's comments less the two long technical reports (`constants.EXCLUDED`):
28 comments. The split lookup is G0b's (`g0b/guard.py`): every comment must be in split1's
dev30 set, and a holdout comment, a comment outside the split or a non-representative is
refused and named. A list that isn't exactly dev30 less the excluded comments is refused.
There is no override flag.
"""

from __future__ import annotations

from pathlib import Path

from evidence_mapper.evaluation.g0b.guard import (
    G0bRefusal,
    G0bSets,
    Scope,
    check_comments,
    check_set,
)
from evidence_mapper.evaluation.g1r import constants as k
from evidence_mapper.split.lookup import SplitIndex

DEFAULT_SETS = G0bSets()


class G1rRefusal(G0bRefusal):
    """A comment or set outside what G1r may use. Nothing was read or shown."""


def _refuse(problems: list[str]) -> G1rRefusal:
    return G1rRefusal(
        "Refused by the G1r guard; nothing was read or shown:\n"
        + "\n".join(f"  {p}" for p in problems)
    )


def comments(data_dir: Path, index: SplitIndex, sets: G0bSets = DEFAULT_SETS) -> list[str]:
    """The comments under review: dev30, in its order, less the excluded long reports."""
    if index.split_id != k.SPLIT_ID:
        raise _refuse([f"split {index.split_id}, not {k.SPLIT_ID}"])
    try:
        dev30 = check_set(data_dir, index, sets.dev30, sets=sets)
    except G0bRefusal as err:
        raise G1rRefusal(str(err)) from None
    absent = [c for c in k.EXCLUDED if c not in dev30]
    if absent:
        raise _refuse([f"{c}: an excluded comment that isn't in dev30" for c in absent])
    keep = [c for c in dev30 if c not in k.EXCLUDED]
    if len(keep) != k.N_COMMENTS:
        raise _refuse([f"{len(keep)} comments, not {k.N_COMMENTS}"])
    return keep


def check_ids(
    data_dir: Path, index: SplitIndex, ids: list[str], sets: G0bSets = DEFAULT_SETS
) -> list[str]:
    """Check a given list: each in split1's dev30 set and none holdout (G0b's lookup), none
    an excluded long report, and the whole equal to `comments()`."""
    problems = [f"{c}: a long technical report, left out of G1r" for c in ids if c in k.EXCLUDED]
    if problems:
        raise _refuse(problems)
    try:
        check_comments(data_dir, index, ids, scopes=(Scope.DEV30,), sets=sets)
    except G0bRefusal as err:
        raise G1rRefusal(str(err)) from None
    want = comments(data_dir, index, sets)
    if sorted(ids) != sorted(want):
        extra = sorted(set(ids) - set(want))
        lacking = sorted(set(want) - set(ids))
        raise _refuse(
            [f"{c}: not one of G1r's comments" for c in extra]
            + [f"{c}: one of G1r's comments, not given" for c in lacking]
        )
    return list(ids)
