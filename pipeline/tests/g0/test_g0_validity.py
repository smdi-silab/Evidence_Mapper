"""g0-unit task 5.2: grid-aware calls, the validity checker and the ceilings, with
`models/fake.py`. No network."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from test_g0_grid import _sentence, _task

from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.evaluation.g0 import validity as v
from evidence_mapper.evaluation.g0.grid import CommentGrid, comment_grid
from evidence_mapper.evaluation.g0.tasks import Unit
from evidence_mapper.models.client import (
    ModelCallError,
    ModelClient,
    ModelRequest,
    RawResponse,
    Turn,
)
from evidence_mapper.models.fake import FakeAdapter, Responder, Scripted
from evidence_mapper.models.prices import ModelPrice, PriceFile
from evidence_mapper.models.prompts import load_prompt

CAP = 8000
PRICES = PriceFile(
    version="test",
    region="us-east-1",
    source_url="https://example.invalid",
    models=[
        ModelPrice(
            model_id=v.MODEL_ID,
            input_usd_per_million=Decimal("0.15"),
            output_usd_per_million=Decimal("0.60"),
            checked_on=date(2026, 12, 9),
        )
    ],
)


Grids = dict[str, CommentGrid]


def _setup(*pages: str) -> tuple[BuiltTask, Grids]:
    task = _task(*pages)
    return task, {task.record.comment_id: comment_grid(task)}


def _spend(budget: str = "5", attempts: int = v.ATTEMPT_CEILING) -> v.G0Spend:
    return v.G0Spend(budget_usd=Decimal(budget), prices=PRICES, attempts_left=attempts)


def _ids(req: ModelRequest) -> list[str]:
    """The unit IDs shown in a request's data block."""
    lines = req.data_blocks[0].text.splitlines()
    return [ln[1 : ln.index("]")] for ln in lines if "#" in ln.split("]")[0]]


def _labels(
    req: ModelRequest, label: str = "claim", drop: int = 0, extra: list[str] | None = None
) -> str:
    ids = _ids(req)[drop:] + (extra or [])
    return json.dumps({"labels": [{"unit_id": i, "label": label} for i in ids]})


def _run(
    unit: Unit,
    task: BuiltTask,
    grids: Grids,
    responder: Responder,
    spend: v.G0Spend | None = None,
) -> tuple[FakeAdapter, list[v.CallOutcome]]:
    adapter = FakeAdapter(responder)
    out = v.call_units(
        ModelClient(adapter),
        unit,
        [task],
        grids,
        load_prompt(v.PROMPTS[unit]),
        CAP,
        spend or _spend(),
    )
    return adapter, out


# --- packing ---


@pytest.mark.parametrize("unit", [Unit.u2, Unit.u3, Unit.u4])
def test_every_unit_in_exactly_one_call_within_one_segment(unit: Unit) -> None:
    page1 = " ".join(_sentence(300) for _ in range(40))  # 12,000+ characters: several calls
    page2 = " ".join(_sentence(90) for _ in range(5))
    task, grids = _setup(page1, page2)
    grid = grids[task.record.comment_id]
    calls = v.pack_calls(task, grid, unit)
    units = grid.sentences if unit != Unit.u4 else grid.passages
    flat = [u for c in calls for u in c.unit_ids]
    assert flat == [u.unit_id for u in units]
    assert len(calls) > 2
    for c in calls:
        assert len(c.text) <= v.CALL_MAX_CHARS
        assert c.text.splitlines()[0] == f"[Page {c.segment + 1}]"
        segs = {u.segment for u in units if u.unit_id in c.unit_ids}
        assert segs == {c.segment}
    assert len({c.call_id for c in calls}) == len(calls)


def test_an_over_long_unit_gets_a_call_to_itself() -> None:
    task, grids = _setup(_sentence(50) + " " + _sentence(7000) + " " + _sentence(50))
    calls = v.pack_calls(task, grids[task.record.comment_id], Unit.u3)
    assert [len(c.unit_ids) for c in calls] == [1, 1, 1]


# --- validity ---


def test_valid_calls_one_per_call() -> None:
    task, grids = _setup(" ".join(_sentence(200) for _ in range(50)))
    adapter, out = _run(Unit.u3, task, grids, lambda req, turns: _labels(req))
    assert adapter.call_count == len(out) > 1
    t = v.tally(out)
    assert (t.valid, t.denominator, t.invalid, t.complete) == (len(out), len(out), 0, True)


