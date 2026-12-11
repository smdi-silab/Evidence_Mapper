"""Spec 009 T1: gate scoring inputs are hash-checked (FR-1, AC-1)."""

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from evidence_mapper.evaluation import gate_inputs as gi


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def _repo(tmp_path: Path) -> Path:
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@example.invalid")
    _git(tmp_path, "config", "user.name", "t")
    return tmp_path


def _summary(entries: dict[str, dict[str, str]]) -> str:
    return json.dumps(
        {
            "frozen": "step5",
            "frozen_sha256": "f",
            "set_id": "s",
            "comment_ids": ["c1"],
            "entries": entries,
        },
        indent=1,
    )


def test_ac1_changed_input_refused(tmp_path: Path) -> None:
    """AC-1: a file that differs from its committed hash is refused by name."""
    path = tmp_path / "pass1.occurrences.jsonl"
    path.write_text("{}\n")
    good = hashlib.sha256(b"{}\n").hexdigest()
    assert gi._check(path, good, "pass 1") == good
    path.write_text("{} \n")
    with pytest.raises(gi.GateInputError, match="pass1.occurrences.jsonl differs"):
        gi._check(path, good, "pass 1")
    with pytest.raises(gi.GateInputError, match="missing"):
        gi._check(tmp_path / "absent.jsonl", good, "pass 1")


def test_ac1_step7_may_only_grow(tmp_path: Path) -> None:
    """AC-1: the pool's version of holdout-step7.json is committed, and only entries were
    added since. A changed entry, or no committed version with the pool's hash, is refused."""
    repo = _repo(tmp_path)
    path = repo / "holdout-step7.json"
    old = _summary({"C": {"chain_sha256": "a"}})
    path.write_text(old)
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "pool version")
    pool_sha = hashlib.sha256(old.encode()).hexdigest()

    path.write_text(_summary({"C": {"chain_sha256": "a"}, "B-P1": {"chain_sha256": "b"}}))
    gi.check_step7_append_only(repo, path, pool_sha)  # appended: fine

    path.write_text(_summary({"C": {"chain_sha256": "changed"}, "B-P1": {"chain_sha256": "b"}}))
    with pytest.raises(gi.GateInputError, match="entry 'C' changed"):
        gi.check_step7_append_only(repo, path, pool_sha)

    with pytest.raises(gi.GateInputError, match="no committed version"):
        gi.check_step7_append_only(repo, path, "0" * 64)
