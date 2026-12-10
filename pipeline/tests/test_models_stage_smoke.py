"""T16: `models smoke-stages` for W, Q, P1 and P2 against a fake adapter (R8a). No AWS call."""

import json
import re
import shutil
from pathlib import Path

import pytest
from annotate_flow import full_flow
from fake_annotation import ANN_SENTINEL, AnnEnv
from test_evaluation_challenge import _case, _written
from test_models_smoke import GPT, QWEN, smoke_env  # noqa: F401 - fixture
from typer.testing import CliRunner

from evidence_mapper.annotate.adjudicate import load_adjudicated_occurrences
from evidence_mapper.cli import app
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation.challenge import challenge_path
from evidence_mapper.models import prompts as prompts_mod
from evidence_mapper.models.client import ModelRequest, RawResponse, Turn
from evidence_mapper.models.fake import FakeAdapter
from evidence_mapper.models.limits import LIMITS_FILE, load_limits
from evidence_mapper.models.prices import runs_manifest_dir
from evidence_mapper.runs.manifest import load_manifest

runner = CliRunner()


def _reply(request: ModelRequest, turns: list[Turn]) -> RawResponse:
    stage = request.prompt_id.split("@")[0]
    if stage == "w":
        ids = [b.block_id for b in request.data_blocks]
        body = {"groups": [[i] for i in ids]}
    elif stage == "q":
        body = {"judgment": "not_equivalent", "differing_scope_field": None}
    else:
        body = {"label": "UNRELATED"}
    return RawResponse(json.dumps(body), 500, 300 if stage == "w" else 100)


@pytest.fixture
def stage_env(
    smoke_env: tuple[AnnEnv, FakeAdapter],  # noqa: F811
    tmp_path: Path,
) -> tuple[AnnEnv, FakeAdapter]:
    env, adapter = smoke_env
    adapter.responses = _reply
    sid = full_flow(env, tmp_path, sentinel=ANN_SENTINEL)
    prompts = Path(prompts_mod.PROMPTS_DIR)
    for name in ("w", "q", "p1", "p2"):
        (prompts / name).mkdir()
        shutil.copy(REPO_ROOT / "pipeline" / "prompts" / name / "v1.md", prompts / name / "v1.md")
    occ = load_adjudicated_occurrences(env.data_dir, sid)[0]
    dev = {
        "source": "dev",
        "occurrence_id": occ.occurrence_id,
        "comment_id": occ.comment_id,
        "span_text": None,
        "spans": [s.model_dump() for s in occ.spans],
        "normalized_statement": "x",
        "issue_primary": occ.issue_primary,
        "scope": {k.value: v.model_dump(mode="json") for k, v in occ.scope.items()},
    }
    cases = [_case(1, occ.kind.value, dev, _written("injected " * 200), category="injection")]
    cases += [_case(n, "claim", _written(f"a{n}"), _written(f"b{n}")) for n in range(2, 21)]
    path = challenge_path(env.data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(c) + "\n" for c in cases))
    return env, adapter


def _run(env: AnnEnv, *extra: str) -> object:
    return runner.invoke(app, ["models", "smoke-stages", env.split_id, "--set", "t", *extra])


def test_t16_estimate_only_calls_nothing(stage_env: tuple[AnnEnv, FakeAdapter]) -> None:
    env, adapter = stage_env
    result = _run(env, "--estimate-only")
    assert result.exit_code == 0, result.output
    assert adapter.call_count == 0
    assert "p2:" in result.output and "total" in result.output


def test_t16_no_budget_refused(stage_env: tuple[AnnEnv, FakeAdapter]) -> None:
    env, adapter = stage_env
    result = _run(env)
    assert result.exit_code == 2
    assert adapter.call_count == 0


def test_t16_calls_each_stage_per_model_and_sets_r8a_caps(
    stage_env: tuple[AnnEnv, FakeAdapter],
) -> None:
    env, adapter = stage_env
    result = _run(env, "--budget-usd", "1")
    assert result.exit_code == 0, result.output
    assert adapter.call_count == 8  # 4 stages x 2 models
    assert ANN_SENTINEL not in result.output and "injected" not in result.output
    runs = runs_manifest_dir(env.data_dir)
    limits = load_limits(runs / LIMITS_FILE)
    # B = 300 (W) or 100; x = X, so cap = min(L, roundup_1024(2B)) = 1024.
    for stage in ("w", "q", "p1", "p2"):
        assert limits.stages[stage].caps == {GPT: 1024, QWEN: 1024}
        assert len(limits.stages[stage].smoke_run_ids) == 2
    assert limits.stages["e1"].caps == {GPT: 16000, QWEN: 8000}
    run_ids = re.findall(r"run=(\S+)", result.output)
    manifests = [load_manifest(env.data_dir, r) for r in run_ids]
    assert {m.phase for m in manifests} == {"smoke"}
    assert any(m.inputs.challenge_set is not None for m in manifests)  # the long injected case
    for r in run_ids:
        assert ANN_SENTINEL not in (runs / f"{r}.json").read_text()
    # Caps are fixed once set.
    again = _run(env, "--budget-usd", "1")
    assert again.exit_code == 2 and "already set" in again.output