def test_u2_valid_with_some_sentences_left_out() -> None:
    task, grids = _setup("The river is warm. Please act now. Thanks.")

    def answer(req: ModelRequest, turns: list[Turn]) -> Scripted:
        first = _ids(req)[0]
        props = [{"kind": "claim", "statement": "The river is warm."}]
        return json.dumps({"units": [{"unit_id": first, "propositions": props}]})

    _, out = _run(Unit.u2, task, grids, answer)
    assert [o.valid for o in out] == [True]
    assert out[0].output["units"][0]["propositions"][0]["kind"] == "claim"


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (lambda req, turns: _labels(req, extra=["C-9#s0001"]), "schema_invalid"),  # unknown ID
        (lambda req, turns: _labels(req, drop=1), "schema_invalid"),  # a U3 label missing
        (lambda req, turns: _labels(req, extra=[_ids(req)[0]]), "schema_invalid"),  # repeated
        (lambda req, turns: "not json", "schema_invalid"),
        (
            lambda req, turns: RawResponse("{", 10, CAP, stop_reason="max_tokens"),
            "truncated",
        ),
        (lambda req, turns: ModelCallError("refused"), "refused"),
    ],
)
def test_invalid_after_the_retries(answer: Responder, reason: str) -> None:
    task, grids = _setup("The river is warm. Please act now.")
    adapter, out = _run(Unit.u3, task, grids, answer)
    assert len(out) == 1 and not out[0].valid
    t = v.tally(out)
    assert t.invalid_by == {reason: 1} and t.denominator == 1
    if reason != "refused":
        assert adapter.call_count == 1 + v.MAX_RETRIES  # the existing retry policy
        assert out[0].record.attempts == 3


def test_a_retry_that_fixes_the_answer_is_valid() -> None:
    task, grids = _setup("The river is warm. Please act now.")
    answers = iter(["oops", None])

    def answer(req: ModelRequest, turns: list[Turn]) -> Scripted:
        return next(answers) or _labels(req)

    _, out = _run(Unit.u3, task, grids, answer)
    assert out[0].valid and out[0].record.retries == 1


def test_grid_problems_on_a_parsed_answer() -> None:
    from evidence_mapper.evaluation.g0.schemas import G0LabelsOutput, G0U2Output

    ids = ("C-1#s0001", "C-1#s0002")
    lab = G0LabelsOutput.model_validate({"labels": [{"unit_id": "C-1#s0001", "label": "none"}]})
    assert v.grid_problems(lab, Unit.u3, ids) == ["missing label"]
    u2 = G0U2Output.model_validate({"units": [{"unit_id": "C-2#s0001", "propositions": []}]})
    assert v.grid_problems(u2, Unit.u2, ids) == ["unknown unit ID"]


def test_an_infrastructure_error_stops_the_run_and_leaves_the_denominator() -> None:
    task, grids = _setup(" ".join(_sentence(200) for _ in range(50)))
    seen: list[ModelRequest] = []

    def answer(req: ModelRequest, turns: list[Turn]) -> Scripted:
        seen.append(req)
        return ModelCallError("throttled") if len(seen) == 2 else _labels(req)

    adapter, out = _run(Unit.u3, task, grids, answer)
    t = v.tally(out)
    assert adapter.call_count == 2 and t.made == 2 and t.not_called == len(out) - 2
    assert (t.infrastructure_errors, t.valid, t.denominator, t.complete) == (1, 1, 1, False)


# --- ceilings ---


def test_budget_refusal_makes_no_call() -> None:
    task, grids = _setup("The river is warm. Please act now.")
    adapter, out = _run(Unit.u3, task, grids, lambda r, t: _labels(r), _spend("0.001"))
    assert adapter.call_count == 0 and out[0].record is None
    assert v.tally(out).not_called == 1 and not v.tally(out).complete


def test_attempt_ceiling_reserves_a_worst_case_call() -> None:
    task, grids = _setup(" ".join(_sentence(200) for _ in range(50)))
    assert len(v.pack_calls(task, grids[task.record.comment_id], Unit.u3)) == 2
    # 3 left: the first call's worst case (3 attempts) fits; after it used 1, 1 + 3 > 3.
    spend = _spend(attempts=3)
    adapter, out = _run(Unit.u3, task, grids, lambda r, t: _labels(r), spend)
    assert adapter.call_count == 1 and spend.attempts == 1
    assert v.tally(out).not_called == 1
    # 4 left: both calls fit (0 + 3 <= 4, then 1 + 3 <= 4).
    adapter, _ = _run(Unit.u3, task, grids, lambda r, t: _labels(r), _spend(attempts=4))
    assert adapter.call_count == 2


def test_check_ceilings(tmp_path: Path) -> None:
    v.check_ceilings(tmp_path, Decimal("1"), Decimal("2"))
    with pytest.raises(v.ValidityRefusal, match="--budget-usd"):
        v.check_ceilings(tmp_path, Decimal("3"), Decimal("2"))
    with pytest.raises(v.ValidityRefusal, match="stop criterion 1"):
        v.check_ceilings(tmp_path, Decimal("6"), Decimal("10"))


def test_estimate_plans_one_call_per_packed_call() -> None:
    task, grids = _setup(" ".join(_sentence(200) for _ in range(50)))
    for unit in (Unit.u2, Unit.u3, Unit.u4):
        planned = v.plan_calls(unit, [task], grids, load_prompt(v.PROMPTS[unit]), CAP)
        calls = v.pack_calls(task, grids[task.record.comment_id], unit)
        assert len(planned) == len(calls)
        assert all(0 < p.output_tokens <= CAP for p in planned)
