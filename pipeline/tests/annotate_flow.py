"""The whole spec 006 flow through the CLI, on the annotation fixture (for T8, T10, T11)."""

import json
from pathlib import Path
from typing import Any

from fake_annotation import ANN_SENTINEL, AnnEnv, R, export_task, occ_fields, write_export
from typer.testing import CliRunner

from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.cli import app

runner = CliRunner()
OUTPUTS: list[tuple[str, str]] = []  # (command, stdout + stderr) of every call, for AC-11


def cli(*args: str) -> Any:
    result = runner.invoke(app, ["annotate", *args])
    OUTPUTS.append((" ".join(args[:1]), result.stdout + result.stderr))
    return result


# (region ID, label, text to find, issue)
OCCURRENCES = [
    ("c1", "CLAIM", f"{ANN_SENTINEL} The proposed oxygen criteria are too strict", "ISS-CRIT"),
    ("c2", "CLAIM", "Page three says sturgeon need more oxygen", "ISS-CRIT"),
    ("c3", "CLAIM", "Its last page about costs.", "ISS-COST"),
    ("c4", "CLAIM", "covers only one summer season", "ISS-COST"),
    ("r1", "RECOMMENDATION", "EPA should extend the compliance schedule by ten years", "ISS-COST"),
    ("r2", "RECOMMENDATION", "ammonia limits", "ISS-CRIT"),
]


def adjudicated(env: AnnEnv, tmp: Path, sentinel: str = "") -> str:
    """Two annotators who agree on everything, adjudicated by default decisions."""
    assert (
        cli(
            "tasks", env.split_id, env.main, "--set", "t", "--issues", str(env.issues_path)
        ).exit_code
        == 0
    )
    sid = f"{env.freeze_id}.t"
    text = json.loads(tasks_mod.task_file_path(env.data_dir, sid, 1).read_text())[0]["data"]["text"]
    regions = [
        R(
            rid,
            label,
            find=find,
            fields=occ_fields(
                issue=issue,
                rec=label == "RECOMMENDATION",
                statement=f"{sentinel} Statement {rid}.",
                notes=f"{sentinel} note",
            ),
        )
        for rid, label, find, issue in OCCURRENCES
    ]
    for who in ("ann-a", "ann-b"):
        path = write_export(tmp / f"{who}.json", [export_task(env.main, text, regions)])
        result = cli("import", str(path), "--set", sid, "--pass", "1", "--annotator", who)
        assert result.exit_code == 0, result.output
    assert cli("agree1", sid, "--a", "ann-a", "--b", "ann-b").exit_code == 0
    result = cli("adjudicate", sid)
    assert result.exit_code == 0, result.output
    return sid


def pass3_export(
    env: AnnEnv,
    sid: str,
    labels: dict[int, dict[str, Any]],
    lead: float,
    default: str = "UNRELATED",
) -> list:
    tasks = json.loads(tasks_mod.task_file_path(env.data_dir, sid, 3).read_text())
    out = []
    for i, t in enumerate(tasks):
        fields = labels.get(i, {"label": [default]})
        result = [
            {
                "id": f"x{i}{name}",
                "from_name": name,
                "to_name": "a",
                "type": "choices" if isinstance(v, list) else "textarea",
                "value": {"choices": v} if isinstance(v, list) else {"text": [v]},
            }
            for name, v in fields.items()
        ]
        out.append(
            {
                "data": t["data"],
                "annotations": [
                    {
                        "id": i,
                        "result": result,
                        "was_cancelled": False,
                        "lead_time": lead,
                        "created_at": "2099-05-03T10:00:00Z",
                        "updated_at": "2099-05-03T10:00:00Z",
                    }
                ],
            }
        )
    return out


def full_flow(env: AnnEnv, tmp: Path, sentinel: str = "") -> str:
    """Tasks, two pass 1 imports, adjudication, groups, sign-off, pairs and two pass 3
    imports. `sentinel` goes into statements and notes everywhere. Returns the set ID."""
    sid = adjudicated(env, tmp, sentinel=sentinel)
    for args in (
        ("groups", sid, "--proposer", "ann-a"),
        ("groups-signoff", sid, "--reviewer", "ann-b"),
        ("pairs", sid, "--seed", "5", "--cross-issue", "3"),
    ):
        result = cli(*args)
        assert result.exit_code == 0, result.output
    for who, label in (("ann-a", "UNRELATED"), ("ann-b", "RELATED_COMPATIBLE")):
        labels = {0: {"label": ["UNRELATED"], "notes": f"{sentinel} note"}}
        export = pass3_export(env, sid, labels, 45.0, default=label)
        path = write_export(tmp / f"{who}.p3.json", export)
        result = cli("import", str(path), "--set", sid, "--pass", "3", "--annotator", who)
        assert result.exit_code == 0, result.output
    return sid


def pass3_decisions(env: AnnEnv, tmp: Path, drop: int = 0) -> Path:
    """Claude Code's pass 3 decisions for set `t`'s disagreements (amendment 6), all
    `RELATED_COMPATIBLE`; `drop` leaves the first ones out. Needs no embed extra."""
    from evidence_mapper.annotate.pass3_adjudicate import disagreements
    from evidence_mapper.runs.baseline import load_pass3

    sid = f"{env.freeze_id}.t"
    todo = disagreements(
        load_pass3(env.data_dir, sid, "ann-a"), load_pass3(env.data_dir, sid, "ann-b")
    )
    body = {
        "decided_by": "claude-code",
        "decided_on": "2099-01-01",
        "rubric": "v1.1",
        "decisions": [
            {
                "pair_id": p,
                "label": "RELATED_COMPATIBLE",
                "subtype": "refines",
                "reason": f"{ANN_SENTINEL} reason",
            }
            for p in todo[drop:]
        ],
    }
    path = tmp / "decisions.json"
    path.write_text(json.dumps(body))
    return path
