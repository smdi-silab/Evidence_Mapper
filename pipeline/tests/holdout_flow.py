"""The holdout flow through the CLI, on the holdout fixture (spec 006 FR-12 to FR-18).

Each built holdout task gets one claim and one recommendation, so counts are easy to work by
hand: per comment, 1 claim and 1 recommendation. `sentinel` goes into statements and notes.
"""

import json
from pathlib import Path
from typing import Any

from fake_annotation import HoldoutEnv, R, export_task, occ_fields, write_export
from typer.testing import CliRunner

from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.cli import app

runner = CliRunner()
OUTPUTS: list[tuple[str, str]] = []  # (command, stdout + stderr), for AC-22


def cli(*args: str) -> Any:
    result = runner.invoke(app, ["annotate", *args])
    OUTPUTS.append((" ".join(args[:1]), result.stdout + result.stderr))
    return result


def batch(env: HoldoutEnv, n: int) -> Any:
    return cli(
        "tasks",
        env.split_id,
        "--holdout",
        "--set",
        "holdout",
        "--next",
        str(n),
        "--issues",
        str(env.issues_path),
    )


def all_task_texts(env: HoldoutEnv) -> list[tuple[str, str]]:
    """(comment ID, task text) for every built batch, in order: what a whole-project
    Label Studio export holds."""
    manifest = tasks_mod.load_task_manifest(env.data_dir, env.set_id)
    out = []
    for b in manifest.batches or []:
        path = tasks_mod.batch_file_path(env.data_dir, env.set_id, b.batch)
        out += [(t["data"]["comment_id"], t["data"]["text"]) for t in json.loads(path.read_text())]
    return out


def export_all(
    env: HoldoutEnv,
    tmp: Path,
    *,
    lead: float = 120.0,
    flagged: set[str] = frozenset(),  # type: ignore[assignment]
    sentinel: str = "",
    name: str = "lead",
) -> Path:
    tasks = []
    for cid, text in all_task_texts(env):
        claim_fields = occ_fields(issue="ISS-CRIT", statement=f"{sentinel} Too strict.")
        if cid in flagged:
            claim_fields["flag"] = ["related_elsewhere"]
        regions = [
            R("c", "CLAIM", find="criteria are too strict", fields=claim_fields),
            R(
                "r",
                "RECOMMENDATION",
                find="EPA should delay the rule",
                fields=occ_fields(
                    issue="ISS-COST",
                    rec=True,
                    statement=f"{sentinel} Delay.",
                    notes=f"{sentinel} note",
                ),
            ),
        ]
        tasks.append(export_task(cid, text, regions, lead_time=lead))
    return write_export(tmp / f"{name}.export.json", tasks)


def import_all(env: HoldoutEnv, tmp: Path, *, replace: bool = True, **kw: Any) -> Any:
    path = export_all(env, tmp, **kw)
    args = ["import", str(path), "--set", env.set_id, "--pass", "1", "--annotator", "lead"]
    return cli(*args, *(["--replace"] if replace else []))


def log_batch(env: HoldoutEnv, n: int, hours: float) -> Any:
    return cli("batch-log", env.set_id, "--batch", str(n), "--hours", str(hours))


def to_pass2(
    env: HoldoutEnv, tmp: Path, *, flagged: set[str] = frozenset(), sentinel: str = ""
) -> None:  # type: ignore[assignment]
    """Batches of 10 and 10 (orders 1 to 20), one import, both batches logged, a stop at
    `floor` (patched to 20 clusters by the caller), and the reference adopted."""
    for args in ((10,), (10,)):
        r = batch(env, *args)
        assert r.exit_code == 0, r.output
    r = import_all(env, tmp, flagged=flagged, sentinel=sentinel)
    assert r.exit_code == 0, r.output
    for n, h in ((1, 2.5), (2, 1.5)):
        r = log_batch(env, n, h)
        assert r.exit_code == 0, r.output
    for args in (
        ("stop", env.set_id, "--at", "floor"),
        ("adopt", env.set_id, "--annotator", "lead"),
    ):
        r = cli(*args)
        assert r.exit_code == 0, r.output
