"""P1 and P2: pair labels from a model (spec 007 FR-11; design §5.1, §5.2 item 1; ADR 0010).

P1 sees the two statements' quotes only; P2 sees the quotes and the scope fields
(`models.items` views `p1`, `p2`). The prompt's name sets the view, so a P2 prompt can't be
run with P1's view by mistake. The pair is shown as blocks "A" and "B" in the order given.

A label is a proposal, never a verified fact. C then applies `scope_check.check` to P2's
label; the raw label is kept next to the checked one.

**Reading fixed before any scored run (2026-12-09).** A failed call (schema-invalid after
retries, or an infrastructure error) gives no label. It is counted, and scoring counts it as
wrong for every gold label (never as `UNRELATED`).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from evidence_mapper.classification import scope_check
from evidence_mapper.classification.schemas import PairLabelOutput
from evidence_mapper.models.client import (
    AttemptNote,
    CallRecord,
    DataBlock,
    ModelClient,
    ModelRequest,
)
from evidence_mapper.models.items import StatementItem, View, render_item
from evidence_mapper.models.prompts import Prompt

REASONING_EFFORT = "low"
PAIR_VIEWS: tuple[View, ...] = ("p1", "p2")


def view_of(prompt: Prompt) -> View:
    if prompt.name not in PAIR_VIEWS:
        raise ValueError(f"{prompt.prompt_id} isn't a pair-label prompt (p1 or p2)")
    return prompt.name  # type: ignore[return-value]


def request_for(
    model_id: str, prompt: Prompt, a: StatementItem, b: StatementItem, cap: int
) -> ModelRequest:
    view = view_of(prompt)
    return ModelRequest(
        model_id=model_id,
        prompt_id=prompt.prompt_id,
        system_prompt=prompt.system,
        instructions=prompt.instructions,
        data_blocks=[
            DataBlock(block_id="A", text=render_item(a, view)),
            DataBlock(block_id="B", text=render_item(b, view)),
        ],
        max_output_tokens=cap,
        reasoning_effort=REASONING_EFFORT,
    )


@dataclass(frozen=True)
class PairInput:
    pair_id: str
    a: StatementItem
    b: StatementItem


@dataclass(frozen=True)
class PairResult:
    pair_id: str
    raw: PairLabelOutput | None  # None: the call failed or wasn't made
    checked: PairLabelOutput | None  # after C's scope check (same as raw when not applied)
    downgraded_by: tuple[str, ...] = ()
    called: bool = True
    attempt_notes: list[AttemptNote] = field(default_factory=list)  # no text


@dataclass
class ClassifyResult:
    results: list[PairResult]
    records: list[CallRecord]
    failed: int
    not_called: int
    downgraded: int


def classify(
    client: ModelClient,
    pairs: Sequence[PairInput],
    model_id: str,
    prompt: Prompt,
    cap: int,
    apply_scope_check: bool,
    may_call: Callable[[ModelRequest], bool] = lambda request: True,
    after_call: Callable[[CallRecord], None] = lambda record: None,
) -> ClassifyResult:
    view_of(prompt)
    out: list[PairResult] = []
    records: list[CallRecord] = []
    failed = not_called = downgraded = 0
    for p in pairs:
        request = request_for(model_id, prompt, p.a, p.b, cap)
        if not may_call(request):
            not_called += 1
            out.append(PairResult(p.pair_id, None, None, called=False))
            continue
        result = client.call(request, PairLabelOutput)
        records.append(result.record)
        after_call(result.record)
        raw = result.output
        notes = list(result.attempt_notes)
        if raw is None:
            failed += 1
            out.append(PairResult(p.pair_id, None, None, attempt_notes=notes))
            continue
        checked, fields = (
            scope_check.check(raw, p.a.scope, p.b.scope) if apply_scope_check else (raw, [])
        )
        downgraded += bool(fields)
        out.append(PairResult(p.pair_id, raw, checked, tuple(fields), attempt_notes=notes))
    return ClassifyResult(out, records, failed, not_called, downgraded)
