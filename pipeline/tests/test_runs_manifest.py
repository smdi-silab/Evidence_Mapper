"""Spec 007 T7: the design check (FR-5, AC-5) and run manifests (FR-5, AC-6 fields)."""

import json
import subprocess
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fake_annotation import AnnEnv
from typer.testing import CliRunner

from evidence_mapper.annotate.inputs import load_issue_list, rubric_info
from evidence_mapper.cli import app
from evidence_mapper.models.client import CallRecord
from evidence_mapper.models.cost import spent_by_phase
from evidence_mapper.models.prices import runs_manifest_dir
from evidence_mapper.runs.design import DesignInfo, DesignRefusal, check_design
from evidence_mapper.runs.guard import check_dev_only
from evidence_mapper.runs.manifest import (
    CallStats,
    CodeInfo,
    CostInfo,
    Hashed,
    ModelInfo,
    RunManifest,
    RunManifestError,
    Timings,
    call_stats,
    inputs_for,
    load_manifest,
    make_run_id,
    write_manifest,
)
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import DESIGN_DOC, split_path
from evidence_mapper.split.text import load_freeze, splits_dir

runner = CliRunner()

FROZEN = "# Design\n\n- **Status:** Frozen v1, 2099-01-01, by the lead's approval.\n"
DRAFT = "# Design\n\n- **Status:** Draft v0.3, awaiting approval.\n"


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "test@example.invalid")
    git(repo, "config", "user.name", "Test")
    (repo / DESIGN_DOC).write_text(FROZEN)
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "design")
    return repo


# AC-5


def test_frozen_committed_design_passes(repo: Path) -> None:
    info = check_design(repo)
    assert info.version == "v1"
    assert len(info.commit) == 40 and len(info.sha256) == 64


def test_ac5_dirty_design_refused(repo: Path) -> None:
    (repo / DESIGN_DOC).write_text(FROZEN + "\nAn uncommitted edit.\n")
    with pytest.raises(DesignRefusal, match="uncommitted"):
        check_design(repo)


def test_ac5_unfrozen_version_refused(repo: Path) -> None:
    (repo / DESIGN_DOC).write_text(DRAFT)
    git(repo, "commit", "-q", "-am", "draft")
    with pytest.raises(DesignRefusal, match="not frozen"):
        check_design(repo)


def test_ac5_unknown_frozen_version_refused(repo: Path) -> None:
    (repo / DESIGN_DOC).write_text(FROZEN.replace("Frozen v1", "Frozen v1.1"))
    git(repo, "commit", "-q", "-am", "amendment not yet recorded in code")
    with pytest.raises(DesignRefusal, match="v1.1"):
        check_design(repo)


def test_ac5_uncommitted_design_refused(tmp_path: Path) -> None:
    repo = tmp_path / "bare"
    (repo / "docs").mkdir(parents=True)
    git(repo, "init", "-q")
    (repo / DESIGN_DOC).write_text(FROZEN)
    with pytest.raises(DesignRefusal):
        check_design(repo)


def test_the_real_design_is_frozen_v1() -> None:
    """The repository's design reads as frozen v1 (dirtiness depends on the worktree)."""
    from evidence_mapper.config import REPO_ROOT
    from evidence_mapper.runs.design import design_version

    assert design_version((REPO_ROOT / DESIGN_DOC).read_text(encoding="utf-8")) == "v1"


# AC-6 fields

FR5_KEYS = {
    "run_id",
    "phase",
    "stage",
    "variant",
    "inputs",
    "design",
    "code",
    "prompts",
    "model",
    "thresholds",
    "k",
    "seeds",
    "versions",
    "calls",
    "counts",
    "cost",
    "timings",
    "reports",
}
INPUT_KEYS = {"freeze", "split", "sets", "comment_ids", "rubric", "issue_list"}


