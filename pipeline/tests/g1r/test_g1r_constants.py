"""g1r-qwen-review task 1.1: the constants equal gate.md's values, the page wording equals
G0b's, and the `g1r` group is registered."""

from __future__ import annotations

import re

from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation.g0b import constants as g0b_k
from evidence_mapper.evaluation.g1r import constants as k

GATE = REPO_ROOT / "openspec" / "changes" / "g1r-qwen-review" / "gate.md"


def _gate() -> str:
    if not GATE.is_file():  # archived: look it up under archive/
        found = sorted((REPO_ROOT / "openspec" / "changes" / "archive").glob("*-g1r-qwen-review"))
        assert found, "gate.md not found"
        return (found[-1] / "gate.md").read_text(encoding="utf-8")
    return GATE.read_text(encoding="utf-8")


def _short(sha: str) -> str:
    return f"{sha[:8]}…{sha[-4:]}"


def test_inputs_equal_gate() -> None:
    text = _gate()
    assert f"run `{k.RUN_ID}`" in text
    assert f"SHA-256 `{_short(k.MANIFEST_SHA256)}`" in text
    assert f"SHA-256 `{_short(k.OUTPUTS_SHA256)}`" in text
    assert f"SHA-256 `{_short(k.GRIDS_SHA256)}`" in text
    assert f"SHA-256 `{_short(k.G0B_FROZEN_SHA256)}`" in text
    for cid in k.EXCLUDED:
        assert f"-{cid.rsplit('-', 1)[1]}" in text
    assert f"the {k.N_COMMENTS} dev30 comments other than -0313 and -0338" in text
    assert k.SPLIT_ID in text


def test_threshold_minimums_and_seed_equal_gate() -> None:
    text = _gate()
    assert re.search(r"D ≤ 0\.10, with D's minimum counts met", text)
    assert k.D_MAX == 0.10
    assert f"≥ {k.D_MIN_PROPOSITIONS} propositions in D's denominator" in text
    assert f"all {k.D_MIN_COMMENTS_REVIEWED} comments reviewed" in text
    assert f"≥ {k.D_MIN_COMMENTS_WITH} comments with at least one proposition" in text
    assert f"B = 10,000, seed {k.BOOTSTRAP_SEED}" in text and k.BOOTSTRAP_B == 10_000
    assert f"complete by {k.TIMEBOX}" in text


def test_page_wording_equals_g0b() -> None:
    assert k.DEFINITIONS == g0b_k.DEFINITIONS
    assert tuple(r.value for r in g0b_k.Reason) == k.REASONS
    for word in ("opus", "sonnet", "claude", "qwen", "reader"):
        assert word not in (k.PAGE_TITLE + k.HELP).lower()


def test_group_registered() -> None:
    result = CliRunner().invoke(app, ["--help"])
    assert result.exit_code == 0 and "g1r" in result.output
    result = CliRunner().invoke(app, ["g1r", "--help"])
    assert result.exit_code == 0 and "G1r" in result.output
