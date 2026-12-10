"""B canonicalization: whole-list clustering within each issue (spec 007 FR-9; MP-05; plan 007
R2 "W").

**Readings fixed before any scored run (2026-12-09).**
- A bucket is one (kind, primary issue), as the W prompt says ("the same kind ... the same
  issue") and as the T16 smoke input rule used. Items are sorted by ID and shown as
  `i001`, `i002`, ... in the `w` view (`models.items`); the output's item IDs are checked to
  cover every input exactly once (`WholeListGroups`, validation context `item_ids`).
- A bucket of one item is a group of one, without a call.
- A failed call (schema-invalid after retries, or an infrastructure error) leaves every item
  of its bucket a group of one. It is counted.
- No scope veto: B's grouping is the model's alone; the veto belongs to C (plan 007).

Groups are returned sorted, each with sorted members, singletons included (TX-06).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from evidence_mapper.canonicalization.schemas import WholeListGroups
from evidence_mapper.models.client import (
    AttemptNote,
    CallRecord,
    DataBlock,
    ModelClient,
    ModelRequest,
)
from evidence_mapper.models.items import StatementItem, render_item
from evidence_mapper.models.prompts import Prompt

WHOLE_LIST_VERSION = "v1"
REASONING_EFFORT = "low"


@dataclass(frozen=True)
class Bucket:
    kind: str
    issue: str
    item_ids: tuple[str, ...]  # sorted

    @property
    def key(self) -> str:
        return f"{self.kind}|{self.issue}"

    def local_ids(self) -> dict[str, str]:
        """Item ID -> the ID W sees (i001, ...)."""
        return {iid: f"i{n:03d}" for n, iid in enumerate(self.item_ids, start=1)}


def buckets(items: Sequence[StatementItem], primary_issue: Mapping[str, str]) -> list[Bucket]:
    by_key: dict[tuple[str, str], list[str]] = {}
    for it in items:
        by_key.setdefault((it.kind.value, primary_issue[it.item_id]), []).append(it.item_id)
    return [Bucket(k, i, tuple(sorted(ids))) for (k, i), ids in sorted(by_key.items())]


def request_for(
    model_id: str, prompt: Prompt, bucket: Bucket, items: Mapping[str, StatementItem], cap: int
) -> ModelRequest:
    local = bucket.local_ids()
    blocks = [
        DataBlock(
            block_id=local[iid],
            text=render_item(items[iid].model_copy(update={"item_id": local[iid]}), "w"),
        )
        for iid in bucket.item_ids
    ]
    return ModelRequest(
        model_id=model_id,
        prompt_id=prompt.prompt_id,
        system_prompt=prompt.system,
        instructions=prompt.instructions,
        data_blocks=blocks,
        max_output_tokens=cap,
        reasoning_effort=REASONING_EFFORT,
    )


@dataclass
class WholeListResult:
    groups: list[list[str]]
    records: list[CallRecord]
    buckets: int
    singleton_buckets: int
    failed: int
    not_called: int
    bucket_groups: dict[str, list[list[str]] | None]  # bucket key -> groups; None: no answer
    # bucket key -> each attempt's note (no text), for every call made
    attempt_notes: dict[str, list[AttemptNote]] = field(default_factory=dict)


def cluster(
    client: ModelClient,
    items: Sequence[StatementItem],
    primary_issue: Mapping[str, str],
    model_id: str,
    prompt: Prompt,
    cap: int,
    may_call: Callable[[ModelRequest], bool] = lambda request: True,
    after_call: Callable[[CallRecord], None] = lambda record: None,
) -> WholeListResult:
    by_id = {it.item_id: it for it in items}
    groups: list[list[str]] = []
    records: list[CallRecord] = []
    per_bucket: dict[str, list[list[str]] | None] = {}
    notes: dict[str, list[AttemptNote]] = {}
    bs = buckets(items, primary_issue)
    singles = failed = not_called = 0
    for b in bs:
        if len(b.item_ids) == 1:
            singles += 1
            groups.append([b.item_ids[0]])
            per_bucket[b.key] = [[b.item_ids[0]]]
            continue
        request = request_for(model_id, prompt, b, by_id, cap)
        local = b.local_ids()
        if not may_call(request):
            not_called += 1
            groups += [[iid] for iid in b.item_ids]
            per_bucket[b.key] = None
            continue
        result = client.call(request, WholeListGroups, context={"item_ids": list(local.values())})
        records.append(result.record)
        notes[b.key] = list(result.attempt_notes)
        after_call(result.record)
        if result.output is None:
            failed += 1
            groups += [[iid] for iid in b.item_ids]
            per_bucket[b.key] = None
            continue
        back = {v: k for k, v in local.items()}
        found = [sorted(back[x] for x in g) for g in result.output.groups]
        groups += found
        per_bucket[b.key] = sorted(found)
    return WholeListResult(
        groups=sorted(sorted(g) for g in groups),
        records=records,
        buckets=len(bs),
        singleton_buckets=singles,
        failed=failed,
        not_called=not_called,
        bucket_groups=per_bucket,
        attempt_notes=notes,
    )
