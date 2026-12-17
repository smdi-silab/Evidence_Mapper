"""g0-unit tasks 5.2 and 5.3: `g0 validity` on the annotation fixture, with `models/fake.py`
in place of Bedrock. Manifests hold IDs, counts and cost only; outputs stay in data/work/."""

from __future__ import annotations

import json
import shutil

import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from test_g0_grid_cli import _make_set, _pilots_present
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation.g0 import cli as g0_cli
from evidence_mapper.evaluation.g0 import validity as v
from evidence_mapper.models.client import ModelRequest, Turn
from evidence_mapper.models.fake import FakeAdapter

runner = CliRunner()


def _answer(req: ModelRequest, turns: list[Turn]) -> str:
    """A valid answer for any G0 prompt: every unit `none`, no propositions, no occurrences."""
    if req.prompt_id == "e1@v1":
        return '{"occurrences": []}'
    ids = [
        ln[1 : ln.index("]")]
        for ln in req.data_blocks[0].text.splitlines()
        if "#" in ln.split("]")[0]
    ]
    if req.prompt_id == "g0-u2@v1":
        return '{"units": []}'
    return json.dumps({"labels": [{"unit_id": i, "label": "none"} for i in ids]})


@pytest.fixture
def env(ann_env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    _make_set(ann_env, "dev30", ann_env.main, ann_env.long)
    _make_set(ann_env, "task10", ann_env.rep)
    _pilots_present(ann_env)
    assert runner.invoke(app, ["g0", "grid", f"{ann_env.freeze_id}.dev30"]).exit_code == 0
    runs = ann_env.data_dir / "manifests" / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    for name in ("prices.v1.json", "output-limits.v1.json"):
        shutil.copy(REPO_ROOT / "data" / "manifests" / "runs" / name, runs / name)
    fake = FakeAdapter(_answer)
    monkeypatch.setattr(g0_cli, "_adapter", lambda settings: fake)
    ann_env.fake = fake  # type: ignore[attr-defined]
    return ann_env


def _g0(*args: str) -> tuple[int, str]:
    result = runner.invoke(app, ["g0", "validity", *args])
    assert ANN_SENTINEL not in result.output
    return result.exit_code, result.output


def _manifests(env: AnnEnv) -> list[dict]:
    runs = env.data_dir / "manifests" / "runs"
    return [json.loads(p.read_text()) for p in sorted(runs.glob("run-*.json"))]


def test_estimate_only_makes_no_call(env: AnnEnv) -> None:
    for unit in ("u1", "u2", "u3", "u4"):
        code, out = _g0(f"{env.freeze_id}.dev30", "--unit", unit, "--estimate-only")
        assert code == 0, out
        assert "estimate only: no call was made" in out and "3 runs:" in out
    code, out = _g0(f"{env.freeze_id}.pilot", "--unit", "u3", "--smoke", "--estimate-only")
    assert code == 0 and "smoke (not scored)" in out
    assert env.fake.call_count == 0 and _manifests(env) == []


def test_smoke_run_writes_a_manifest_without_text(env: AnnEnv) -> None:
    code, out = _g0(f"{env.freeze_id}.pilot", "--unit", "u3", "--smoke", "--budget-usd", "0.5")
    assert code == 0, out
    [m] = _manifests(env)
    assert m["phase"] == v.SMOKE_PHASE and m["stage"] == "g0-u3"
    calls = m["counts"]["calls_made"]
    assert calls == env.fake.call_count > 0
    assert m["counts"]["validity_numerator"] == m["counts"]["validity_denominator"] == calls
    assert m["counts"]["complete"] == 1 and m["prompts"][0]["id"] == "g0-u3@v1"
    body = json.dumps(m)
    assert ANN_SENTINEL not in body and "oxygen" not in body
    work = env.data_dir / "work" / "runs" / m["run_id"]
    assert (work / "g0-outputs.json").is_file() and (work / "calls.jsonl").is_file()


def test_refusals_make_no_call(env: AnnEnv) -> None:
    dev30, pilot = f"{env.freeze_id}.dev30", f"{env.freeze_id}.pilot"
    cases = [
        ([dev30, "--unit", "u3", "--run", "1", "--budget-usd", "1"], "no G0 freeze"),
        ([dev30, "--unit", "u3", "--smoke", "--budget-usd", "1"], "only smoke runs"),
        ([pilot, "--unit", "u3", "--budget-usd", "1"], "only smoke runs"),
        ([pilot, "--unit", "u1", "--smoke", "--budget-usd", "1"], "U1 has no smoke run"),
        ([pilot, "--unit", "u3", "--smoke"], "needs --budget-usd"),
        ([pilot, "--unit", "u3", "--smoke", "--budget-usd", "0.00001"], "exceeds --budget-usd"),
        ([f"{env.freeze_id}.holdout", "--unit", "u3", "--run", "1"], "holdout"),
    ]
    for args, msg in cases:
        code, out = _g0(*args)
        assert code == g0_cli.REFUSED and msg in out, (args, out)
    assert env.fake.call_count == 0 and _manifests(env) == []


def test_scored_runs_after_the_freeze_once_each_and_u1_through_e1(env: AnnEnv) -> None:
    dev30 = f"{env.freeze_id}.dev30"
    g0_cli.frozen_path(env.data_dir).write_text("{}")  # the freeze's own check is task 5.5
    code, out = _g0(dev30, "--unit", "u1", "--run", "1", "--budget-usd", "1")
    assert code == 0, out
    assert all(req.prompt_id == "e1@v1" for req, _ in env.fake.calls)
    code, out = _g0(dev30, "--unit", "u4", "--run", "1", "--budget-usd", "1")
    assert code == 0, out
    m1, m4 = sorted(_manifests(env), key=lambda m: m["stage"])
    assert (m1["stage"], m1["versions"]["g0_run"], m1["versions"]["chunker"]) == (
        "g0-u1",
        "1",
        "v1",
    )
    assert m4["versions"]["grids_sha256"] and m4["phase"] == v.PHASE
    again = _g0(dev30, "--unit", "u4", "--run", "1", "--budget-usd", "1")
    assert again[0] == g0_cli.REFUSED and "exists" in again[1]
    led = v.ledger(env.data_dir)
    assert led.attempts == env.fake.call_count and len(led.runs) == 2
