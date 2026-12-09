"""The committed model shortlist and access-check record (spec 007 FR-6, MI-01).

- **Shortlist** (`data/manifests/runs/shortlist.<version>.json`): 2 or 3 open-weight
  candidates of different sizes, each with its Bedrock model ID, license, context length,
  whether the same weights are published for local use (D-01), and the sources checked. Prices
  live in the price file the shortlist names, and every candidate must be priced there. The
  lead approves the shortlist before any run (T13).
- **Access-check record** (`data/manifests/runs/access-check.<date>.json`): what the
  read-only availability calls reported for each model on a date. IDs and statuses only.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from evidence_mapper.models.prices import PriceError, PriceFile
from evidence_mapper.split.text import sha256_file

SHORTLIST_FILE = "shortlist.v1.json"


class ShortlistError(Exception):
    pass


class Candidate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: str
    name: str
    provider: str
    parameters: str  # e.g. "21B total, 3.6B active (mixture of experts)"
    license: str
    license_note: str | None = None
    context_tokens: int = Field(gt=0)  # as Bedrock serves it
    max_output_tokens: int = Field(gt=0)  # Bedrock's limit
    weights_published: bool
    weights_url: str | None = None
    sources: list[str]

    @model_validator(mode="after")
    def _weights(self) -> Self:
        if self.weights_published and not self.weights_url:
            raise ValueError(f"{self.model_id}: published weights need a weights_url")
        return self


class Shortlist(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    region: str
    checked_on: date
    price_file: str
    approved_by: str | None = None
    approved_on: date | None = None
    candidates: list[Candidate] = Field(min_length=2, max_length=3)
    notes: list[str] = []
    sha256: str = Field(default="", exclude=True)

    @model_validator(mode="after")
    def _unique(self) -> Self:
        ids = [c.model_id for c in self.candidates]
        if len(ids) != len(set(ids)):
            raise ValueError("a candidate is listed twice")
        return self

    @property
    def model_ids(self) -> list[str]:
        return [c.model_id for c in self.candidates]

    def check_priced(self, prices: PriceFile) -> None:
        """Every candidate must be priced in the named price file, for the same region."""
        if prices.region != self.region:
            raise ShortlistError(
                f"Shortlist region {self.region} differs from price file region {prices.region}"
            )
        for c in self.candidates:
            try:
                prices.price(c.model_id)
            except PriceError as err:
                raise ShortlistError(str(err)) from None


def load_shortlist(path: Path) -> Shortlist:
    if not path.is_file():
        raise ShortlistError(f"No shortlist at {path}")
    shortlist = Shortlist.model_validate_json(path.read_text(encoding="utf-8"))
    return shortlist.model_copy(update={"sha256": sha256_file(path)})


class AccessResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: str
    found: bool
    on_demand: bool
    fields: dict[str, str]
    invocable: bool
    blockers: list[str]


class AccessRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    checked_on: date
    region: str
    calls: list[str]
    not_checked: list[str]
    results: list[AccessResult]


def access_record_name(checked_on: date) -> str:
    return f"access-check.{checked_on.isoformat()}.json"