def record(**overrides: object) -> CallRecord:
    fields: dict[str, object] = {
        "call_id": "e1@v1:000001",
        "adapter": "fake",
        "model_id": "m",
        "prompt_id": "e1@v1",
        "prompt_sha256": "a" * 64,
        "data_block_ids": ["c#000"],
        "data_sha256": "b" * 64,
        "parameters": {"temperature": 0.0},
        "input_tokens": 100,
        "output_tokens": 40,
        "latency_ms": 5,
        "attempts": 1,
        "schema_valid": True,
    }
    fields.update(overrides)
    return CallRecord.model_validate(fields)


def build_manifest(env: AnnEnv) -> RunManifest:
    runner.invoke(
        app,
        [
            "annotate",
            "tasks",
            env.split_id,
            env.main,
            "--set",
            "devset",
            "--issues",
            str(env.issues_path),
        ],
    )
    index = SplitIndex.load(split_path(splits_dir(env.data_dir), env.split_id))
    selection = check_dev_only(env.data_dir, index, env.freeze_id, set_names=["devset"])
    freeze = load_freeze(env.data_dir, env.freeze_id)
    records = [
        record(),
        record(
            call_id="e1@v1:000002",
            retries=2,
            attempts=3,
            schema_valid=False,
            error="schema_invalid",
        ),
    ]
    now = datetime(2099, 1, 1, 12, 0, tzinfo=UTC)
    return RunManifest(
        run_id=make_run_id("e1", "gpt-oss-20b", now),
        phase="r1",
        stage="e1",
        variant="C",
        inputs=inputs_for(
            env.data_dir, freeze, index, selection, rubric_info(), load_issue_list(env.issues_path)
        ),
        design=DesignInfo(version="v1", commit="c" * 40, sha256="d" * 64),
        code=CodeInfo(commit="e" * 40, worktree_clean=True, tool_version="0.1.0"),
        prompts=[Hashed(id="e1@v1", sha256="a" * 64)],
        model=ModelInfo(
            model_id="m", adapter="fake", parameters={"temperature": 0.0, "seed": "unsupported"}
        ),
        thresholds={},
        k=None,
        seeds={"sample": 1},
        versions={"chunker": "v1", "span_verifier": "v1", "normalization": "v1", "e1_output": "v1"},
        calls=call_stats(records),
        counts={"spans_exact": 3, "spans_rejected": 1},
        cost=CostInfo(
            price_file_sha256="f" * 64,
            budget_usd=Decimal("1"),
            estimated_usd=Decimal("0.5"),
            measured_usd=Decimal("0.4321"),
        ),
        timings=Timings(started_at=now.isoformat(), finished_at=now.isoformat(), wall_ms=10),
        reports={"score.md": "9" * 64},
    )


def test_ac6_manifest_has_fr5_fields(ann_env: AnnEnv) -> None:
    manifest = build_manifest(ann_env)
    path = write_manifest(ann_env.data_dir, manifest)
    data = json.loads(path.read_text())
    assert set(data) >= FR5_KEYS
    assert set(data["inputs"]) >= INPUT_KEYS
    assert data["inputs"]["sets"][0]["id"] == f"{ann_env.freeze_id}.devset"
    assert len(data["inputs"]["split"]["sha256"]) == 64
    assert data["inputs"]["comment_ids"] == [ann_env.main]
    assert data["calls"] == {
        "calls": 2,
        "attempts": 4,
        "retries": 2,
        "schema_valid": 1,
        "errors": {"schema_invalid": 1},
        "input_tokens": 200,
        "output_tokens": 80,
        "latency_ms_total": 10,
    }
    assert data["run_id"] == "run-20990101T120000Z-e1-gpt-oss-20b"
    assert load_manifest(ann_env.data_dir, manifest.run_id) == manifest


def test_manifest_is_never_overwritten_and_feeds_the_ledger(ann_env: AnnEnv) -> None:
    manifest = build_manifest(ann_env)
    write_manifest(ann_env.data_dir, manifest)
    with pytest.raises(RunManifestError, match="already exists"):
        write_manifest(ann_env.data_dir, manifest)
    assert spent_by_phase(runs_manifest_dir(ann_env.data_dir)) == {"r1": Decimal("0.4321")}


def test_call_stats_empty() -> None:
    assert call_stats([]) == CallStats()
