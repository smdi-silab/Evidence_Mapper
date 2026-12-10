"""Cost estimate before a run, measured cost after it, and the budget gate (spec 007 FR-4, AC-4).

Before any Bedrock call, a run prints, per model and stage: the calls, the estimated input
and output tokens, the price per million tokens and the estimated cost. It stops before any
call when:

1. the estimate exceeds `--budget-usd` (no default; the lead approves it in the session);
2. the estimate exceeds what is left of the run's phase allocation (the run is not made;
   plan "When money runs out"); or
3. the estimate would take measured step 5 spending past the ceiling.

Spending so far is the sum of `cost.measured_usd` over committed run manifests
(`data/manifests/runs/run-*.json`), by phase.

Estimates are assumptions, not measurements: tokens are characters ÷ `CHARS_PER_TOKEN`, and
output per call comes from the stage planner. Retries aren't in the estimate (the reserve
covers them). Measured tokens replace estimates in the run manifest.
"""

from __future__ import annotations

import json
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from evidence_mapper.models.client import CallRecord
from evidence_mapper.models.prices import BudgetFile, PriceFile

CHARS_PER_TOKEN = 4  # assumption: rough English average; replaced by measured counts after a run
MILLION = Decimal(1_000_000)
CENT = Decimal("0.0001")


def tokens_for(chars: int) -> int:
    return max(1, -(-chars // CHARS_PER_TOKEN))


def usd(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


class PlannedCall(BaseModel):
    model_config = ConfigDict(frozen=True)

    stage: str
    input_tokens: int
    output_tokens: int


class EstimateLine(BaseModel):
    model_id: str
    stage: str
    calls: int
    input_tokens: int
    output_tokens: int
    input_usd_per_million: Decimal
    output_usd_per_million: Decimal
    cost_usd: Decimal


class Estimate(BaseModel):
    lines: list[EstimateLine]
    total_usd: Decimal
    price_file_sha256: str
    assumptions: dict[str, str]


def cost_of(
    input_tokens: int, output_tokens: int, in_price: Decimal, out_price: Decimal
) -> Decimal:
    return (Decimal(input_tokens) * in_price + Decimal(output_tokens) * out_price) / MILLION


def estimate(
    planned: dict[str, list[PlannedCall]],
    prices: PriceFile,
    assumptions: dict[str, str] | None = None,
) -> Estimate:
    """`planned` maps a model ID to its planned calls."""
    lines = []
    for model_id, calls in planned.items():
        price = prices.price(model_id)
        by_stage: dict[str, list[PlannedCall]] = defaultdict(list)
        for call in calls:
            by_stage[call.stage].append(call)
        for stage, group in by_stage.items():
            tin = sum(c.input_tokens for c in group)
            tout = sum(c.output_tokens for c in group)
            lines.append(
                EstimateLine(
                    model_id=model_id,
                    stage=stage,
                    calls=len(group),
                    input_tokens=tin,
                    output_tokens=tout,
                    input_usd_per_million=price.input_usd_per_million,
                    output_usd_per_million=price.output_usd_per_million,
                    cost_usd=usd(
                        cost_of(
                            tin, tout, price.input_usd_per_million, price.output_usd_per_million
                        )
                    ),
                )
            )
    return Estimate(
        lines=lines,
        total_usd=usd(sum((line.cost_usd for line in lines), Decimal(0))),
        price_file_sha256=prices.sha256,
        assumptions={"chars_per_token": str(CHARS_PER_TOKEN), **(assumptions or {})},
    )


def format_estimate(est: Estimate) -> str:
    header = f"{'model':<34} {'stage':<12} {'calls':>6} {'in tok':>10} {'out tok':>10} "
    header += f"{'$/M in':>8} {'$/M out':>8} {'est $':>9}"
    rows = [header, "-" * len(header)]
    for line in est.lines:
        rows.append(
            f"{line.model_id:<34} {line.stage:<12} {line.calls:>6} {line.input_tokens:>10,} "
            f"{line.output_tokens:>10,} {line.input_usd_per_million:>8} "
            f"{line.output_usd_per_million:>8} {line.cost_usd:>9}"
        )
    rows.append(
        f"{'total':<34} {'':<12} {'':>6} {'':>10} {'':>10} {'':>8} {'':>8} {est.total_usd:>9}"
    )
    rows += [f"assumption: {k} = {v}" for k, v in est.assumptions.items()]
    return "\n".join(rows)


def measured_cost(records: list[CallRecord], prices: PriceFile) -> Decimal:
    """Measured cost of a run from its call records (tokens Bedrock reported, retries included)."""
    total = Decimal(0)
    for r in records:
        p = prices.price(r.model_id)
        total += cost_of(
            r.input_tokens, r.output_tokens, p.input_usd_per_million, p.output_usd_per_million
        )
    return usd(total)


# Ledger and budget gate


def spent_by_phase(runs_dir: Path) -> dict[str, Decimal]:
    """Measured cost so far, by phase, from committed run manifests."""
    spent: dict[str, Decimal] = defaultdict(Decimal)
    for path in sorted(runs_dir.glob("run-*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        measured = (data.get("cost") or {}).get("measured_usd")
        if measured is not None:
            spent[str(data.get("phase") or "unknown")] += Decimal(str(measured))
    return dict(spent)


class BudgetRefusal(Exception):
    """The run would exceed a limit. Nothing was called."""


def check_budget(
    est: Estimate,
    budget_usd: Decimal,
    phase: str,
    budget: BudgetFile,
    spent: dict[str, Decimal],
) -> None:
    """Raise `BudgetRefusal` naming the limit, before any call (AC-4)."""
    if phase not in budget.phases:
        raise BudgetRefusal(f"Unknown phase {phase!r}; phases: {', '.join(budget.phases)}")
    if est.total_usd > budget_usd:
        raise BudgetRefusal(
            f"Estimate ${est.total_usd} exceeds --budget-usd ${budget_usd}; no call was made"
        )
    left = budget.phases[phase] - spent.get(phase, Decimal(0))
    if est.total_usd > left:
        raise BudgetRefusal(
            f"Estimate ${est.total_usd} exceeds what is left of phase {phase!r} "
            f"(${usd(left)} of ${budget.phases[phase]}); the run is not made"
        )
    total_spent = sum(spent.values(), Decimal(0))
    if total_spent + est.total_usd > budget.ceiling_usd:
        raise BudgetRefusal(
            f"Estimate ${est.total_usd} plus ${usd(total_spent)} spent exceeds the step 5 "
            f"ceiling ${budget.ceiling_usd}; no call was made"
        )
