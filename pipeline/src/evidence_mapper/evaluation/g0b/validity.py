"""G0b validity runs: Qwen3 32B with prompt `g0-u2@v2` (memoryless U2) on dev30 (g0b design
Decision 5; gate.md V and stop criterion 1).

Everything about a call is G0's U2 (`evaluation/g0/validity.py`): call packing, the schema,
the validity check, settings and retry policy. Only the prompt, the run's naming and the
ceilings differ:

- **Run IDs** are `run-<ts>-g0b-qwen3-32b-u2m-run<n>` (smoke: `...-u2m-smoke`), phase `g0b`
  (smoke `g0b-smoke`), so G0b runs never count toward G0's ledger or repeat check.
- **One ceiling over every G0b run,** smoke runs included: $1 and 300 attempts, from the
  committed G0b run manifests.
- **A complete scored run is made once.**
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from evidence_mapper.evaluation.g0 import validity as v
from evidence_mapper.evaluation.g0.tasks import Unit
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.prices import PriceFile, runs_manifest_dir
from evidence_mapper.runs.manifest import RunManifest

UNIT = Unit.u2
PROMPT = "g0-u2@v2"
UNIT_TAG = "u2m"
PHASE = "g0b"
SMOKE_PHASE = "g0b-smoke"
BUDGET_USD = Decimal("1")  # gate.md stop criterion 1 and Budget
ATTEMPT_CEILING = 300
RUNS = v.RUNS  # 3 scored runs

NAMING = v.RunNaming(
    stage="g0b",
    unit_tag=UNIT_TAG,
    phase=PHASE,
    smoke_phase=SMOKE_PHASE,
    variant="g0b",
    gate="G0b",
    budget_usd=BUDGET_USD,
)


@dataclass(frozen=True)
class Ledger:
    """Measured spend and attempts of every committed G0b run so far."""

    spent_usd: Decimal
    attempts: int
    runs: list[RunManifest]


def ledger(data_dir: Path) -> Ledger:
    spent, attempts, runs = Decimal(0), 0, []
    for path in sorted(runs_manifest_dir(data_dir).glob("run-*.json")):
        m = RunManifest.model_validate_json(path.read_text(encoding="utf-8"))
        if m.phase not in (PHASE, SMOKE_PHASE):
            continue
        runs.append(m)
        spent += m.cost.measured_usd or Decimal(0)
        attempts += m.calls.attempts
    return Ledger(spent, attempts, runs)


def spend(data_dir: Path, budget_usd: Decimal, prices: PriceFile) -> v.G0Spend:
    """The invocation's budget: the lower of `--budget-usd` and what is left of G0b's $1, and
    what is left of its 300 attempts."""
    led = ledger(data_dir)
    return v.G0Spend(
        budget_usd=min(budget_usd, BUDGET_USD - led.spent_usd),
        prices=prices,
        attempts_left=ATTEMPT_CEILING - led.attempts,
    )


def check_ceilings(data_dir: Path, estimate_usd: Decimal, budget_usd: Decimal) -> None:
    """Before any call: the estimate fits `--budget-usd` and what is left of G0b's $1, and
    attempts are left. During the run, `spend` stops any call whose worst case (3 attempts)
    would pass the ceiling, and the run is recorded as incomplete (as G0)."""
    led = ledger(data_dir)
    if estimate_usd > budget_usd:
        raise v.ValidityRefusal(
            f"Estimate ${estimate_usd} exceeds --budget-usd ${budget_usd}; no call was made"
        )
    if led.spent_usd + estimate_usd > BUDGET_USD:
        raise v.ValidityRefusal(
            f"Estimate ${estimate_usd} plus ${cost_mod.usd(led.spent_usd)} spent in G0b exceeds "
            f"G0b's ${BUDGET_USD} (stop criterion 1); no call was made"
        )
    if led.attempts >= ATTEMPT_CEILING:
        raise v.ValidityRefusal(
            f"G0b has made {led.attempts} attempts, the ceiling is {ATTEMPT_CEILING} "
            "(stop criterion 1); no call was made"
        )


def check_not_run(data_dir: Path, set_id: str, run: int) -> None:
    """A scored run is made once. Only an incomplete earlier run may be made again; the
    lead decides when."""
    for m in ledger(data_dir).runs:
        same = (
            m.phase == PHASE
            and m.versions.get("g0_run") == str(run)
            and [s.id for s in m.inputs.sets] == [set_id]
        )
        if same and m.counts.get("complete", 0) == 1:
            raise v.ValidityRefusal(f"G0b run {run} on {set_id} exists: {m.run_id}")
