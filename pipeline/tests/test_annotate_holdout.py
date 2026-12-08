"""Spec 006 holdout amendment: batches, lock, adopt, review, log and stop (FR-12 to FR-17;
AC-14 to AC-20). Made-up text only (fixture `holdout_env`)."""

import json
from pathlib import Path

import pytest
from fake_annotation import HOLDOUT_PAIR_ORDER, HoldoutEnv
from typer.testing import CliRunner

from evidence_mapper.annotate import holdout as holdout_mod
from evidence_mapper.annotate import inputs
from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.cli import app

runner = CliRunner()


def cli(*args: str) -> object:
    return runner.invoke(app, ["annotate", *args])


def batch(env: HoldoutEnv, n: int, name: str = "holdout") -> object:
    return cli(
        "tasks",
        env.split_id,
        "--holdout",
        "--set",
        name,
        "--next",
        str(n),
        "--issues",
        str(env.issues_path),
    )


def manifest(env: HoldoutEnv) -> tasks_mod.TaskManifest:
    return tasks_mod.load_task_manifest(env.data_dir, env.set_id)


def files_under(path: Path) -> list[Path]:
    return sorted(p for p in path.rglob("*") if p.is_file()) if path.exists() else []


# AC-14: batches in split order, from representatives, under the holdout folders


