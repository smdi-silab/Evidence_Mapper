"""Spec 007 T15: `models smoke` against a fake adapter (FR-1, FR-4, FR-6). No AWS call."""

import json
import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from test_models_cost import PROMPT, write_files
from test_models_shortlist import shortlist
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.models import cli as models_cli
from evidence_mapper.models import prompts as prompts_mod
from evidence_mapper.models.client import RawResponse
from evidence_mapper.models.cost import spent_by_phase
from evidence_mapper.models.fake import FakeAdapter
from evidence_mapper.models.prices import runs_manifest_dir
from evidence_mapper.models.shortlist import SHORTLIST_FILE
from evidence_mapper.runs import design as design_mod
from evidence_mapper.runs.design import DesignInfo, DesignRefusal
from evidence_mapper.runs.manifest import load_manifest, run_work_dir

runner = CliRunner()
GPT = "openai.gpt-oss-20b-1:0"
QWEN = "qwen.qwen3-32b-v1:0"
OUTPUT = json.dumps({"occurrences": []})


@pytest.fixture
def smoke_env(
    ann_env: AnnEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[AnnEnv, FakeAdapter]:
    runs = write_files(ann_env.data_dir)
    (runs / SHORTLIST_FILE).write_text(json.dumps(shortlist(GPT, QWEN)))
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
    adapter = FakeAdapter(lambda request, turns: RawResponse(OUTPUT, 1000, 50))
    monkeypatch.setattr(models_cli, "_adapter", lambda settings: adapter)
    return ann_env, adapter


def smoke(env: AnnEnv, *extra: str) -> object:
    return runner.invoke(app, ["models", "smoke", env.split_id, "--comment", env.main, *extra])


def test_smoke_calls_each_model_once_and_records_cost(
    smoke_env: tuple[AnnEnv, FakeAdapter],
) -> None:
    env, adapter = smoke_env
    result = smoke(env, "--budget-usd", "1")
    assert result.exit_code == 0, result.output
    assert [req.model_id for req, _ in adapter.calls] == [GPT, QWEN]
    # Each model runs at its shortlist output limit, with reasoning effort low.
    assert {req.max_output_tokens for req, _ in adapter.calls} == {100}
    assert all(req.reasoning_effort == "low" for req, _ in adapter.calls)
    runs = runs_manifest_dir(env.data_dir)
    manifests = sorted(runs.glob("run-*-smoke-*.json"))
    assert len(manifests) == 2
    m = load_manifest(env.data_dir, manifests[0].stem)
    assert m.phase == "smoke" and m.calls.schema_valid == 1
    assert m.cost.measured_usd is not None and m.cost.budget_usd == Decimal("1")
    assert spent_by_phase(runs)["smoke"] > 0
    # Output in the work dir only; nothing from the comment on stdout or in manifests.
    assert (run_work_dir(env.data_dir, m.run_id) / "e1-output.json").is_file()
    assert ANN_SENTINEL not in result.output
    assert all(ANN_SENTINEL not in p.read_text() for p in manifests)
    assert "measured total" in result.output


def test_smoke_over_budget_calls_nothing(smoke_env: tuple[AnnEnv, FakeAdapter]) -> None:
    env, adapter = smoke_env
    result = smoke(env, "--budget-usd", "0.000001")
    assert result.exit_code == 2
    assert "exceeds --budget-usd" in result.output
    assert adapter.calls == []


def test_smoke_refuses_holdout_and_unlisted_model(
    smoke_env: tuple[AnnEnv, FakeAdapter],
) -> None:
    env, adapter = smoke_env
    args = ["models", "smoke", env.split_id, "--comment", env.holdout, "--budget-usd", "1"]
    result = runner.invoke(app, args)
    assert result.exit_code == 2 and env.holdout in result.output
    result = smoke(env, "--budget-usd", "1", "--model", "other.model-v1:0")
    assert result.exit_code == 2 and "Not on the shortlist" in result.output
    assert adapter.calls == []


def test_smoke_refuses_uncommitted_design(
    smoke_env: tuple[AnnEnv, FakeAdapter], monkeypatch: pytest.MonkeyPatch
) -> None:
    env, adapter = smoke_env

    def refuse() -> DesignInfo:
        raise DesignRefusal("design has uncommitted changes")

    monkeypatch.setattr(design_mod, "check_design", refuse)
    result = smoke(env, "--budget-usd", "1")
    assert result.exit_code == 2 and adapter.calls == []
