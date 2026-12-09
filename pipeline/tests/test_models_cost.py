"""Spec 007 T6: price and budget files, estimates, measured cost, the phase ledger and the
budget gate (FR-4, AC-4)."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from fake_annotation import AnnEnv
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models import prompts as prompts_mod
from evidence_mapper.models.client import CallRecord
from evidence_mapper.models.cost import BudgetRefusal, PlannedCall
from evidence_mapper.models.limits import LIMITS_FILE
from evidence_mapper.models.prices import (
    BUDGET_FILE,
    PRICE_FILE,
    BudgetFile,
    PriceError,
    load_budget,
    load_prices,
    runs_manifest_dir,
)
from evidence_mapper.models.prompts import PromptError, load_prompt

runner = CliRunner()

PRICES = {
    "version": "v1",
    "region": "us-east-1",
    "source_url": "https://aws.amazon.com/bedrock/pricing/",
    "models": [
        {
            "model_id": "openai.gpt-oss-20b-1:0",
            "input_usd_per_million": "0.07",
            "output_usd_per_million": "0.30",
            "checked_on": "2099-01-01",
        },
        {
            "model_id": "qwen.qwen3-32b-v1:0",
            "input_usd_per_million": "0.15",
            "output_usd_per_million": "0.60",
            "checked_on": "2099-01-01",
        },
    ],
}
BUDGET = {
    "version": "v1",
    "ceiling_usd": "30",
    "approved_by": "test",
    "approved_on": "2099-01-01",
    "phases": {"smoke": "1", "r1": "5", "phase5": "20", "reserve": "4"},
}
LIMITS = {
    "version": "v1",
    "rule": "R8a",
    "approved_by": "test",
    "approved_on": "2099-01-01",
    "model_limits": {"openai.gpt-oss-20b-1:0": 16000, "qwen.qwen3-32b-v1:0": 8000},
    "stages": {
        "e1": {
            "measured_output_tokens": 3597,
            "measured_basis": "test",
            "smoke_input_chars": 1364,
            "max_input_chars": 6000,
            "smoke_run_ids": [],
            "caps": {"openai.gpt-oss-20b-1:0": 16000, "qwen.qwen3-32b-v1:0": 8000},
        }
    },
}
PROMPT = "# System\nYou extract claims.\n# Instructions\nExtract every claim and recommendation.\n"


def write_files(data_dir: Path, budget: dict | None = None) -> Path:
    runs = runs_manifest_dir(data_dir)
    runs.mkdir(parents=True, exist_ok=True)
    (runs / PRICE_FILE).write_text(json.dumps(PRICES))
    (runs / BUDGET_FILE).write_text(json.dumps(budget or BUDGET))
    (runs / LIMITS_FILE).write_text(json.dumps(LIMITS))
    return runs


def calls(n: int, tin: int, tout: int, stage: str = "e1") -> list[PlannedCall]:
    return [PlannedCall(stage=stage, input_tokens=tin, output_tokens=tout)] * n


# Price and budget files


def test_price_lookup_accepts_cross_region_prefix(tmp_path: Path) -> None:
    prices = load_prices(write_files(tmp_path) / PRICE_FILE)
    assert prices.price("us.openai.gpt-oss-20b-1:0").input_usd_per_million == Decimal("0.07")
    assert len(prices.sha256) == 64
    with pytest.raises(PriceError):
        prices.price("meta.llama-x")


def test_budget_must_add_up_to_ceiling() -> None:
    with pytest.raises(ValueError):
        BudgetFile.model_validate({**BUDGET, "ceiling_usd": "31"})


def test_committed_budget_file_matches_the_plan() -> None:
    budget = load_budget(runs_manifest_dir(REPO_ROOT / "data") / BUDGET_FILE)
    assert budget.ceiling_usd == Decimal(30)
    assert budget.phases == {
        "smoke": Decimal(1),
        "r1": Decimal(5),
        "e1-revisions": Decimal(4),
        "phase5": Decimal(14),
        "pilot": Decimal(2),
        "reserve": Decimal(4),
    }


# Estimate and measured cost


def test_estimate_hand_worked(tmp_path: Path) -> None:
    prices = load_prices(write_files(tmp_path) / PRICE_FILE)
    est = cost_mod.estimate(
        {
            "openai.gpt-oss-20b-1:0": calls(10, 2000, 1000),
            "qwen.qwen3-32b-v1:0": calls(10, 2000, 1000),
        },
        prices,
    )
    # 20,000 in x $0.07/M + 10,000 out x $0.30/M = $0.0014 + $0.0030 = $0.0044
    # 20,000 in x $0.15/M + 10,000 out x $0.60/M = $0.0030 + $0.0060 = $0.0090
    assert [line.cost_usd for line in est.lines] == [Decimal("0.0044"), Decimal("0.0090")]
    assert est.total_usd == Decimal("0.0134")
    table = cost_mod.format_estimate(est)
    assert "0.0134" in table and "chars_per_token" in table


def test_measured_cost_counts_retried_tokens(tmp_path: Path) -> None:
    prices = load_prices(write_files(tmp_path) / PRICE_FILE)
    record = CallRecord(
        call_id="x",
        adapter="bedrock",
        model_id="qwen.qwen3-32b-v1:0",
        prompt_id="e1@v1",
        prompt_sha256="0",
        data_block_ids=[],
        data_sha256="0",
        parameters={},
        input_tokens=1_000_000,
        output_tokens=500_000,
        retries=1,
    )
    assert cost_mod.measured_cost([record], prices) == Decimal("0.4500")


# Ledger and gate


def test_ledger_sums_measured_cost_by_phase(tmp_path: Path) -> None:
    runs = write_files(tmp_path)
    for i, (phase, usd) in enumerate([("r1", "1.25"), ("r1", "2.00"), ("smoke", "0.10")]):
        (runs / f"run-{i}.json").write_text(
            json.dumps({"phase": phase, "cost": {"measured_usd": usd}})
        )
    (runs / "selections.json").write_text(
        json.dumps({"phase": "r1", "cost": {"measured_usd": "9"}})
    )
    assert cost_mod.spent_by_phase(runs) == {"r1": Decimal("3.25"), "smoke": Decimal("0.10")}


def _est(total: str) -> cost_mod.Estimate:
    return cost_mod.Estimate(
        lines=[], total_usd=Decimal(total), price_file_sha256="", assumptions={}
    )


def test_gate_passes_within_all_limits() -> None:
    budget = BudgetFile.model_validate(BUDGET)
    cost_mod.check_budget(_est("2.00"), Decimal("2.50"), "r1", budget, {"r1": Decimal("1")})


def test_ac4_estimate_over_budget_stops_before_call() -> None:
    budget = BudgetFile.model_validate(BUDGET)
    with pytest.raises(BudgetRefusal, match="exceeds --budget-usd"):
        cost_mod.check_budget(_est("2.51"), Decimal("2.50"), "r1", budget, {})


def test_gate_refuses_over_phase_allocation_and_ceiling() -> None:
    budget = BudgetFile.model_validate(BUDGET)
    with pytest.raises(BudgetRefusal, match="what is left of phase 'r1'"):
        cost_mod.check_budget(_est("2"), Decimal("10"), "r1", budget, {"r1": Decimal("3.5")})
    # phase5 overspent its allocation (measured above estimate), so the ceiling binds first
    spent = {"phase5": Decimal("22"), "r1": Decimal("5")}
    with pytest.raises(BudgetRefusal, match="ceiling"):
        cost_mod.check_budget(_est("3.5"), Decimal("10"), "reserve", budget, spent)
    with pytest.raises(BudgetRefusal, match="Unknown phase"):
        cost_mod.check_budget(_est("0.1"), Decimal("10"), "nope", budget, {})


# Prompt loader


def test_prompt_file_sections(tmp_path: Path) -> None:
    (tmp_path / "e1").mkdir()
    (tmp_path / "e1" / "v1.md").write_text(PROMPT)
    p = load_prompt("e1@v1", tmp_path)
    assert (p.system, p.instructions, p.version) == (
        "You extract claims.",
        "Extract every claim and recommendation.",
        1,
    )
    (tmp_path / "e1" / "v2.md").write_text("no sections")
    for bad in ("e1@v2", "e1@v3", "E1@v1", "e1"):
        with pytest.raises(PromptError):
            load_prompt(bad, tmp_path)


# CLI


@pytest.fixture
def estimate_env(ann_env: AnnEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    write_files(ann_env.data_dir)
    prompts = tmp_path / "prompts"
    (prompts / "e1").mkdir(parents=True)
    (prompts / "e1" / "v1.md").write_text(PROMPT)
    monkeypatch.setattr(prompts_mod, "PROMPTS_DIR", prompts)
    return ann_env


def _estimate(env: AnnEnv, *extra: str) -> object:
    args = ["run", "estimate", "e1", env.split_id, env.main, env.rep]
    args += ["--model", "openai.gpt-oss-20b-1:0", "--model", "qwen.qwen3-32b-v1:0"]
    return runner.invoke(app, [*args, "--prompt", "e1@v1", *extra])


def test_cli_estimate_prints_table(estimate_env: AnnEnv) -> None:
    result = _estimate(estimate_env)
    assert result.exit_code == 0, result.output
    assert "openai.gpt-oss-20b-1:0" in result.output and "total" in result.output
    assert "comments: 2" in result.output


def test_ac4_cli_prints_estimate_then_refuses_over_budget(estimate_env: AnnEnv) -> None:
    result = _estimate(estimate_env, "--phase", "r1", "--budget-usd", "0.000001")
    assert result.exit_code == 2
    assert "total" in result.output  # the estimate was printed first
    assert "exceeds --budget-usd" in result.output


def test_cli_estimate_within_budget(estimate_env: AnnEnv) -> None:
    result = _estimate(estimate_env, "--phase", "r1", "--budget-usd", "1")
    assert result.exit_code == 0, result.output
    assert "within budget" in result.output


def test_cli_estimate_refuses_holdout_before_reading(estimate_env: AnnEnv) -> None:
    args = ["run", "estimate", "e1", estimate_env.split_id, estimate_env.holdout]
    result = runner.invoke(app, [*args, "--model", "m", "--prompt", "e1@v1"])
    assert result.exit_code == 2
    assert estimate_env.holdout in result.output
