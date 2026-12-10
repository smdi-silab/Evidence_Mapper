"""T20, T21: `run e1` on the annotation fixture with a fake adapter (FR-8, FR-12, FR-13, AC-9).
No AWS call."""

import json
import re
import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from annotate_flow import full_flow
from fake_annotation import ANN_SENTINEL, AnnEnv
from test_models_cost import PROMPT, write_files
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.models import prompts as prompts_mod
from evidence_mapper.models.client import ModelRequest, RawResponse, Turn
from evidence_mapper.models.cost import spent_by_phase
from evidence_mapper.models.fake import FakeAdapter
from evidence_mapper.models.prices import runs_manifest_dir
from evidence_mapper.runs import cli as runs_cli
from evidence_mapper.runs import design as design_mod
from evidence_mapper.runs.design import DesignInfo
from evidence_mapper.runs.manifest import load_manifest, run_work_dir

runner = CliRunner()
GPT = "openai.gpt-oss-20b-1:0"
QWEN = "qwen.qwen3-32b-v1:0"


def _answer(request: ModelRequest, turns: list[Turn]) -> RawResponse:
    """Quote the chunk's first sentence as a claim; QWEN also invents one quote."""
    text = request.data_blocks[0].text
    first = text.split(". ")[0][:200].rsplit(" ", 1)[0]
    occ = {
        "quote": first,
        "kind": "claim",
        "normalized_statement": "statement",
        "issue_primary": "UNMAPPED",
        "evidence_status": "NO_EVIDENCE_IDENTIFIED",
    }
    occs = [occ]
    if request.model_id == QWEN:
        occs.append({**occ, "quote": "words that are nowhere in the comment at all"})
    return RawResponse(json.dumps({"occurrences": occs}), 1000, 50)


