"""T23: `run canon-r6`, `run estimate w|q` and `run canon w|q` on the annotation fixture, with a
fake model and the hash embedder (FR-4, FR-9, FR-12, FR-13; plan R2, R6)."""

from __future__ import annotations

import json
import re
import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from annotate_flow import full_flow
from fake_annotation import ANN_SENTINEL, AnnEnv
from test_models_cost import LIMITS, PROMPT, write_files
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.models import prompts as prompts_mod
from evidence_mapper.models.client import ModelCallError, ModelRequest, Turn
from evidence_mapper.models.fake import FakeAdapter
from evidence_mapper.models.prices import runs_manifest_dir
from evidence_mapper.retrieval.embed import HashEmbedder
from evidence_mapper.runs import cli as runs_cli
from evidence_mapper.runs import design as design_mod
from evidence_mapper.runs import select as select_mod
from evidence_mapper.runs.design import DesignInfo
from evidence_mapper.runs.manifest import load_manifest, run_work_dir

runner = CliRunner()
GPT = "openai.gpt-oss-20b-1:0"
QWEN = "qwen.qwen3-32b-v1:0"
CANON_LIMITS = {
    **LIMITS,
    "stages": {
        **LIMITS["stages"],
        **{
            s: {
                "measured_output_tokens": measured,
                "measured_basis": "test",
                "smoke_input_chars": 1000,
                "max_input_chars": 1000,
                "smoke_run_ids": [],
                "caps": {GPT: cap, QWEN: cap},
            }
            for s, measured, cap in (("w", 718, 2048), ("q", 129, 1024))
        },
    },
}


def _answer(request: ModelRequest, turns: list[Turn]) -> str:
    """W: the first two items together, the rest alone. Q: always equivalent."""
    if request.prompt_id.startswith("w@"):
        ids = [b.block_id for b in request.data_blocks]
        return json.dumps({"groups": [ids[:2], *([i] for i in ids[2:])]})
    return json.dumps({"judgment": "equivalent"})


def _record(env: AnnEnv, rule: str, choice: str) -> None:
    select_mod.record(
        env.data_dir,
        select_mod.Decision(
            rule=rule,
            subject="test",
            options=[],
            incumbent=choice,
            choice=choice,
            outcome="not_data_driven",
            data_driven=False,
        ),
    )


