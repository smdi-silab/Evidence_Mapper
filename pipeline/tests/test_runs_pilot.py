"""T27: the pilot check's configuration check (spec 007 FR-16, AC-11; plan amendment 7)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from test_runs_canon import QWEN
from test_runs_pairs import PAIRS_LIMITS
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import Settings
from evidence_mapper.extraction import chunk
from evidence_mapper.models.limits import LIMITS_FILE, OutputLimits
from evidence_mapper.models.prices import runs_manifest_dir
from evidence_mapper.runs import cli as runs_cli
from evidence_mapper.runs import pilot
from evidence_mapper.runs.design import DesignInfo
from evidence_mapper.runs.freeze import (
    FreezeDraft,
    FreezeError,
    FrozenConfig,
    frozen_path,
    load_frozen,
    make_freeze,
)

runner = CliRunner()
DESIGN = DesignInfo(version="v1", commit="c" * 40, sha256="d" * 64)
PROMPTS = ("e1@v1", "w@v1", "q@v2", "p1@v1", "p2@v1")


def _limits() -> OutputLimits:
    return OutputLimits.model_validate(PAIRS_LIMITS)


def _base() -> FreezeDraft:
    """A draft naming the frozen choices; `live_draft` fills in what the code fixes."""
    return FreezeDraft.model_validate(
        {
            "model_id": {"value": QWEN},
            "parameters": {},
            "prompts": {p.split("@")[0]: {"value": p} for p in PROMPTS},
            "settings": {"k": {"value": "20"}, "tau_eq": {"value": "0.85"}},
            "embedding": {},
            "versions": {},
            "files": {},
        }
    )


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    for p in PROMPTS:
        stem, _, version = p.partition("@")
        path = root / "pipeline" / "prompts" / stem / f"{version}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"# System\ns\n# Instructions\n{stem}\n")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


@pytest.fixture
def frozen(tmp_path: Path, root: Path) -> Path:
    """A freeze of exactly what the code runs now. Returns the data dir."""
    data = tmp_path / "data"
    make_freeze(data, "step5", pilot.live_draft(_base(), _limits()), DESIGN, root=root)
    return data


def test_ac11_live_configuration_matching_the_freeze_passes(frozen: Path, root: Path) -> None:
    config = pilot.check_frozen(frozen, "step5", _limits(), root)
    assert config.draft.parameters["max_output_tokens.p2"] == 1024
    assert config.draft.versions["chunker"] == chunk.CHUNKER_VERSION


def test_ac11_code_change_since_the_freeze_refused(
    frozen: Path, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(chunk, "CHUNKER_VERSION", "v2")
    with pytest.raises(FreezeError, match="differs from frozen step5"):
        pilot.check_frozen(frozen, "step5", _limits(), root)


def test_ac11_changed_output_cap_refused(frozen: Path, root: Path) -> None:
    data = json.loads(json.dumps(PAIRS_LIMITS))
    data["stages"]["p2"]["caps"][QWEN] = 2048
    with pytest.raises(FreezeError, match="differs from frozen step5"):
        pilot.check_frozen(frozen, "step5", OutputLimits.model_validate(data), root)


def test_ac11_modules_disagreeing_on_reasoning_effort_refused(
    frozen: Path, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from evidence_mapper.canonicalization import pairwise

    monkeypatch.setattr(pairwise, "REASONING_EFFORT", "medium")
    with pytest.raises(FreezeError, match="differs from frozen step5"):
        pilot.check_frozen(frozen, "step5", _limits(), root)


def test_ac11_changed_prompt_file_refused(frozen: Path, root: Path) -> None:
    (root / "pipeline" / "prompts" / "p2" / "v1.md").write_text("# System\nx\n# Instructions\ny\n")
    with pytest.raises(FreezeError, match="pipeline/prompts/p2/v1.md"):
        pilot.check_frozen(frozen, "step5", _limits(), root)


def test_ac11_loaded_file_with_another_hash_refused(frozen: Path, root: Path) -> None:
    config = load_frozen(frozen, "step5", root=root)
    sha = next(f.sha256 for f in config.files if f.role == "prompt:e1")
    pilot.check_used_files(config, {"prompt:e1": sha})
    with pytest.raises(FreezeError, match="prompt:e1"):
        pilot.check_used_files(config, {"prompt:e1": "0" * 64})
    with pytest.raises(FreezeError, match="rubric: loaded sha256 111111111111, frozen none"):
        pilot.check_used_files(config, {"rubric": "1" * 64})


def test_fr16_runs_once(frozen: Path) -> None:
    pilot.check_not_run(frozen, "step5")
    runs = runs_manifest_dir(frozen)
    (runs / "run-20261210T000000Z-e1-x.json").write_text(json.dumps({"phase": "phase5"}))
    pilot.check_not_run(frozen, "step5")
    (runs / "run-20261210T000001Z-e1-y.json").write_text(json.dumps({"phase": "pilot"}))
    with pytest.raises(pilot.PilotRefusal, match="run-20261210T000001Z-e1-y.json"):
        pilot.check_not_run(frozen, "step5")


@pytest.fixture
def cli_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A data dir with the output limits and a frozen file listing no files (so it loads
    against the real repo). No split, no comments: nothing past the AC-11 check can run."""
    data = tmp_path / "cli-data"
    runs = runs_manifest_dir(data)
    runs.mkdir(parents=True)
    (runs / LIMITS_FILE).write_text(json.dumps(PAIRS_LIMITS))
    for name in Settings.env_names():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EVIDENCE_MAPPER_DATA_DIR", str(data))

    def no_call(settings: Settings) -> None:
        raise AssertionError("a model adapter was created")

    monkeypatch.setattr(runs_cli, "_model_adapter", no_call)
    return data


def _write_frozen(data: Path, draft: FreezeDraft) -> None:
    config = FrozenConfig(
        name="step5",
        created_at="2026-12-10T00:00:00+00:00",
        tool_version="0",
        code_commit=None,
        worktree_clean=None,
        design=DESIGN,
        draft=draft,
        files=[],
        selections={},
        run_ids=[],
    )
    frozen_path(data, "step5").write_text(json.dumps(config.model_dump(mode="json")))


def test_ac11_pilot_check_command_refuses_mismatch_before_any_call(cli_data: Path) -> None:
    live = pilot.live_draft(_base(), _limits())
    changed = live.model_copy(update={"versions": {**live.versions, "chunker": "v0"}})
    _write_frozen(cli_data, changed)
    result = runner.invoke(
        app, ["run", "pilot-check", "step5", "EPA-HQ-OW-2023-0222.v1.split1", "--budget-usd", "5"]
    )
    assert result.exit_code == runs_cli.REFUSED, result.output
    assert "differs from frozen step5; refused" in result.output
    assert not pilot.summary_path(cli_data, "step5").exists()


def test_ac11_matching_configuration_passes_the_check(cli_data: Path) -> None:
    """Control: the same command with a matching freeze gets past AC-11 and stops later, at
    the missing split, without a refusal."""
    _write_frozen(cli_data, pilot.live_draft(_base(), _limits()))
    result = runner.invoke(
        app, ["run", "pilot-check", "step5", "EPA-HQ-OW-2023-0222.v1.split1", "--budget-usd", "5"]
    )
    assert result.exit_code == 1, result.output
    assert "differs from frozen" not in result.output
