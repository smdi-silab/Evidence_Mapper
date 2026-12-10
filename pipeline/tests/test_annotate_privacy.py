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


def test_ac22_holdout_commands_no_sentinel(
    holdout_env: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-22: the holdout flow (batches, import, batch-log, stop, adopt, groups with flags
    and review, groups-review, timing) at DEBUG. No sentinel in any output or committed
    file; the text exists only under data/work/ and data/annotations/."""
    import holdout_flow as hf
    from fake_annotation import HoldoutEnv

    from evidence_mapper.annotate import groups as groups_mod
    from evidence_mapper.annotate import holdout as holdout_mod

    assert isinstance(holdout_env, HoldoutEnv)
    env = holdout_env
    monkeypatch.setenv("EVIDENCE_MAPPER_LOG_LEVEL", "DEBUG")
    monkeypatch.setattr(holdout_mod, "STOPS", {"floor": 20, "target": 22, "ceiling": 25})
    data_dir = env.data_dir
    frozen = {n: _tree_hashes(data_dir / n) for n in ("raw", "extracted", "manifests/freezes")}
    hf.OUTPUTS.clear()

    hf.to_pass2(env, tmp_path, flagged={env.reps[0]}, sentinel=STATEMENT_SENTINEL)
    assert hf.cli("groups", env.set_id, "--proposer", "lead").exit_code == 0
    gf = groups_mod.load_groups(data_dir, env.set_id)
    assert gf is not None
    from evidence_mapper.annotate import adjudicate as adj_mod

    occ = adj_mod.load_adjudicated_occurrences(data_dir, env.set_id)
    flagged = next(o.occurrence_id for o in occ if o.flagged)
    own = next(str(g.group_id) for g in gf.groups if flagged in g.members)
    other = next(str(g.group_id) for g in gf.groups if g.kind == "claim" and g.group_id != own)
    groups_mod.write_flags(
        data_dir,
        groups_mod.FlagsFile(
            set_id=env.set_id,
            pairs=[
                groups_mod.FlagPair(
                    a=own,
                    b=other,
                    note=STATEMENT_SENTINEL,
                    decision="kept",
                    reason=STATEMENT_SENTINEL,
                )
            ],
        ),
    )
    assert hf.cli("groups", env.set_id).exit_code == 0
    r = hf.cli("groups-review", env.set_id, "--reviewer", "lead")
    assert r.exit_code == 0, r.output
    assert hf.cli("timing", env.set_id).exit_code == 0
    assert hf.cli("pairs", env.set_id, "--seed", "1").exit_code != 0  # refused by ID only

    commands = {c for c, _ in hf.OUTPUTS}
    assert {
        "tasks",
        "import",
        "batch-log",
        "stop",
        "adopt",
        "groups",
        "groups-review",
        "timing",
        "pairs",
    } <= commands
    for command, out in hf.OUTPUTS:
        for s in SENTINELS:
            assert s not in out, f"{s!r} in the output of {command}"

    committed = [p for p in (data_dir / "manifests").rglob("*") if p.is_file()]
    names = {p.name for p in committed}
    assert {
        "tasks.json",
        "annotations.json",
        "adoption.json",
        "holdout-log.json",
        "timing.md",
    } <= names
    assert "groups.json" not in names  # holdout group membership stays local (plan decision 1)
    for p in committed:
        content = p.read_bytes()
        for s in SENTINELS:
            assert s.encode() not in content, f"{s!r} in {p.relative_to(data_dir)}"

    with_text = [
        p.relative_to(data_dir)
        for p in data_dir.rglob("*")
        if p.is_file() and any(s.encode() in p.read_bytes() for s in SENTINELS[:2])
    ]
    assert any(p.parts[:2] == ("annotations", "holdout") for p in with_text)
    for p in with_text:
        assert p.parts[0] in ("work", "annotations", "raw", "extracted", "sources"), p
        assert "dev" not in p.parts, p
    for name, before in frozen.items():
        assert _tree_hashes(data_dir / name) == before, name


def test_ac30_review_commands_no_sentinel(
    holdout_env: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC-30: the reviewed-draft flow (draft, import as claude-draft, review page, the lead's
    answers and notes, review-apply, batch-log, adopt --reviewed) at DEBUG. No sentinel in
    any output or committed file; the text exists only under data/work/ and data/annotations/."""
    import holdout_flow as hf
    import test_annotate_review as tr
    from fake_annotation import HoldoutEnv

    from evidence_mapper.annotate import review as rv

    assert isinstance(holdout_env, HoldoutEnv)
    env = holdout_env
    monkeypatch.setenv("EVIDENCE_MAPPER_LOG_LEVEL", "DEBUG")
    data_dir = env.data_dir
    frozen = {n: _tree_hashes(data_dir / n) for n in ("raw", "extracted", "manifests/freezes")}
    hf.OUTPUTS.clear()

    assert hf.batch(env, 2).exit_code == 0
    tr.draft_and_import(env, sentinel=STATEMENT_SENTINEL, evidence=True)

    def stop_at_once(self: object, *args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as m:  # the command's server stops at once; ours runs below
        m.setattr("http.server.HTTPServer.serve_forever", stop_at_once)
        r = hf.cli("review", env.set_id, "--batch", "1", "--no-browser")
    assert r.exit_code == 0, r.output

    server = rv.batch_server(data_dir, env.set_id, 1)
    items = rv.draft_items(data_dir, env.set_id)
    with tr.running(server):
        for n, oid in enumerate(sorted(items)):
            ans = ("agree", "not_sure", "disagree")[n % 3]
            body = {"id": oid, "answer": ans, "note": f"{STATEMENT_SENTINEL} why"}
            assert tr.http(server, "/answer", body)[0] == 200
        cid = env.reps[0]
        body = {"comment_id": cid, "missed": f"{STATEMENT_SENTINEL} missed", "done": True}
        assert tr.http(server, "/comment", body)[0] == 200

    for args in (
        ("review-apply", env.set_id),
        ("batch-log", env.set_id, "--batch", "1", "--hours", "0.5", "--note", "Review time."),
        ("adopt", env.set_id, "--reviewed"),
    ):
        r = hf.cli(*args)
        assert r.exit_code == 0, r.output

    commands = {c for c, _ in hf.OUTPUTS}
    assert {"draft", "import", "review", "review-apply", "batch-log", "adopt"} <= commands
    for command, out in hf.OUTPUTS:
        for s in SENTINELS:
            assert s not in out, f"{s!r} in the output of {command}"
    committed = [p for p in (data_dir / "manifests").rglob("*") if p.is_file()]
    assert {"annotations.json", "adoption.json", "holdout-log.json"} <= {p.name for p in committed}
    for p in committed:
        for s in SENTINELS:
            assert s.encode() not in p.read_bytes(), f"{s!r} in {p.relative_to(data_dir)}"
    with_text = [
        p.relative_to(data_dir)
        for p in data_dir.rglob("*")
        if p.is_file() and STATEMENT_SENTINEL.encode() in p.read_bytes()
    ]
    assert any(p.parts[:3] == ("annotations", "holdout", env.set_id) for p in with_text)
    for p in with_text:
        assert p.parts[0] in ("work", "annotations"), p
    for name, before in frozen.items():
        assert _tree_hashes(data_dir / name) == before, name
