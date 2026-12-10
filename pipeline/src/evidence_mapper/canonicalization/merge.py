"""C's merge with cannot-link constraints and the scope veto (spec 007 FR-9; plan 007
"C canonicalization"; fixed in advance, not tuned).

- **Scope veto:** two items can't share a group when any of the six scope fields, modality
  included, is explicit on both sides with different normalized values
  (`models.items.explicit_differences`).
- **Merge:** union-find over `equivalent` judgments, applied in descending cosine order (ties
  by pair IDs). A union is skipped if it would put two items in one group that have a
  `not_equivalent` judgment or a scope veto between them (cannot-link), checked over every
  cross pair of the two groups being joined.

Groups are returned sorted, each with sorted members, singletons included (TX-06).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from pydantic import BaseModel, ConfigDict

from evidence_mapper.models.items import SCOPE_FIELDS, FieldValue, explicit_differences

MERGE_VERSION = "v1"


def scope_veto(a: Mapping[str, FieldValue], b: Mapping[str, FieldValue]) -> list[str]:
    """The fields that veto merging a and b (empty: no veto)."""
    return explicit_differences(dict(a), dict(b), SCOPE_FIELDS)


class Judged(BaseModel):
    """One judged candidate pair."""

    model_config = ConfigDict(frozen=True)

    a: str
    b: str
    cosine: float
    equivalent: bool


class MergeResult(BaseModel):
    groups: list[list[str]]
    unions: int
    skipped_cannot_link: int  # equivalent judgments whose union was skipped


def merge(
    item_ids: Iterable[str],
    judged: Iterable[Judged],
    scopes: Mapping[str, Mapping[str, FieldValue]],
) -> MergeResult:
    ids = sorted(set(item_ids))
    parent = {i: i for i in ids}
    members = {i: [i] for i in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    judged = list(judged)
    cannot = {frozenset((j.a, j.b)) for j in judged if not j.equivalent}
    vetoed: dict[frozenset[str], bool] = {}

    def blocked(x: str, y: str) -> bool:
        key = frozenset((x, y))
        if key in cannot:
            return True
        if key not in vetoed:
            vetoed[key] = bool(scope_veto(scopes.get(x, {}), scopes.get(y, {})))
        return vetoed[key]

    unions = skipped = 0
    for j in sorted(
        (j for j in judged if j.equivalent), key=lambda j: (-j.cosine, min(j.a, j.b), max(j.a, j.b))
    ):
        ra, rb = find(j.a), find(j.b)
        if ra == rb:
            continue
        if any(blocked(x, y) for x in members[ra] for y in members[rb]):
            skipped += 1
            continue
        keep, gone = (ra, rb) if ra < rb else (rb, ra)
        parent[gone] = keep
        members[keep] += members.pop(gone)
        unions += 1
    groups = sorted(sorted(m) for m in members.values())
    return MergeResult(groups=groups, unions=unions, skipped_cannot_link=skipped)
