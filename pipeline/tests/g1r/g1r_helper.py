"""Test helper: G1r on the annotation fixture.

dev30 is {main, long} and the four pilot sets hold {rep}, as G0b's guard expects. `setup`
builds the sets and G0's dev30 grids as the commands would. `fake_run` writes a run's
manifest and outputs (`g0-outputs.json`) with propositions on chosen grid sentences, and
`point_constants` points G1r's constants at the fixture.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from fake_annotation import AnnEnv
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.evaluation.g0.grid import CommentGrid, GridsFile
from evidence_mapper.evaluation.g0b import cli as g0b_cli
from evidence_mapper.evaluation.g0b import review as rv
from evidence_mapper.evaluation.g1r import constants as k
from evidence_mapper.split.manifest import GitInfo

runner = CliRunner()
CLEAN = GitInfo(code_commit="0" * 40, worktree_clean=True)
DIRTY = GitInfo(code_commit="0" * 40, worktree_clean=False)
STATEMENT = "model statement shown on the page"
RUNS = ("run-1-fixture", "run-2-fixture", "run-3-fixture")


def make_set(env: AnnEnv, name: str, *ids: str) -> None:
    result = runner.invoke(
        app,
        ["annotate", "tasks", env.split_id, *ids, "--set", name, "--issues", str(env.issues_path)],
    )
    assert result.exit_code == 0, result.output


def setup(env: AnnEnv) -> AnnEnv:
    make_set(env, "dev30", env.main, env.long)
    make_set(env, "task10", env.rep)
    ann = env.data_dir / "manifests" / "annotation"
    src = ann / f"{env.freeze_id}.task10" / "tasks.json"
    for name in ("task10b", "task10c", "task10d"):
        d = ann / f"{env.freeze_id}.{name}"
        d.mkdir(parents=True, exist_ok=True)
        m = json.loads(src.read_text())
        m["set_id"] = f"{env.freeze_id}.{name}"
        (d / "tasks.json").write_text(json.dumps(m))
    result = runner.invoke(app, ["g0", "grid", f"{env.freeze_id}.dev30"])
    assert result.exit_code == 0, result.output
    return env


def dev30_sid(env: AnnEnv) -> str:
    return f"{env.freeze_id}.dev30"


def grids_path(env: AnnEnv) -> Path:
    return env.data_dir / "manifests" / "g0" / f"{dev30_sid(env)}.grids.json"


def grids(env: AnnEnv) -> dict[str, CommentGrid]:
    gf = GridsFile.model_validate_json(grids_path(env).read_text())
    return {c.comment_id: c for c in gf.comments}


def sentences(env: AnnEnv, cid: str) -> list[str]:
    return [s.unit_id for s in grids(env)[cid].sentences]


Props = dict[str, dict[str, list[tuple[str, str]]]]  # comment -> unit ID -> [(kind, statement)]


def outputs(props: Props, *, invalid: tuple[str, ...] = ()) -> dict[str, Any]:
    """A `g0-outputs.json` body: one call per comment, holding every unit listed."""
    calls = []
    for n, (cid, units) in enumerate(props.items()):
        calls.append(
            {
                "call_id": f"call-{n}",
                "comment_id": cid,
                "unit_ids": list(units),
                "called": True,
                "valid": cid not in invalid,
                "error": None if cid not in invalid else "schema",
                "problems": [],
                "output": {
                    "units": [
                        {
                            "unit_id": u,
                            "propositions": [{"kind": kd, "statement": s} for kd, s in ps],
                        }
                        for u, ps in units.items()
                    ]
                },
                "attempts": [],
            }
        )
    return {"calls": calls}


def outputs_path(env: AnnEnv, run_id: str) -> Path:
    return env.data_dir / "work" / "runs" / run_id / "g0-outputs.json"


def manifest_path(env: AnnEnv, run_id: str) -> Path:
    return env.data_dir / "manifests" / "runs" / f"{run_id}.json"


def fake_run(env: AnnEnv, run_id: str, props: Props, **kw: Any) -> None:
    out = outputs_path(env, run_id)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(outputs(props, **kw)))
    man = manifest_path(env, run_id)
    man.parent.mkdir(parents=True, exist_ok=True)
    man.write_text(json.dumps({"run_id": run_id}))


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def default_props(env: AnnEnv) -> Props:
    """Run 1: three propositions on main, one on long."""
    m, lg = sentences(env, env.main), sentences(env, env.long)
    return {
        env.main: {m[0]: [("claim", STATEMENT), ("recommendation", "two")], m[1]: [("claim", "3")]},
        env.long: {lg[0]: [("claim", "four")]},
    }


def point_constants(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    """G1r's constants on the fixture: its split, no excluded comment, its runs and hashes."""
    monkeypatch.setattr(k, "SPLIT_ID", env.split_id)
    monkeypatch.setattr(k, "EXCLUDED", ())
    monkeypatch.setattr(k, "N_COMMENTS", 2)
    monkeypatch.setattr(k, "RUN_ID", RUNS[0])
    monkeypatch.setattr(k, "COMPARISON_RUN_IDS", RUNS[1:])
    monkeypatch.setattr(k, "OUTPUTS_SHA256", sha(outputs_path(env, RUNS[0])))
    monkeypatch.setattr(k, "MANIFEST_SHA256", sha(manifest_path(env, RUNS[0])))
    monkeypatch.setattr(k, "GRIDS_SHA256", sha(grids_path(env)))
    g0b_frozen = env.data_dir / "manifests" / "g0b" / "frozen.json"
    g0b_frozen.parent.mkdir(parents=True, exist_ok=True)
    g0b_frozen.write_text("{}\n")
    monkeypatch.setattr(k, "G0B_FROZEN_SHA256", sha(g0b_frozen))


