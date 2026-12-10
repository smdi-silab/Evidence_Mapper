"""Spec 007 R8a (plan amendment 4): max output tokens per stage and model."""

import json
from pathlib import Path

import pytest
from test_models_cost import LIMITS

from evidence_mapper.config import REPO_ROOT
from evidence_mapper.models.limits import LIMITS_FILE, LimitsError, load_limits, r8a_cap
from evidence_mapper.models.prices import runs_manifest_dir
from evidence_mapper.models.shortlist import SHORTLIST_FILE, load_shortlist
from evidence_mapper.runs.plan import E1_OUTPUT_TOKENS_PER_CHAR


def test_r8a_formula() -> None:
    # 2 x 3,597 x 6,000 / 1,364 = 31,645.6 -> 31,744 (next multiple of 1,024)
    assert r8a_cap(100_000, 3597, 1364, 6000) == 31_744
    assert r8a_cap(8000, 3597, 1364, 6000) == 8000
    assert r8a_cap(16000, 100, 1000, 1000) == 1024


def test_cap_that_breaks_r8a_is_refused(tmp_path: Path) -> None:
    bad = json.loads(json.dumps(LIMITS))
    bad["stages"]["e1"]["caps"]["qwen.qwen3-32b-v1:0"] = 4096
    path = tmp_path / LIMITS_FILE
    path.write_text(json.dumps(bad))
    with pytest.raises(LimitsError, match="isn't R8a's 8000"):
        load_limits(path)


def test_stage_without_cap_refuses(tmp_path: Path) -> None:
    path = tmp_path / LIMITS_FILE
    path.write_text(json.dumps(LIMITS))
    with pytest.raises(LimitsError, match="No max output tokens set for q"):
        load_limits(path).cap("q", "qwen.qwen3-32b-v1:0")


def test_committed_limits_match_shortlist_and_smoke() -> None:
    runs = runs_manifest_dir(REPO_ROOT / "data")
    limits = load_limits(runs / LIMITS_FILE)
    shortlist = load_shortlist(runs / SHORTLIST_FILE)
    assert limits.model_limits == {c.model_id: c.max_output_tokens for c in shortlist.candidates}
    assert limits.stages["e1"].caps == limits.model_limits  # each model's own limit
    for run_id in limits.stages["e1"].smoke_run_ids:
        assert (runs / f"{run_id}.json").is_file()
    # The estimate assumption is the smoke mean: 4 calls, retries included.
    outs = [
        json.loads((runs / f"{r}.json").read_text())["calls"]["output_tokens"]
        for r in limits.stages["e1"].smoke_run_ids
    ]
    assert round(sum(outs) / len(outs) / limits.stages["e1"].smoke_input_chars, 2) == (
        E1_OUTPUT_TOKENS_PER_CHAR
    )
