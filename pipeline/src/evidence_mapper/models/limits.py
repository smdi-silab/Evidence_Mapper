"""Max output tokens per stage and model (spec 007 R8, R8a; plan amendment 4, 2026-12-09).

`data/manifests/runs/output-limits.v1.json` (committed) holds each stage's cap per model,
with the measurements and formula that set it:

    cap(s, m) = min(L_m, roundup_1024(2 * B_s * X_s / x_s))

L_m: the model's Bedrock output limit (shortlist); B_s: the largest measured output in the
stage's smoke run (per attempt where recorded, else the call's total); x_s: the smoke input
size; X_s: the stage's largest input. Fixed once set (R8); the freeze hashes the file. A
stage without an entry has no cap yet, and its model runs refuse until it has one.
"""

from __future__ import annotations

import math
from datetime import date
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from evidence_mapper.split.text import sha256_file

LIMITS_FILE = "output-limits.v1.json"
HEADROOM = 2
ROUND_TO = 1024


class LimitsError(Exception):
    pass


def r8a_cap(model_limit: int, measured: int, smoke_input: int, max_input: int) -> int:
    scaled = HEADROOM * measured * max_input / smoke_input
    return min(model_limit, math.ceil(scaled / ROUND_TO) * ROUND_TO)


class StageLimits(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    measured_output_tokens: int = Field(gt=0, description="B_s")
    measured_basis: str
    smoke_input_chars: int = Field(gt=0, description="x_s")
    max_input_chars: int = Field(gt=0, description="X_s")
    smoke_run_ids: list[str]
    caps: dict[str, int]


class OutputLimits(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    rule: str
    approved_by: str
    approved_on: date
    model_limits: dict[str, int]
    stages: dict[str, StageLimits]
    sha256: str = Field(default="", exclude=True)

    def check(self) -> None:
        """Every cap must be what R8a gives from the recorded measurements."""
        for stage, s in self.stages.items():
            for model, cap in s.caps.items():
                if model not in self.model_limits:
                    raise LimitsError(f"{stage}: no output limit recorded for {model}")
                want = r8a_cap(
                    self.model_limits[model],
                    s.measured_output_tokens,
                    s.smoke_input_chars,
                    s.max_input_chars,
                )
                if cap != want:
                    raise LimitsError(f"{stage}/{model}: cap {cap} isn't R8a's {want}")

    def cap(self, stage: str, model_id: str) -> int:
        try:
            return self.stages[stage].caps[model_id]
        except KeyError:
            raise LimitsError(f"No max output tokens set for {stage} on {model_id} (R8a)") from None


def load_limits(path: Path) -> OutputLimits:
    if not path.is_file():
        raise LimitsError(f"No output limits file at {path}")
    limits = OutputLimits.model_validate_json(path.read_text(encoding="utf-8"))
    limits.check()
    return limits.model_copy(update={"sha256": sha256_file(path)})
