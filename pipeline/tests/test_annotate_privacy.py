"""Spec 006 T11: privacy across every annotate command (AC-11; SP-01; ADR 0007).

Every command runs with DEBUG logging over a fixture whose comment text carries a sentinel
(inside an annotated span, so it reaches pass 3 tasks), and whose normalized statements and
notes carry another. No sentinel may reach stdout, stderr or any file under data/manifests/
(the committed outputs). The text does exist, but only under the gitignored data/work/ and
data/annotations/ (and the freeze itself). The freeze is never written.
"""

import hashlib
from pathlib import Path

import annotate_flow
import pytest
from annotate_flow import cli, full_flow
from fake_annotation import ANN_SENTINEL, AnnEnv

STATEMENT_SENTINEL = "SENTINEL-ANNOT-STATEMENT-e41a"
SENTINELS = (ANN_SENTINEL, STATEMENT_SENTINEL, "SENTINEL")


def _tree_hashes(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_ac11_no_sentinel_in_committed_files_or_logs(
    ann_env: AnnEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("EVIDENCE_MAPPER_LOG_LEVEL", "DEBUG")
    data_dir = ann_env.data_dir
    frozen = {n: _tree_hashes(data_dir / n) for n in ("raw", "extracted", "manifests/freezes")}
    annotate_flow.OUTPUTS.clear()

    assert cli("config", "--issues", str(ann_env.issues_path)).exit_code == 0
    sid = full_flow(ann_env, tmp_path, sentinel=STATEMENT_SENTINEL)
    assert cli("agreement", sid).exit_code == 0
    # A refused command names IDs, not text.
    assert (
        cli(
            "tasks",
            ann_env.split_id,
            ann_env.holdout,
            "--set",
            "x",
            "--issues",
            str(ann_env.issues_path),
        ).exit_code
        == 2
    )

    commands = {c for c, _ in annotate_flow.OUTPUTS}
    assert {
        "config",
        "tasks",
        "import",
        "agree1",
        "adjudicate",
        "groups",
        "groups-signoff",
        "pairs",
        "agreement",
    } <= commands
    assert any("INFO" in out or "DEBUG" in out for _, out in annotate_flow.OUTPUTS)
    for command, out in annotate_flow.OUTPUTS:
        for s in SENTINELS:
            assert s not in out, f"{s!r} in the output of {command}"

    committed = [p for p in (data_dir / "manifests").rglob("*") if p.is_file()]
    assert any(p.name == "agreement.md" for p in committed)
    for p in committed:
        content = p.read_bytes()
        for s in SENTINELS:
            assert s.encode() not in content, f"{s!r} in {p.relative_to(data_dir)}"

    # The text is there, but only in gitignored local folders (or the freeze's own files).
    with_text = [
        p.relative_to(data_dir)
        for p in data_dir.rglob("*")
        if p.is_file() and any(s.encode() in p.read_bytes() for s in SENTINELS[:2])
    ]
    assert any(p.parts[0] == "work" for p in with_text)
    assert any(p.parts[0] == "annotations" for p in with_text)
    for p in with_text:
        assert p.parts[0] in ("work", "annotations", "raw", "extracted", "sources"), p

    for name, before in frozen.items():
        assert _tree_hashes(data_dir / name) == before, name
