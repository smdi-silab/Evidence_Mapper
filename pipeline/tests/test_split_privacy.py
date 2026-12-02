"""Privacy and frozen-data tests across every split command (spec 005: AC-8; NFRs; SP-01).

Every command runs with DEBUG logging over a fixture whose bodies, attachment text and PDF
headings carry sentinel strings. No sentinel may reach stdout, stderr or any committed
output; text may appear only under the gitignored data/work/. The freeze is never written.
"""

import hashlib
import json
from pathlib import Path

import pytest
from fake_api import PDF_SENTINEL, pdf_bytes
from fake_docket import FakeComment
from fake_freeze import (
    HEADING_SENTINEL,
    LETTER,
    TEXT_SENTINEL,
    build_freeze,
    long_pdf,
)
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import Settings
from evidence_mapper.split import manifest as split_manifest
from evidence_mapper.split.manifest import GitInfo

runner = CliRunner()
SENTINELS = (TEXT_SENTINEL, PDF_SENTINEL, HEADING_SENTINEL, "SENTINEL")
TAU = "0.9"


def _tree_hashes(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


@pytest.fixture
def docket(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, str, str]:
    long_c = FakeComment(600, body="See attached.", attachments=["pdf"])
    short_c = FakeComment(601, body="Cover note.", attachments=["pdf"])
    cs = [
        FakeComment(602, body=LETTER),
        FakeComment(603, body=LETTER.replace("firm schedule", "clear schedule") + " Signed."),
        FakeComment(604, body=LETTER.replace("Thank you", "Thanks") + " A resident."),
        long_c,
        short_c,
    ]
    files = {
        long_c.file_name(1): long_pdf(20, {2: f"Findings {HEADING_SENTINEL}"}, toc=False),
        short_c.file_name(1): pdf_bytes([f"{PDF_SENTINEL} and the data are attached here."]),
    }
    data_dir, freeze_id = build_freeze(tmp_path, cs, files)
    for name in Settings.env_names():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EVIDENCE_MAPPER_DATA_DIR", str(data_dir))
    monkeypatch.setenv("EVIDENCE_MAPPER_LOG_LEVEL", "DEBUG")
    monkeypatch.setattr(
        split_manifest, "git_info", lambda: GitInfo(code_commit="c", worktree_clean=True)
    )
    return data_dir, freeze_id, f"{long_c.id}_attachment_1"


def _run(args: list[str], outputs: dict[str, str]) -> None:
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    outputs[f"{args[1]} stdout"] = result.stdout
    outputs[f"{args[1]} stderr"] = result.stderr


def test_ac8_no_sentinel_in_outputs_or_logs_and_text_only_in_ignored_paths(
    docket: tuple[Path, str, str],
) -> None:
    """AC-8: no comment text in stdout, stderr or committed outputs; text only in data/work/."""
    data_dir, freeze_id, long_att = docket
    frozen = {
        name: _tree_hashes(data_dir / name) for name in ("raw", "extracted", "manifests/freezes")
    }
    splits = data_dir / "manifests" / "splits"
    outputs: dict[str, str] = {}

    _run(["split", "sweep", freeze_id], outputs)
    _run(["split", "review", freeze_id, "--threshold", TAU], outputs)
    review = json.loads((splits / f"{freeze_id}.review.json").read_text())
    assert review["pairs"], "the fixture should put pairs in the review band"
    for p in review["pairs"]:
        p["decision"] = "same"
    (splits / f"{freeze_id}.review.json").write_text(json.dumps(review))
    _run(["split", "headings", freeze_id], outputs)
    sections = json.loads((splits / f"{freeze_id}.sections.json").read_text())
    sections["attachments"][long_att]["pages"] = [[2, 5]]
    (splits / f"{freeze_id}.sections.json").write_text(json.dumps(sections))
    _run(["split", "make", freeze_id, "--threshold", TAU, "--split-id", "s1"], outputs)
    _run(["split", "verify", "s1"], outputs)

    assert any("DEBUG" in v or "INFO" in v for k, v in outputs.items() if "stderr" in k)
    for f in (data_dir / "manifests").rglob("*"):
        if f.is_file():
            outputs[str(f.relative_to(data_dir))] = f.read_text(encoding="utf-8")
    assert {f"manifests/splits/{freeze_id}.{k}" for k in ("sweep.md", "review.json")} <= set(
        outputs
    )
    for name, text in outputs.items():
        for sentinel in SENTINELS:
            assert sentinel not in text, f"{sentinel!r} in {name}"

    # The text does exist, but only in the local work folder.
    work = data_dir / "work" / "splits" / freeze_id
    local = {p.name: p.read_text() for p in work.iterdir()}
    assert TEXT_SENTINEL in local[f"review-{float(TAU):.2f}.html"]
    assert HEADING_SENTINEL in local["headings.md"]
    written_with_text = [
        p
        for p in data_dir.rglob("*")
        if p.is_file()
        and any(s.encode() in p.read_bytes() for s in (TEXT_SENTINEL, HEADING_SENTINEL))
    ]
    for p in written_with_text:
        rel = p.relative_to(data_dir).parts
        assert rel[0] in ("work", "raw", "extracted"), p  # local work, or the freeze itself

    # The freeze is never written (ADR 0007).
    for name, before in frozen.items():
        assert _tree_hashes(data_dir / name) == before, name
