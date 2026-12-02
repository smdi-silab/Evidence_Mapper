"""Tests for `split verify` and the lookup (spec 005: FR-12, FR-13; AC-7, AC-9)."""

import json
from pathlib import Path

import pytest
from conftest import SplitEnv
from test_split_make import GIT, TAU, review
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.split import manifest as split_manifest
from evidence_mapper.split.lookup import NotInSplit, SplitIndex

runner = CliRunner()


@pytest.fixture
def made(split_env: SplitEnv, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, str, dict, str]:
    monkeypatch.setattr(split_manifest, "git_info", lambda: GIT)
    data_dir, freeze_id, ids = split_env
    review(data_dir, freeze_id)
    result = runner.invoke(
        app, ["split", "make", freeze_id, "--threshold", str(TAU), "--split-id", "s1"]
    )
    assert result.exit_code == 0, result.output
    return data_dir, freeze_id, ids, "s1"


def test_ac7_verify_passes_then_names_comment_with_changed_file(
    made: tuple[Path, str, dict, str],
) -> None:
    """AC-7: unchanged freeze -> exit 0; a frozen file with different bytes -> non-zero, named."""
    data_dir, freeze_id, ids, split_id = made
    result = runner.invoke(app, ["split", "verify", split_id])
    assert result.exit_code == 0, result.output
    assert "OK" in result.output

    pdf_comment = ids["campaign"][-1]  # the copy that arrived as a PDF attachment
    frozen = data_dir / "raw" / freeze_id / "files" / f"{pdf_comment}_attachment_1.pdf"
    frozen.chmod(0o644)  # the freeze makes files read-only
    frozen.write_bytes(frozen.read_bytes() + b"\n% tampered")
    result = runner.invoke(app, ["split", "verify", split_id])
    assert result.exit_code == 1
    assert f"{pdf_comment}: attachment 1 file SHA-256 differs" in result.output


def test_verify_detects_changed_text_and_freeze_manifest(
    made: tuple[Path, str, dict, str],
) -> None:
    data_dir, freeze_id, ids, split_id = made
    pages = data_dir / "extracted" / freeze_id / "pages.jsonl"
    rows = [json.loads(line) for line in pages.read_text().splitlines()]
    target = ids["unrelated"][0]
    for row in rows:
        if row["item_id"] == target:
            row["text"] += " edited"
    pages.chmod(0o644)
    pages.write_text("".join(json.dumps(r) + "\n" for r in rows))
    manifest = data_dir / "manifests" / "freezes" / f"{freeze_id}.jsonl"
    manifest.write_text(manifest.read_text() + "\n")
    result = runner.invoke(app, ["split", "verify", split_id])
    assert result.exit_code == 1
    assert f"{target}: clustering text SHA-256 differs" in result.output
    assert "freeze manifest" in result.output


def test_verify_unknown_split(made: tuple[Path, str, dict, str]) -> None:
    assert runner.invoke(app, ["split", "verify", "nope"]).exit_code == 1


def test_ac9_lookup_returns_side_and_representative_and_rejects_unknown_id(
    made: tuple[Path, str, dict, str],
) -> None:
    """AC-9: the lookup returns each comment's recorded side and representative."""
    data_dir, _, ids, split_id = made
    path = data_dir / "manifests" / "splits" / f"{split_id}.json"
    recorded = json.loads(path.read_text())
    index = SplitIndex.load(path)
    assert index.split_id == split_id
    for cluster in recorded["clusters"]:
        for member in cluster["members"]:
            a = index.assignment(member["comment_id"])
            assert a.side == cluster["side"]
            assert a.representative == cluster["representative"]
            assert a.cluster_id == cluster["cluster_id"]
    everyone = ids["campaign"] + ids["unrelated"]
    assert sorted(index.comment_ids("dev") + index.comment_ids("holdout")) == sorted(everyone)
    with pytest.raises(NotInSplit):
        index.assignment("EPA-HQ-OW-2099-0010-9999")
