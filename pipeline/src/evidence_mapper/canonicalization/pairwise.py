"""C canonicalization: candidate pairs, pairwise equivalence (Q) and the merge (spec 007 FR-9;
plan 007 "C canonicalization", R6).

**Readings fixed before any scored run (2026-12-09).**
- Candidates: same kind, sharing a primary or secondary issue (`UNMAPPED` counts), each
  item's top M neighbours by cosine: `retrieval.topk` in `issue_filtered` mode at K = M.
- A candidate pair with a scope veto (`merge.scope_veto`) is not sent to Q: it can never be
  merged, so the groups are the same with or without the call. It is counted.
- Q sees the pair with the lower item ID as block "A" and the higher as "B", in the `q` view
  (`models.items`).
- A failed call (schema-invalid after retries, or an infrastructure error) gives no judgment:
  no union and no cannot-link. It is counted.
- The merge is `merge.merge` (descending cosine, cannot-link, scope veto).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from evidence_mapper.canonicalization.merge import Judged, MergeResult, merge, scope_veto
from evidence_mapper.canonicalization.schemas import EquivalenceJudgment
from evidence_mapper.models.client import (
    AttemptNote,
    CallRecord,
    DataBlock,
    ModelClient,
    ModelRequest,
)
from evidence_mapper.models.items import StatementItem, render_item
from evidence_mapper.models.prompts import Prompt
from evidence_mapper.retrieval.embed import Vector, cosine
from evidence_mapper.retrieval.topk import RetrievalItem, candidates_by_k

PAIRWISE_VERSION = "v1"
REASONING_EFFORT = "low"


@dataclass(frozen=True)
class Candidate:
    a: str  # the lower item ID
    b: str
    cosine: float
    vetoed_by: tuple[str, ...] = ()


def candidates(
    items: Sequence[StatementItem],
    issues: Mapping[str, frozenset[str]],
    vectors: Mapping[str, Vector],
    m: int,
) -> list[Candidate]:
    """C's candidate pairs at M, sorted by (a, b), with their cosine and any scope veto."""
    by_id = {it.item_id: it for it in items}
    retrieval = [
        RetrievalItem(
            item_id=it.item_id, kind=it.kind, issues=issues[it.item_id], vector=vectors[it.item_id]
        )
        for it in items
    ]
    pairs = sorted(candidates_by_k(retrieval, "issue_filtered", ks=(m,))[m])
    return [
        Candidate(
            a,
            b,
            cosine(vectors[a], vectors[b]),
            tuple(scope_veto(by_id[a].scope, by_id[b].scope)),
        )
        for a, b in pairs
    ]


def request_for(
    model_id: str, prompt: Prompt, a: StatementItem, b: StatementItem, cap: int
) -> ModelRequest:
    return ModelRequest(
        model_id=model_id,
        prompt_id=prompt.prompt_id,
        system_prompt=prompt.system,
        instructions=prompt.instructions,
        data_blocks=[
            DataBlock(block_id="A", text=render_item(a, "q")),
            DataBlock(block_id="B", text=render_item(b, "q")),
        ],
        max_output_tokens=cap,
        reasoning_effort=REASONING_EFFORT,
    )


@dataclass
class PairwiseResult:
    merged: MergeResult
    judgments: dict[tuple[str, str], EquivalenceJudgment | None]  # None: call failed
    records: list[CallRecord]
    vetoed: int
    failed: int
    not_called: int  # stopped by `may_call` (budget or an earlier infrastructure error)
    candidates: list[Candidate] = field(default_factory=list)
    # (a, b) -> each attempt's note (no text), for every call made
    attempt_notes: dict[tuple[str, str], list[AttemptNote]] = field(default_factory=dict)


def judge_and_merge(
    client: ModelClient,
    items: Sequence[StatementItem],
    cands: Sequence[Candidate],
    model_id: str,
    prompt: Prompt,
    cap: int,
    may_call: Callable[[ModelRequest], bool] = lambda request: True,
    after_call: Callable[[CallRecord], None] = lambda record: None,
) -> PairwiseResult:
    """Q on every candidate pair without a veto, then the merge. `may_call` and `after_call`
    let a run enforce its budget and stop on infrastructure errors."""
    by_id = {it.item_id: it for it in items}
    judgments: dict[tuple[str, str], EquivalenceJudgment | None] = {}
    records: list[CallRecord] = []
    judged: list[Judged] = []
    notes: dict[tuple[str, str], list[AttemptNote]] = {}
    vetoed = failed = not_called = 0
    for c in cands:
        if c.vetoed_by:
            vetoed += 1
            continue
        request = request_for(model_id, prompt, by_id[c.a], by_id[c.b], cap)
        if not may_call(request):
            not_called += 1
            continue
        result = client.call(request, EquivalenceJudgment)
        records.append(result.record)
        notes[(c.a, c.b)] = list(result.attempt_notes)
        after_call(result.record)
        judgments[(c.a, c.b)] = result.output
        if result.output is None:
            failed += 1
            continue
        judged.append(Judged(a=c.a, b=c.b, cosine=c.cosine, equivalent=result.output.equivalent))
    merged = merge([it.item_id for it in items], judged, {i: it.scope for i, it in by_id.items()})
    return PairwiseResult(
        merged, judgments, records, vetoed, failed, not_called, list(cands), notes
    )
