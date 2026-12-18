"""g0b-acceptability tasks 5.2 and 5.3: `run_validity`'s `expected_prompt`, and `g0b validity`
on the annotation fixture with `models/fake.py` in place of Bedrock."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import g0b_helper
import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from g0b_helper import g0b, setup

from evidence_mapper.evaluation.g0 import cli as g0_cli
from evidence_mapper.evaluation.g0 import validity as v
from evidence_mapper.evaluation.g0.tasks import Unit
from evidence_mapper.evaluation.g0b import validity as bv
from evidence_mapper.models.client import ModelRequest, Turn
from evidence_mapper.models.fake import FakeAdapter
from evidence_mapper.models.prompts import load_prompt


def _ids(req: ModelRequest) -> list[str]:
    lines = req.data_blocks[0].text.splitlines()
    return [ln[1 : ln.index("]")] for ln in lines if "#" in ln.split("]")[0]]


def _valid(req: ModelRequest, turns: list[Turn]) -> str:
    assert req.prompt_id == "g0-u2@v2"
    first = _ids(req)[0]
    return json.dumps(
        {"units": [{"unit_id": first, "propositions": [{"kind": "claim", "statement": "s"}]}]}
    )


def _unknown(req: ModelRequest, turns: list[Turn]) -> str:
    return json.dumps({"units": [{"unit_id": "X#s9999", "propositions": []}]})


@pytest.fixture
def env(ann_env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    setup(ann_env, monkeypatch, anchor=False)
    fake = FakeAdapter(_valid)
    monkeypatch.setattr(g0_cli, "_adapter", lambda settings: fake)
    ann_env.fake = fake  # type: ignore[attr-defined]
    g0b_helper.freeze(ann_env, monkeypatch)
    return ann_env


def _manifests(env: AnnEnv) -> list[dict[str, Any]]:
    runs = env.data_dir / "manifests" / "runs"
    return [json.loads(p.read_text()) for p in sorted(runs.glob("run-*.json"))]


def test_expected_prompt_refused_without_the_parameter() -> None:
    """Task 5.2: G0's check is unchanged when `expected_prompt` is None."""
    prompt = load_prompt("g0-u2@v2")
    with pytest.raises(v.ValidityRefusal, match="use g0-u2@v1, not g0-u2@v2"):
        v.run_validity(
            inputs=None,  # type: ignore[arg-type]  # refused before inputs are read
            unit=Unit.u2,
            run=1,
            adapter=None,  # type: ignore[arg-type]
            prompt=prompt,
            cap=1,
            prices=None,  # type: ignore[arg-type]
            spend=None,  # type: ignore[arg-type]
            estimated_usd=Decimal(0),
        )


def test_estimate_only_makes_no_call(env: AnnEnv) -> None:
    out = g0b(env, "validity", "--estimate-only")
    assert "estimate only: no call was made" in out and "3 runs:" in out
    out = g0b(env, "validity", "--smoke", "--estimate-only")
    assert "smoke (not scored)" in out and "g0-u2@v2" in out
    assert env.fake.call_count == 0 and _manifests(env) == []


def test_smoke_and_scored_runs_with_v2(env: AnnEnv) -> None:
    """A valid call (accepted with `expected_prompt`), g0b naming, and the repeat refusal."""
    out = g0b(env, "validity", "--smoke", "--budget-usd", "0.5")
    [m] = _manifests(env)
    assert m["phase"] == bv.SMOKE_PHASE and "-g0b-qwen3-32b-u2m-smoke" in m["run_id"]
    assert m["prompts"][0]["id"] == "g0-u2@v2"
    assert m["counts"]["validity_numerator"] == m["counts"]["validity_denominator"] > 0
    out = g0b(env, "validity", "--run", "1", "--budget-usd", "0.5")
    run1 = [x for x in _manifests(env) if x["phase"] == bv.PHASE]
    assert len(run1) == 1 and run1[0]["run_id"].endswith("-g0b-qwen3-32b-u2m-run1")
    assert run1[0]["versions"]["g0_run"] == "1" and run1[0]["versions"]["grids_sha256"]
    for text in (out, json.dumps(_manifests(env))):
        assert ANN_SENTINEL not in text
    out = g0b(env, "validity", "--run", "1", "--budget-usd", "0.5", code=g0_cli.REFUSED)
    assert "G0b run 1" in out and "exists" in out
    # G0's ledger doesn't see G0b's runs.
    assert v.ledger(env.data_dir).runs == []
    assert len(bv.ledger(env.data_dir).runs) == 2


def test_unknown_unit_id_is_invalid(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    env.fake.responses = _unknown  # type: ignore[attr-defined]
    g0b(env, "validity", "--run", "1", "--budget-usd", "0.5")
    [m] = _manifests(env)
    assert m["counts"]["validity_numerator"] == 0
    assert m["counts"]["validity_denominator"] > 0


def test_shared_ceiling_refusal(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every G0b run shares $1 and 300 attempts, from the committed G0b manifests."""
    g0b(env, "validity", "--smoke", "--budget-usd", "0.5")
    calls = env.fake.call_count
    led = bv.ledger(env.data_dir)
    assert len(led.runs) == 1 and led.attempts == calls and led.spent_usd > 0
    monkeypatch.setattr(
        bv, "ledger", lambda d: bv.Ledger(bv.BUDGET_USD - Decimal("0.0000001"), 0, led.runs)
    )
    out = g0b(env, "validity", "--run", "1", "--budget-usd", "0.5", code=g0_cli.REFUSED)
    assert "G0b's $1" in out and "stop criterion 1" in out
    monkeypatch.setattr(bv, "ledger", lambda d: bv.Ledger(Decimal(0), bv.ATTEMPT_CEILING, []))
    out = g0b(env, "validity", "--run", "1", "--budget-usd", "0.5", code=g0_cli.REFUSED)
    assert "attempts, the ceiling is 300" in out
    assert env.fake.call_count == calls


def test_refusals(env: AnnEnv) -> None:
    out = g0b(env, "validity", "--smoke", code=g0_cli.REFUSED)
    assert "needs --budget-usd" in out
    out = g0b(env, "validity", "--smoke", "--run", "1", "--budget-usd", "1", code=g0_cli.REFUSED)
    assert "smoke run takes no --run" in out
    out = g0b(env, "validity", "--smoke", "--budget-usd", "0.0000001", code=g0_cli.REFUSED)
    assert "exceeds --budget-usd" in out
    assert env.fake.call_count == 0