@pytest.fixture
def e1_env(
    ann_env: AnnEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[AnnEnv, FakeAdapter]:
    full_flow(ann_env, tmp_path, sentinel=ANN_SENTINEL)
    write_files(ann_env.data_dir)
    issues = ann_env.data_dir / "manifests" / "issues"
    shutil.copy(REPO_ROOT / "data/manifests/issues/issues.v1.json", issues / "issues.v1.json")
    prompts = tmp_path / "prompts"
    (prompts / "e1").mkdir(parents=True)
    (prompts / "e1" / "v1.md").write_text(PROMPT)
    monkeypatch.setattr(prompts_mod, "PROMPTS_DIR", prompts)
    monkeypatch.setattr(
        design_mod,
        "check_design",
        lambda: DesignInfo(version="v1", commit="c" * 40, sha256="d" * 64),
    )
    monkeypatch.setattr(runs_cli, "check_design", design_mod.check_design)
    adapter = FakeAdapter(_answer)
    monkeypatch.setattr(runs_cli, "_model_adapter", lambda settings: adapter)
    return ann_env, adapter


def _e1(env: AnnEnv, *extra: str) -> object:
    return runner.invoke(
        app, ["run", "e1", env.split_id, "--set", "t", "--model", GPT, "--model", QWEN, *extra]
    )


def _run_ids(output: str) -> list[str]:
    return re.findall(r"cost=\$\S+ run=(\S+)", output)


def test_t20_runs_every_chunk_per_model_and_records_r1_options(
    e1_env: tuple[AnnEnv, FakeAdapter],
) -> None:
    env, adapter = e1_env
    result = _e1(env, "--phase", "r1", "--budget-usd", "1")
    assert result.exit_code == 0, result.output  # type: ignore[attr-defined]
    out: str = result.output  # type: ignore[attr-defined]
    assert ANN_SENTINEL not in out
    for word in ("recall", "precision", "exact_spans", "schema_validity"):
        assert word not in out  # no scores on stdout (FR-12)
    runs = _run_ids(out)
    assert len(runs) == 2
    assert {req.reasoning_effort for req, _ in adapter.calls} == {"low"}
    by_model = {load_manifest(env.data_dir, r).model.model_id: r for r in runs}
    for model_id, run_id in by_model.items():
        m = load_manifest(env.data_dir, run_id)
        assert m.phase == "r1" and m.stage == "e1" and m.variant == "BC"
        assert m.calls.calls == m.counts["chunks"] > 0
        assert m.counts["chunks_not_called"] == 0
        assert m.cost.measured_usd and m.cost.budget_usd == Decimal("1")
        assert {"chunker", "span_verifier", "normalization"} <= set(m.versions)
        committed = (runs_manifest_dir(env.data_dir) / f"{run_id}.json").read_text()
        assert ANN_SENTINEL not in committed
        report = json.loads((run_work_dir(env.data_dir, run_id) / "report.json").read_text())
        scores = report["scores"]
        assert scores["complete"] is True
        (r1,) = scores["selection"]["R1"]
        (r2,) = scores["selection"]["R2"]
        assert r1["name"] == model_id
        assert set(r1["floors"]) == {"schema_validity", "exact_spans"}
        assert set(r2["guards"]) == {"extraction_precision", "kind_accuracy"}
        if model_id == QWEN:
            # The invented quote is rejected and counts against exact spans.
            assert m.counts["spans_rejected"] == m.counts["chunks"]
            assert r1["floors"]["exact_spans"][0] < 0.95
    # One git reading per invocation: a model's manifest doesn't see another's as dirt.
    assert len({load_manifest(env.data_dir, r).code.model_dump_json() for r in runs}) == 1
    assert spent_by_phase(runs_manifest_dir(env.data_dir))["r1"] > 0
    sel = runner.invoke(app, ["run", "select", "R1", *[x for r in runs for x in ("--run", r)]])
    assert sel.exit_code == 0, sel.output
    # QWEN fails the exact-span floor, so GPT is the only eligible model.
    assert f"choice {GPT}" in sel.output


def test_t20_refuses_without_budget_and_makes_no_call(e1_env: tuple[AnnEnv, FakeAdapter]) -> None:
    env, adapter = e1_env
    result = _e1(env, "--phase", "r1")
    assert result.exit_code == 2  # type: ignore[attr-defined]
    assert adapter.call_count == 0


def test_t20_spend_stops_before_a_call_that_could_pass_the_budget(tmp_path: Path) -> None:
    from evidence_mapper.models.client import CallRecord
    from evidence_mapper.models.prices import PRICE_FILE, load_prices
    from evidence_mapper.runs.e1 import Spend

    prices = load_prices(write_files(tmp_path) / PRICE_FILE)
    spend = Spend(budget_usd=Decimal("0.005"), prices=prices)
    assert spend.may_call(GPT, 1000, 16000)  # 0.00007 + 0.0048 <= 0.005
    spend.add(
        CallRecord(
            call_id="x", adapter="fake", model_id=GPT, prompt_id="e1@v1", prompt_sha256="s",
            data_block_ids=[], data_sha256="d", parameters={}, input_tokens=1000,
            output_tokens=1000,
        )
    )  # fmt: skip
    assert not spend.may_call(GPT, 1000, 16000)


def test_t20_budget_stop_marks_the_run_incomplete(e1_env: tuple[AnnEnv, FakeAdapter]) -> None:
    from evidence_mapper.models.prices import PRICE_FILE, load_prices
    from evidence_mapper.models.prompts import load_prompt
    from evidence_mapper.runs.e1 import Spend, run_model

    env, adapter = e1_env
    prices = load_prices(runs_manifest_dir(env.data_dir) / PRICE_FILE)
    context = runs_cli._baseline_context(env.data_dir, env.split_id, "t")
    result = run_model(
        ctx=context,
        adapter=adapter,
        model_id=GPT,
        cap=16000,
        prompt=load_prompt("e1@v1"),
        prices=prices,
        spend=Spend(budget_usd=Decimal("0.001"), prices=prices),
        phase="r1",
        estimated_usd=Decimal("0.001"),
    )
    assert adapter.call_count == 0 and result.not_called > 0
    m = load_manifest(env.data_dir, result.run_id)
    assert "INCOMPLETE" in (m.notes or "")
    report = json.loads((run_work_dir(env.data_dir, result.run_id) / "report.json").read_text())
    assert "selection" not in report["scores"]


def test_t20_refuses_holdout(e1_env: tuple[AnnEnv, FakeAdapter]) -> None:
    env, adapter = e1_env
    result = runner.invoke(
        app,
        ["run", "e1", env.split_id, "--set", "holdout", "--model", GPT, "--budget-usd", "1"],
    )
    assert result.exit_code == 2
    assert adapter.call_count == 0


def test_t20_infrastructure_error_voids_the_run(e1_env: tuple[AnnEnv, FakeAdapter]) -> None:
    """A transport error (e.g. no credentials) stops the model's calls and gives no options."""
    from evidence_mapper.models.client import ModelCallError

    env, adapter = e1_env
    adapter.responses = lambda request, turns: ModelCallError("transport", "NoCredentialsError")
    result = runner.invoke(
        app,
        [
            "run", "e1", env.split_id, "--set", "t", "--model", GPT,
            "--phase", "r1", "--budget-usd", "1",
        ],
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    assert adapter.call_count == 1  # aborted after the first infrastructure error
    (run_id,) = _run_ids(result.output)
    m = load_manifest(env.data_dir, run_id)
    assert m.counts["infrastructure_errors"] == 1 and m.counts["chunks_not_called"] > 0
    assert "INCOMPLETE" in (m.notes or "")
    report = json.loads((run_work_dir(env.data_dir, run_id) / "report.json").read_text())
    assert "selection" not in report["scores"]


def test_t21_r2_options_are_named_by_prompt(
    e1_env: tuple[AnnEnv, FakeAdapter], tmp_path: Path
) -> None:
    env, _ = e1_env
    shutil.copy(prompts_mod.PROMPTS_DIR / "e1" / "v1.md", prompts_mod.PROMPTS_DIR / "e1" / "v2.md")
    runs = []
    for prompt, phase in (("e1@v1", "r1"), ("e1@v2", "r1")):
        result = runner.invoke(
            app,
            [
                "run", "e1", env.split_id, "--set", "t", "--model", GPT, "--prompt", prompt,
                "--phase", phase, "--budget-usd", "1",
            ],
        )  # fmt: skip
        assert result.exit_code == 0, result.output
        runs += _run_ids(result.output)
    sel = runner.invoke(
        app, ["run", "select", "R2", "--subject", "e1", "--run", runs[0], "--run", runs[1]]
    )
    assert sel.exit_code == 0, sel.output
    assert "choice e1@v" in sel.output


def test_ac9_two_runs_byte_identical(e1_env: tuple[AnnEnv, FakeAdapter]) -> None:
    """AC-9 (TX-06): the same inputs through E1 twice with a fake client give byte-identical
    occurrence IDs and outputs."""
    from evidence_mapper.models.client import ModelClient
    from evidence_mapper.models.prices import PRICE_FILE, load_prices
    from evidence_mapper.runs import e1

    env, adapter = e1_env
    run = runs_cli.prepare_dev_run(env.data_dir, env.split_id, ["t"], None)
    prompt = prompts_mod.load_prompt("e1@v1")
    prices = load_prices(runs_manifest_dir(env.data_dir) / PRICE_FILE)

    def once() -> tuple[str, str]:
        spend = e1.Spend(budget_usd=Decimal("10"), prices=prices)
        results = e1.call_chunks(
            ModelClient(adapter), run.tasks, QWEN, prompt, 1024, ["UNMAPPED"], spend
        )
        located = e1.locate_outputs(run.tasks, results)
        outputs = [r.output.model_dump(mode="json") if r.output else None for r in results]
        preds = [p.model_dump(mode="json") for p in located.predictions]
        return json.dumps(outputs, sort_keys=True), json.dumps(preds, sort_keys=True)

    first, second = once(), once()
    assert first == second
    ids = [p["occurrence_id"] for p in json.loads(first[1])]
    assert ids and all(i.startswith("occ_") for i in ids)