def test_ac14_batches_in_split_order_from_representatives(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    r1 = batch(env, 3)
    assert r1.exit_code == 0, r1.output
    first = manifest(env)
    assert first.batches is not None and len(first.batches) == 1
    b1 = first.batches[0]
    assert (b1.batch, b1.first_order, b1.last_order) == (1, 1, 3)
    assert b1.comment_ids == env.reps[:3]
    assert env.member not in [t.comment_id for t in first.tasks]  # order 1's representative only

    r2 = batch(env, 3)
    assert r2.exit_code == 0, r2.output
    second = manifest(env)
    assert second.batches is not None
    b2 = second.batches[1]
    assert (b2.batch, b2.first_order, b2.last_order) == (2, 4, 6)
    assert b2.comment_ids == env.reps[3:6]
    assert second.batches[0] == b1  # the first batch's entry is unchanged
    assert second.tasks[:3] == first.tasks
    for n in (1, 2):
        path = tasks_mod.batch_file_path(env.data_dir, env.set_id, n)
        ids = [t["data"]["comment_id"] for t in json.loads(path.read_text())]
        assert ids == (env.reps[:3] if n == 1 else env.reps[3:6])
    assert inputs.annotations_dir(env.data_dir, env.set_id).parts[-2] == "holdout"


def test_ac14_dev_manifest_has_no_batches_key(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    r = cli("tasks", env.split_id, env.dev, "--set", "d", "--issues", str(env.issues_path))
    assert r.exit_code == 0, r.output
    raw = tasks_mod.manifest_path(env.data_dir, f"{env.freeze_id}.d").read_text()
    assert "batches" not in json.loads(raw)


@pytest.mark.parametrize(
    ("ids", "opts"),
    [
        pytest.param(True, ["--holdout", "--set", "holdout", "--next", "2"], id="comment-ids"),
        pytest.param(False, ["--holdout", "--set", "other", "--next", "2"], id="not-holdout-set"),
        pytest.param(False, ["--set", "holdout", "--next", "2"], id="holdout-without-flag"),
        pytest.param(True, ["--set", "holdout"], id="holdout-set-with-ids"),
        pytest.param(False, ["--holdout", "--set", "holdout"], id="no-next"),
    ],
)
def test_ac14_refusals(holdout_env: HoldoutEnv, ids: bool, opts: list[str]) -> None:
    env = holdout_env
    given = [env.reps[0]] if ids else []
    r = cli("tasks", env.split_id, *given, *opts, "--issues", str(env.issues_path))
    assert r.exit_code != 0
    assert files_under(env.data_dir / "work") == []
    assert files_under(env.data_dir / "manifests" / "annotation") == []


def test_ac14_dev_tasks_still_refuse_holdout_comment(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    r = cli("tasks", env.split_id, env.reps[0], "--set", "d", "--issues", str(env.issues_path))
    assert r.exit_code != 0
    assert env.reps[0] in r.output


# AC-15: limits


def test_ac15_batch_past_stop_refused(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    assert batch(env, 8).exit_code == 0
    log = holdout_mod.HoldoutLog(
        set_id=env.set_id,
        stops=[holdout_mod.StopRecord(at="floor", clusters=10, recorded_at="2099-01-01")],
    )
    holdout_mod.write_log(env.data_dir, log)
    before = manifest(env)
    r = batch(env, 5)
    assert r.exit_code != 0
    assert "stop is 10 clusters" in r.output
    assert manifest(env) == before
    assert not tasks_mod.batch_file_path(env.data_dir, env.set_id, 2).exists()
    assert batch(env, 2).exit_code == 0  # up to the stop is fine


def test_ac15_batch_past_last_marked_refused(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    assert batch(env, 20).exit_code == 0
    r = batch(env, 6)  # 5 marked remain; order 26 is unmarked
    assert r.exit_code != 0
    assert "last marked cluster" in r.output
    assert batch(env, 5).exit_code == 0
    assert env.unmarked not in [t.comment_id for t in manifest(env).tasks]


# AC-16 (batch side): the first batch needs v1.1 and issues v1; later batches check the lock


def test_ac16_first_batch_requires_v1_1_and_issues_v1(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    rubric = inputs.RUBRIC_PATH
    text = rubric.read_text()
    rubric.write_text(text.replace("Frozen v1.1", "Frozen v1.2", 1))
    r = batch(env, 2)
    assert r.exit_code != 0 and "v1.1" in r.output
    rubric.write_text(text)
    v0 = env.issues_path.with_name("issues.v0.json")
    v0.write_text(env.issues_path.read_text().replace('"v1"', '"v0"'))
    r = cli(
        "tasks", env.split_id, "--holdout", "--set", "holdout", "--next", "2", "--issues", str(v0)
    )
    assert r.exit_code != 0 and "issue list v1" in r.output
    assert files_under(env.data_dir / "work") == []


def test_ac16_rubric_or_issue_list_change_refused_at_batch(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    assert batch(env, 2).exit_code == 0
    rubric = inputs.RUBRIC_PATH
    text = rubric.read_text()
    rubric.write_text(text + "\nA late change.\n")
    r = batch(env, 2)
    assert r.exit_code != 0 and "annotation-rubric.md" in r.output
    rubric.write_text(text)
    issues = env.issues_path.read_text()
    env.issues_path.write_text(issues.replace("Made up.", "Changed.", 1))
    r = batch(env, 2)
    assert r.exit_code != 0 and "issues.v1.json" in r.output
    env.issues_path.write_text(issues)
    assert batch(env, 2).exit_code == 0


# AC-20: dev-only commands refuse the holdout set


@pytest.mark.parametrize(
    "args",
    [
        ["agree1", "SID", "--a", "x", "--b", "y"],
        ["adjudicate", "SID"],
        ["groups-signoff", "SID", "--reviewer", "x"],
        ["pairs", "SID", "--seed", "1"],
        ["agreement", "SID"],
    ],
    ids=lambda a: a[0],
)
def test_ac20_dev_only_commands_refuse_holdout(holdout_env: HoldoutEnv, args: list[str]) -> None:
    env = holdout_env
    assert batch(env, 2).exit_code == 0
    before = files_under(env.data_dir)
    r = cli(*[env.set_id if a == "SID" else a for a in args])
    assert r.exit_code != 0
    assert "dev sets only" in r.output
    assert files_under(env.data_dir) == before


def test_holdout_pair_order_fixture_has_member(holdout_env: HoldoutEnv) -> None:
    assert HOLDOUT_PAIR_ORDER == 1 and holdout_env.member


# AC-16 (import side), records, and the holdout import rules (T17)


def _raw_lines(env: HoldoutEnv, kind: str = "occurrences") -> list[dict[str, object]]:
    from evidence_mapper.annotate import ls_import

    path = ls_import.raw_path(env.data_dir, env.set_id, "lead", 1, kind)
    return [json.loads(x) for x in path.read_text().splitlines() if x]


def test_ac16_records_carry_rubric_hash_and_flag(holdout_env: HoldoutEnv, tmp_path: Path) -> None:
    import holdout_flow as hf

    env = holdout_env
    assert hf.batch(env, 3).exit_code == 0
    r = hf.import_all(env, tmp_path, flagged={env.reps[1]})
    assert r.exit_code == 0, r.output
    occ = _raw_lines(env)
    assert len(occ) == 6
    sha = manifest(env).rubric_sha256
    assert all(o["rubric_sha256"] == sha and o["rubric_version"] == "v1.1" for o in occ)
    flagged = {o["comment_id"] for o in occ if o.get("flagged")}
    assert flagged == {env.reps[1]}
    assert all("flagged" not in o for o in occ if o["comment_id"] != env.reps[1])
    raw = inputs.annotations_dir(env.data_dir, env.set_id)
    assert raw.parts[-2:] == ("holdout", env.set_id) and raw.is_dir()


@pytest.mark.parametrize("what", ["rubric", "issues"])
def test_ac16_import_refused_after_change(
    holdout_env: HoldoutEnv, tmp_path: Path, what: str
) -> None:
    import holdout_flow as hf

    env = holdout_env
    assert hf.batch(env, 2).exit_code == 0
    if what == "rubric":
        inputs.RUBRIC_PATH.write_text(inputs.RUBRIC_PATH.read_text() + "\nLate.\n")
    else:
        env.issues_path.write_text(env.issues_path.read_text().replace("Made up.", "X.", 1))
    r = hf.import_all(env, tmp_path)
    assert r.exit_code != 0
    assert ("annotation-rubric.md" if what == "rubric" else "Issue list v1") in r.output
    assert files_under(inputs.annotations_dir(env.data_dir, env.set_id)) == []


def test_holdout_import_needs_every_batch(holdout_env: HoldoutEnv, tmp_path: Path) -> None:
    import holdout_flow as hf

    env = holdout_env
    assert hf.batch(env, 2).exit_code == 0
    export = hf.export_all(env, tmp_path)  # holds batch 1 only
    assert hf.batch(env, 2).exit_code == 0
    r = hf.cli("import", str(export), "--set", env.set_id, "--pass", "1", "--annotator", "lead")
    assert r.exit_code != 0 and "tasks not in the export" in r.output
    assert hf.import_all(env, tmp_path).exit_code == 0  # the whole project's export


def test_holdout_pass3_import_refused(holdout_env: HoldoutEnv, tmp_path: Path) -> None:
    import holdout_flow as hf

    env = holdout_env
    assert hf.batch(env, 2).exit_code == 0
    export = hf.export_all(env, tmp_path)
    r = hf.cli("import", str(export), "--set", env.set_id, "--pass", "3", "--annotator", "lead")
    assert r.exit_code != 0 and "pool spec" in r.output


def test_dev_records_have_no_holdout_fields(ann_env: object, tmp_path: Path) -> None:
    """Dev records keep their earlier shape: no rubric_sha256, no flagged key."""
    from annotate_flow import adjudicated
    from fake_annotation import AnnEnv

    from evidence_mapper.annotate import ls_import

    assert isinstance(ann_env, AnnEnv)
    sid = adjudicated(ann_env, tmp_path)
    for who in ("ann-a", "ann-b"):
        path = ls_import.raw_path(ann_env.data_dir, sid, who, 1, "occurrences")
        for line in path.read_text().splitlines():
            rec = json.loads(line)
            assert "rubric_sha256" not in rec and "flagged" not in rec