def all_runs(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    """Runs 1 to 3 (2 and 3 differ from 1 by one proposition each) and the constants."""
    props = default_props(env)
    fake_run(env, RUNS[0], props)
    m = sentences(env, env.main)
    two = json.loads(json.dumps(props))
    two[env.main][m[1]] = []  # one claim fewer
    fake_run(env, RUNS[1], two)
    three = json.loads(json.dumps(props))
    three[env.main][m[1]] = [["recommendation", "3"]]  # kind changed
    fake_run(env, RUNS[2], three)
    point_constants(env, monkeypatch)


def built_tasks(env: AnnEnv, ids: list[str]) -> dict[str, Any]:
    ctx = g0b_cli.load_ctx(env.split_id)
    return {b.record.comment_id: b for b in g0b_cli.build(ctx, ids, (dev30_sid(env),))}


def labels_for(props: Props) -> rv.ReaderLabels:
    from evidence_mapper.evaluation.g0 import reads as r

    return rv.ReaderLabels(
        {
            c: {
                u: [r.Proposition(kind=kd, statement=s) for kd, s in ps]
                for u, ps in units.items()
                if ps
            }
            for c, units in props.items()
        },
        {c: "f" * 64 for c in props},
        [],
    )


def g1r(*args: str, code: int = 0) -> str:
    from fake_annotation import ANN_SENTINEL

    result = runner.invoke(app, ["g1r", *args])
    assert result.exit_code == code, result.output
    assert ANN_SENTINEL not in result.output and STATEMENT not in result.output
    return result.output


def instructions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`docs/g1r/lead-review.md` (written in task 6.1) as a temporary file."""
    from evidence_mapper.evaluation.g1r import freeze as fz

    path = tmp_path / "lead-review.md"
    path.write_text("# G1r lead review (fixture)\n")
    monkeypatch.setitem(fz.INSTRUCTIONS, "instructions:lead-review", path)
    return path


def ready(env: AnnEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    """Sets, grids, the three runs, the constants and the instructions: ready to freeze."""
    setup(env)
    all_runs(env, monkeypatch)
    instructions(tmp_path, monkeypatch)
    return env


def freeze(monkeypatch: pytest.MonkeyPatch, git: GitInfo = CLEAN, code: int = 0) -> str:
    from evidence_mapper.evaluation.g1r import cli as g1r_cli

    monkeypatch.setattr(g1r_cli, "git_info", lambda: git)
    return g1r("freeze", code=code)


def _git(cwd: Path, *args: str) -> None:
    import subprocess

    subprocess.run(
        ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


def commit_freeze(env: AnnEnv) -> None:
    """Commit frozen.json in a git repository made in the fixture's data directory."""
    if not (env.data_dir / ".git").exists():
        _git(env.data_dir, "init", "-q")
    _git(env.data_dir, "add", "manifests/g1r/frozen.json")
    _git(env.data_dir, "commit", "-q", "-m", "freeze")


def complete_review(env: AnnEnv, disagree: int = 0) -> None:
    """Mark every proposition Agree (the first `disagree` Disagree), add one Missing mark on
    main, and mark every comment done, as the page would save it."""
    from evidence_mapper.evaluation.g0b.constants import Mark
    from evidence_mapper.evaluation.g1r import cli as g1r_cli

    ctx = g1r_cli.load_ctx()
    review, _ = g1r_cli.open_review(ctx)
    saved = review.load()
    n = 0
    for cid in ctx.comment_ids:
        cr = saved.comment(cid)
        for key in rv.keys(review.labels, cid):
            mark = Mark.disagree if n < disagree else Mark.agree
            cr.marks[key] = rv.PropMark(mark=mark, at="t")
            n += 1
        cr.done = True
        cr.seconds_open = 60.0
    first = sentences(env, env.main)[0]
    saved.comment(env.main).missing.append(
        rv.MissingMark(id="m1", sentence=first, kind="recommendation", at="t")
    )
    rv.save_review(env.data_dir, saved, review_file=g1r_cli.REVIEW_FILE)
