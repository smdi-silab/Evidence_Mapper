"""Spec 007 T10: the step 5 freeze (FR-15, AC-8) and the configuration check (AC-11)."""

import json
import subprocess
from pathlib import Path

import pytest

from evidence_mapper.runs import select as S
from evidence_mapper.runs.design import DesignInfo
from evidence_mapper.runs.freeze import (
    ChosenValue,
    FreezeDraft,
    FreezeError,
    check_config,
    frozen_path,
    load_frozen,
    make_freeze,
)

DESIGN = DesignInfo(version="v1", commit="c" * 40, sha256="d" * 64)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    for rel, text in {
        "pipeline/prompts/e1/v2.md": "# System\ns\n# Instructions\ni\n",
        "pipeline/prompts/q/v1.md": "# System\ns\n# Instructions\nq\n",
        "pipeline/prompts/p2/v1.md": "# System\ns\n# Instructions\np\n",
        "pipeline/lexicons/cues.v1.txt": "should\nmust\n",
        "pipeline/schemas/e1_output.v1.json": "{}\n",
    }.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    return root


def decision(rule: str, subject: str, choice: str, run_id: str) -> S.Decision:
    option = S.OptionScores(name=choice, run_ids=[run_id], deciding=S.Metric(value=0.5, n=100))
    return S.Decision(
        rule=rule,
        subject=subject,
        options=[option],
        incumbent=choice,
        choice=choice,
        outcome="incumbent_kept",
        data_driven=True,
    )


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    data = tmp_path / "data"
    S.record(data, decision("R1", "model", "openai.gpt-oss-20b-1:0", "run-a"))
    S.record(data, decision("R2", "e1", "e1@v2", "run-b"))
    S.record(data, decision("R7", "retrieval K", "20", "run-c"))
    return data


def draft(**overrides: object) -> FreezeDraft:
    fields: dict[str, object] = {
        "model_id": {"value": "openai.gpt-oss-20b-1:0", "selection_id": "sel-001-r1"},
        "parameters": {"temperature": 0.0, "reasoning_effort": "low", "max_output_tokens_e1": 4096},
        "prompts": {
            "e1": {"value": "e1@v2", "selection_id": "sel-002-r2"},
            "q": {"value": "q@v1"},
            "p2": {"value": "p2@v1"},
        },
        "settings": {
            "k": {"value": "20", "selection_id": "sel-003-r7"},
            "m": {"value": "10"},
            "tau_eq": {"value": "0.85"},
        },
        "seeds": {"sample": 1},
        "embedding": {"model_id": "BAAI/bge-small-en-v1.5", "revision": "abc123"},
        "versions": {"chunker": "v1", "span_verifier": "v1", "normalization": "v1"},
        "files": {
            "lexicon": "pipeline/lexicons/cues.v1.txt",
            "schema:e1": "pipeline/schemas/e1_output.v1.json",
        },
    }
    fields.update(overrides)
    return FreezeDraft.model_validate(fields)


def test_freeze_records_hashes_selections_and_runs(data_dir: Path, root: Path) -> None:
    path, config = make_freeze(data_dir, "step5", draft(), DESIGN, root=root)
    assert path == frozen_path(data_dir, "step5")
    data = json.loads(path.read_text())
    assert {f["role"] for f in data["files"]} == {
        "prompt:e1",
        "prompt:q",
        "prompt:p2",
        "lexicon",
        "schema:e1",
    }
    assert all(len(f["sha256"]) == 64 for f in data["files"])
    assert sorted(data["selections"]) == ["sel-001-r1", "sel-002-r2", "sel-003-r7"]
    assert data["run_ids"] == ["run-a", "run-b", "run-c"]
    assert data["design"]["version"] == "v1"
    assert load_frozen(data_dir, "step5", root=root) == config


def test_freeze_never_overwrites(data_dir: Path, root: Path) -> None:
    make_freeze(data_dir, "step5", draft(), DESIGN, root=root)
    with pytest.raises(FreezeError, match="never overwritten"):
        make_freeze(data_dir, "step5", draft(), DESIGN, root=root)


def test_freeze_refuses_value_its_selection_did_not_choose(data_dir: Path, root: Path) -> None:
    bad = draft(settings={"k": {"value": "10", "selection_id": "sel-003-r7"}})
    with pytest.raises(FreezeError, match="sel-003-r7 chose 20, not 10"):
        make_freeze(data_dir, "step5", bad, DESIGN, root=root)
    missing = draft(prompts={"e1": {"value": "e1@v3", "selection_id": "sel-009-r2"}})
    with pytest.raises(FreezeError) as info:
        make_freeze(data_dir, "step5", missing, DESIGN, root=root)
    assert "no selection sel-009-r2" in str(info.value)
    assert "pipeline/prompts/e1/v3.md" in str(info.value)
    assert not frozen_path(data_dir, "step5").exists()


def test_ac8_changed_prompt_names_file(data_dir: Path, root: Path) -> None:
    make_freeze(data_dir, "step5", draft(), DESIGN, root=root)
    (root / "pipeline/prompts/q/v1.md").write_text("# System\ns\n# Instructions\nchanged\n")
    with pytest.raises(FreezeError) as info:
        load_frozen(data_dir, "step5", root=root)
    assert "pipeline/prompts/q/v1.md (prompt:q) changed" in str(info.value)


def test_ac8_changed_lexicon_and_missing_schema_named(data_dir: Path, root: Path) -> None:
    make_freeze(data_dir, "step5", draft(), DESIGN, root=root)
    (root / "pipeline/lexicons/cues.v1.txt").write_text("should\n")
    (root / "pipeline/schemas/e1_output.v1.json").unlink()
    with pytest.raises(FreezeError) as info:
        load_frozen(data_dir, "step5", root=root)
    assert "cues.v1.txt (lexicon) changed" in str(info.value)
    assert "e1_output.v1.json (schema:e1) is missing" in str(info.value)


def test_ac11_pilot_check_refuses_mismatched_config(data_dir: Path, root: Path) -> None:
    make_freeze(data_dir, "step5", draft(), DESIGN, root=root)
    check_config(data_dir, "step5", draft(), root=root)  # the frozen configuration passes
    for changed in (
        draft(settings={"k": {"value": "50"}, "m": {"value": "10"}, "tau_eq": {"value": "0.85"}}),
        draft(
            parameters={"temperature": 0.2, "reasoning_effort": "low", "max_output_tokens_e1": 4096}
        ),
        draft(model_id={"value": "qwen.qwen3-32b-v1:0"}),
        draft(files={"lexicon": "pipeline/lexicons/cues.v1.txt"}),
    ):
        with pytest.raises(FreezeError, match="refused"):
            check_config(data_dir, "step5", changed, root=root)


def test_ac11_selection_ids_do_not_change_the_config_hash(data_dir: Path, root: Path) -> None:
    make_freeze(data_dir, "step5", draft(), DESIGN, root=root)
    same = draft(model_id=ChosenValue(value="openai.gpt-oss-20b-1:0").model_dump())
    check_config(data_dir, "step5", same, root=root)