@pytest.fixture
def canon_env(
    ann_env: AnnEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[AnnEnv, FakeAdapter]:
    full_flow(ann_env, tmp_path, sentinel=ANN_SENTINEL)
    runs = write_files(ann_env.data_dir)
    (runs / "output-limits.v1.json").write_text(json.dumps(CANON_LIMITS))
    issues = ann_env.data_dir / "manifests" / "issues"
    shutil.copy(REPO_ROOT / "data/manifests/issues/issues.v1.json", issues / "issues.v1.json")
    prompts = tmp_path / "prompts"
    for name in ("w", "q"):
        (prompts / name).mkdir(parents=True)
        (prompts / name / "v1.md").write_text(PROMPT)
    monkeypatch.setattr(prompts_mod, "PROMPTS_DIR", prompts)
    monkeypatch.setattr(
        design_mod,
        "check_design",
        lambda: DesignInfo(version="v1", commit="c" * 40, sha256="d" * 64),
    )
    monkeypatch.setattr(runs_cli, "check_design", design_mod.check_design)
    monkeypatch.setattr(runs_cli, "_embedder", lambda settings: HashEmbedder())
    adapter = FakeAdapter(_answer)
    monkeypatch.setattr(runs_cli, "_model_adapter", lambda settings: adapter)
    _record(ann_env, "R1", QWEN)
    return ann_env, adapter


def _ok(result: object) -> str:
    assert result.exit_code == 0, result.output  # type: ignore[attr-defined]
    out: str = result.output  # type: ignore[attr-defined]
    assert ANN_SENTINEL not in out
    for word in ("precision", "recall", "f1"):
        assert not re.search(rf"\b{word}\b", out)  # no scores on stdout (FR-12)
    return out


def _canon(env: AnnEnv, stage: str, *extra: str) -> object:
    return runner.invoke(app, ["run", "canon", stage, env.split_id, "--set", "t", *extra])


def _run_id(out: str) -> str:
    (rid,) = re.findall(r"cost=\$\S+ run=(\S+)", out)
    return rid


def _report(env: AnnEnv, run_id: str) -> dict:
    return json.loads((run_work_dir(env.data_dir, run_id) / "report.json").read_text())["scores"]


def test_t23_r6_run_then_select(canon_env: tuple[AnnEnv, FakeAdapter]) -> None:
    env, adapter = canon_env
    out = _ok(runner.invoke(app, ["run", "canon-r6", env.split_id, "--set", "t"]))
    (run_id,) = set(re.findall(r"run (\S+): report", out))
    m = load_manifest(env.data_dir, run_id)
    assert m.stage == "canon-r6" and m.variant == "C" and m.calls.calls == 0
    assert {"candidates_m5", "candidates_m10", "candidates_m20"} <= set(m.counts)
    assert m.versions["embed_text"].startswith("span text")
    assert [o["name"] for o in _report(env, run_id)["selection"]["R6"]] == ["5", "10", "20"]
    sel = runner.invoke(app, ["run", "select", "R6", "--run", run_id])
    assert sel.exit_code == 0, sel.output
    assert re.search(r"R6 C candidate pairs M: choice (5|10|20)", sel.output)
    assert adapter.call_count == 0


def test_t23_estimates_w_and_q_without_calls(canon_env: tuple[AnnEnv, FakeAdapter]) -> None:
    env, adapter = canon_env
    base = ["run", "estimate"]
    w = _ok(runner.invoke(app, [*base, "w", env.split_id, "--set", "t", "--model", QWEN]))
    assert "w_output_tokens" in w and "w@v1" in w
    # Q needs M: from R6's selection, or --m for a what-if.
    q_args = [*base, "q", env.split_id, "--set", "t", "--model", QWEN]
    refused = runner.invoke(app, q_args)
    assert refused.exit_code == 2 and "R6" in refused.output
    q = _ok(runner.invoke(app, [*q_args, "--m", "5"]))
    assert "M: 5" in q and "q_output_tokens" in q
    gate = runner.invoke(app, [*q_args, "--m", "5", "--phase", "phase5", "--budget-usd", "1"])
    assert "within budget" in _ok(gate)
    assert adapter.call_count == 0


def test_t23_w_run_records_r2_options(canon_env: tuple[AnnEnv, FakeAdapter]) -> None:
    env, adapter = canon_env
    out = _ok(_canon(env, "w", "--model", QWEN, "--budget-usd", "1"))
    run_id = _run_id(out)
    m = load_manifest(env.data_dir, run_id)
    assert (m.phase, m.stage, m.variant) == ("phase5", "w", "B")
    assert (
        m.calls.calls == adapter.call_count == m.counts["buckets"] - m.counts["singleton_buckets"]
    )
    assert adapter.call_count > 0
    assert {req.reasoning_effort for req, _ in adapter.calls} == {"low"}
    assert {req.max_output_tokens for req, _ in adapter.calls} == {2048}
    assert m.cost.budget_usd == Decimal("1") and m.cost.measured_usd
    committed = (runs_manifest_dir(env.data_dir) / f"{run_id}.json").read_text()
    assert ANN_SENTINEL not in committed
    scores = _report(env, run_id)
    assert scores["complete"] is True
    (r2,) = scores["selection"]["R2"]
    assert r2["name"] == "w@v1" and set(r2["guards"]) == {"pairwise_recall"}
    assert r2["deciding"]["unit_kind"] == "group"
    # R2 between two recorded runs, named by prompt.
    shutil.copy(prompts_mod.PROMPTS_DIR / "w" / "v1.md", prompts_mod.PROMPTS_DIR / "w" / "v2.md")
    run2 = _run_id(_ok(_canon(env, "w", "--model", QWEN, "--prompt", "w@v2", "--budget-usd", "1")))
    sel = runner.invoke(
        app, ["run", "select", "R2", "--subject", "w", "--run", run_id, "--run", run2]
    )
    assert sel.exit_code == 0, sel.output
    assert "choice w@v" in sel.output


def test_t23_q_runs_at_r6_m_and_skips_vetoed_pairs(canon_env: tuple[AnnEnv, FakeAdapter]) -> None:
    env, adapter = canon_env
    refused = _canon(env, "q", "--model", QWEN, "--budget-usd", "1")
    assert refused.exit_code == 2 and "R6" in refused.output  # type: ignore[attr-defined]
    assert adapter.call_count == 0
    _record(env, "R6", "10")
    run_id = _run_id(_ok(_canon(env, "q", "--model", QWEN, "--budget-usd", "1")))
    m = load_manifest(env.data_dir, run_id)
    assert (m.stage, m.variant, m.k) == ("q", "C", 10)
    assert m.calls.calls == adapter.call_count == m.counts["candidates"] - m.counts["vetoed"]
    assert m.counts["judged_equivalent"] == m.calls.calls
    assert {"merge", "pairwise", "embedder", "embed_text"} <= set(m.versions)
    assert _report(env, run_id)["selection"]["R2"][0]["name"] == "q@v1"


def test_t23_refusals_make_no_call(canon_env: tuple[AnnEnv, FakeAdapter]) -> None:
    env, adapter = canon_env
    assert _canon(env, "w", "--model", QWEN).exit_code == 2  # no budget
    not_chosen = _canon(env, "w", "--model", GPT, "--budget-usd", "1")
    assert not_chosen.exit_code == 2 and "R1 chose" in not_chosen.output  # type: ignore[attr-defined]
    assert _canon(env, "w", "--model", QWEN, "--prompt", "q@v1", "--budget-usd", "1").exit_code == 1
    tiny = _canon(env, "w", "--model", QWEN, "--budget-usd", "0.000001")
    assert tiny.exit_code == 2  # type: ignore[attr-defined]
    assert adapter.call_count == 0


def test_t23_infrastructure_error_voids_the_run(canon_env: tuple[AnnEnv, FakeAdapter]) -> None:
    env, adapter = canon_env
    adapter.responses = lambda request, turns: ModelCallError("transport", "NoCredentialsError")
    _record(env, "R6", "20")
    run_id = _run_id(_ok(_canon(env, "q", "--model", QWEN, "--budget-usd", "1")))
    m = load_manifest(env.data_dir, run_id)
    assert adapter.call_count == 1
    assert m.counts["infrastructure_errors"] == 1
    if m.counts["candidates"] - m.counts["vetoed"] > 1:
        assert m.counts["not_called"] > 0
    assert "INCOMPLETE" in (m.notes or "")
    assert "selection" not in _report(env, run_id)


def test_t23_attempt_notes_are_kept_without_text(canon_env: tuple[AnnEnv, FakeAdapter]) -> None:
    """Each call's attempt notes (problem paths, shape flags, no text) go to the work dir, so
    a revision can be written from the failures."""
    env, adapter = canon_env
    adapter.responses = lambda request, turns: json.dumps(
        {"judgment": "maybe", "note": ANN_SENTINEL}
    )
    _record(env, "R6", "10")
    run_id = _run_id(_ok(_canon(env, "q", "--model", QWEN, "--budget-usd", "1")))
    out = (run_work_dir(env.data_dir, run_id) / "canon-outputs.json").read_text()
    assert ANN_SENTINEL not in out
    attempts = json.loads(out)["attempts"]
    m = load_manifest(env.data_dir, run_id)
    assert len(attempts) == m.calls.calls == m.counts["failed_calls"]
    for notes in attempts.values():
        assert len(notes) == 3 and all(n["problem"] for n in notes)
    adapter.responses = _answer
    w_id = _run_id(_ok(_canon(env, "w", "--model", QWEN, "--budget-usd", "1")))
    w_out = json.loads((run_work_dir(env.data_dir, w_id) / "canon-outputs.json").read_text())
    assert len(w_out["attempts"]) == load_manifest(env.data_dir, w_id).calls.calls
