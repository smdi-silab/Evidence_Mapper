"""The committed price file and the step 5 budget file (spec 007 FR-4; plan "Infrastructure").

- **Price file** (`data/manifests/runs/prices.<version>.json`): each model's on-demand price
  per million input and output tokens, and the date each was checked against AWS's Bedrock
  pricing page. T12 writes the real file; a price change is a new commit.
- **Budget file** (`data/manifests/runs/budget.<version>.json`): the lead's step 5 ceiling and
  its allocation by phase. Moving money between phases is a process change the lead approves;
  committing a new budget file records it.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from evidence_mapper.models.bedrock import base_model_id
from evidence_mapper.split.text import sha256_file

PRICE_FILE = "prices.v1.json"
BUDGET_FILE = "budget.v1.json"


class PriceError(Exception):
    pass


def runs_manifest_dir(data_dir: Path) -> Path:
    """Committed: price file, budget file, shortlist, run manifests, selections, freezes."""
    return data_dir / "manifests" / "runs"


class ModelPrice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: str
    input_usd_per_million: Decimal = Field(ge=0)
    output_usd_per_million: Decimal = Field(ge=0)
    checked_on: date


class PriceFile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    region: str
    source_url: str
    models: list[ModelPrice]
    notes: str | None = None
    sha256: str = Field(default="", exclude=True)

    @model_validator(mode="after")
    def _unique(self) -> Self:
        ids = [m.model_id for m in self.models]
        if len(ids) != len(set(ids)):
            raise ValueError("a model is priced twice")
        return self

    def price(self, model_id: str) -> ModelPrice:
        """The price for a model ID, or for its base ID without a cross-region prefix."""
        by_id = {m.model_id: m for m in self.models}
        found = by_id.get(model_id) or by_id.get(base_model_id(model_id))
        if found is None:
            raise PriceError(f"No price for {model_id} in the price file {self.version}")
        return found


def load_prices(path: Path) -> PriceFile:
    if not path.is_file():
        raise PriceError(f"No price file at {path}")
    prices = PriceFile.model_validate_json(path.read_text(encoding="utf-8"))
    return prices.model_copy(update={"sha256": sha256_file(path)})


class BudgetFile(BaseModel):
    """The step 5 ceiling and its phase allocation (the lead, 2026-12-08)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    ceiling_usd: Decimal = Field(gt=0)
    approved_by: str
    approved_on: date
    phases: dict[str, Decimal]
    sha256: str = Field(default="", exclude=True)

    @model_validator(mode="after")
    def _sums_to_ceiling(self) -> Self:
        if sum(self.phases.values(), Decimal(0)) != self.ceiling_usd:
            raise ValueError("the phase allocations must add up to the ceiling")
        if any(v < 0 for v in self.phases.values()):
            raise ValueError("a phase allocation is negative")
        return self


def load_budget(path: Path) -> BudgetFile:
    if not path.is_file():
        raise PriceError(f"No budget file at {path}")
    budget = BudgetFile.model_validate_json(path.read_text(encoding="utf-8"))
    return budget.model_copy(update={"sha256": sha256_file(path)})
