"""g0-unit task 8.1: a dry run of G0 from start to finish on the annotation fixture, with fake
readers and `models/fake.py` in place of Claude and Bedrock:

grid -> anchor-order -> tasks (U1 to U4) -> freeze -> the anchor page (clicks over HTTP) ->
fake readers answer from their task files -> import -> validity (4 units x 3 runs) -> score.

The fake readers see only their task files, as the real ones will: their unit IDs come from
the `[<unit-id>]` lines, and U1's quote from the data block. Every committed file and every
line of terminal output is checked for comment text (SP-01).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import g0_freeze_helper
import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from test_annotate_review import http, running
from test_g0_anchor import _server
from test_g0_grid_cli import _make_set, _pilots_present
from test_g0_validity_cli import _answer
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.evaluation.g0 import cli as g0_cli
from evidence_mapper.evaluation.g0.score import Scorecard, Status
from evidence_mapper.models.client import DATA_TAG
from evidence_mapper.models.fake import FakeAdapter

runner = CliRunner()
STATEMENT = "fake reader statement kept local"
UNIT_LINE = re.compile(r"^\[([^\]\s]+#[sp]\d{4})\] ", re.M)


@pytest.fixture
def env(ann_env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    _make_set(ann_env, "dev30", ann_env.main, ann_env.long)
    _make_set(ann_env, "task10", ann_env.rep)
    _pilots_present(ann_env)
    monkeypatch.setattr(g0_cli, "git_info", lambda: g0_freeze_helper.CLEAN)
    fake = FakeAdapter(_answer)
    monkeypatch.setattr(g0_cli, "_adapter", lambda settings: fake)
    ann_env.fake = fake  # type: ignore[attr-defined]
    return ann_env


OUTPUTS: list[str] = []


def g0(*args: str) -> str:
    result = runner.invoke(app, ["g0", *args])
    assert result.exit_code == 0, (args, result.output)
    OUTPUTS.append(result.output)
    return result.output


def _task_files(env: AnnEnv, unit: str) -> dict[str, str]:
    d = g0_cli.t.tasks_dir(env.data_dir, f"{env.freeze_id}.dev30", g0_cli.t.Unit(unit))
    return {p.stem: p.read_text() for p in sorted(d.glob("*.md"))}


def _data_block(task: str) -> str:
    start = task.index(">", task.index(f"<{DATA_TAG}")) + 1
    return task[start : task.index(f"</{DATA_TAG}>")]


def fake_reader(env: AnnEnv, unit: str, reader: str) -> dict[str, Any]:
    """Answers built from the task files only. Both readers mark each comment's first unit
    a claim; reader b also marks the second a recommendation (so A is below 1)."""
    sid = f"{env.freeze_id}.dev30"
    comments = []
    for cid, task in _task_files(env, unit).items():
        if unit == "u1":
            lines = [ln for ln in _data_block(task).splitlines() if ln and not ln.startswith("[")]
            quote = " ".join(lines[0].split()[:6])
            fields = {
                "statement": STATEMENT,
                "issue_primary": ["ISS-COST"],
                "evidence_status": ["NO_EVIDENCE_IDENTIFIED"],
            }
            region = {"key": "o1", "label": "CLAIM", "quote": quote, "fields": fields}
            comments.append({"comment_id": cid, "regions": [region]})
            continue
        ids = UNIT_LINE.findall(task)
        assert ids, f"{unit} task file for {cid} shows no unit IDs"
        if unit == "u2":
            units = {ids[0]: [{"kind": "claim", "statement": STATEMENT}]}
            if reader == "b" and len(ids) > 1:
                units[ids[1]] = [{"kind": "recommendation", "statement": STATEMENT}]
            comments.append({"comment_id": cid, "units": units})
        else:
            labels = {u: "none" for u in ids} | {ids[0]: "claim"}
            if reader == "b" and len(ids) > 1:
                labels[ids[1]] = "recommendation"
            comments.append({"comment_id": cid, "labels": labels})
    body: dict[str, Any] = {"set_id": sid, "comments": comments}
    if unit != "u1":
        body["unit"] = unit
    return body


def _committed(env: AnnEnv) -> list[Path]:
    m = env.data_dir / "manifests"
    return [*(m / "g0").glob("*.json"), *(m / "runs").glob("run-*.json")]


def test_dry_run_from_grid_to_scorecard(env: AnnEnv) -> None:
    OUTPUTS.clear()
    root, sid = env.data_dir, f"{env.freeze_id}.dev30"

    g0("grid", sid)
    g0("anchor-order", sid)
    g0_freeze_helper.prepare(env)  # output limits and prices, as in the real data directory
    for unit in ("u1", "u2", "u3", "u4"):
        g0("tasks", sid, "--unit", unit)
        assert len(_task_files(env, unit)) == 2
    g0("freeze", sid)

    # The lead labels the anchor on the page, before any read or run exists.
    server, af = _server(env)
    with running(server):
        for cid in af.anchor:
            grid = g0_cli.g.GridsFile.model_validate_json(
                g0_cli.grids_path(root, sid).read_text()
            ).comment(cid)
            for s in grid.sentences[:2]:
                payload = {"comment_id": cid, "sentence": s.unit_id, "kind": "claim"}
                assert http(server, "/add", payload)[0] == 200
            assert http(server, "/done", {"comment_id": cid})[0] == 200

    # Fake readers, then the import.
    incoming = root / "work" / "g0" / "incoming"
    incoming.mkdir(parents=True)
    for unit in ("u1", "u2", "u3", "u4"):
        for reader, model in (("a", "fake-opus"), ("b", "fake-sonnet")):
            path = incoming / f"{unit}-{reader}.json"
            path.write_text(json.dumps(fake_reader(env, unit, reader)))
            out = g0(
                "import", sid, "--unit", unit, "--reader", reader,
                "--model-id", model, "--labels", str(path),
            )  # fmt: skip
            assert "2/2 valid, 0 failing, 0 not read" in out, out

    # Validity: every unit, three runs each, on the fake model.
    for unit in ("u1", "u2", "u3", "u4"):
        for run in ("1", "2", "3"):
            out = g0("validity", sid, "--unit", unit, "--run", run, "--budget-usd", "1")
            assert "infrastructure errors 0" in out

    g0("score", sid)
    card = Scorecard.model_validate_json(g0_cli.scorecard_path(root).read_text())

    assert len(card.run_manifests) == 12
    for vm in card.validity:
        assert len(vm.runs) == 3 and vm.complete_runs == 3
        assert vm.valid.x == vm.valid.n > 0 and vm.distinct_invalid_calls == 0
        assert vm.status == Status.directional  # the fixture makes far fewer than 150 calls
    for am in card.agreement:
        assert am.comments_scored == am.comments_in_set == 2
        assert am.interval is not None and am.f1.n > 0
    by = {m.unit: m for m in card.agreement}
    assert (by["u1"].matched, by["u1"].n_a, by["u1"].n_b) == (2, 2, 2)  # same quotes
    assert by["u2"].matched == 2 and by["u2"].n_b > by["u2"].n_a
    gap = {m.unit: m for m in card.gap}
    lead_props = 2 * len(af.anchor)
    assert gap["u2"].gap is not None and gap["u2"].gap.lead_positives <= lead_props
    assert card.reader_models["u3/b"] == ["fake-sonnet"]
    assert card.finest_clearing_unit is None

    # No comment text or reader statement anywhere committed or printed.
    for path in _committed(env):
        body = path.read_text()
        assert ANN_SENTINEL not in body and STATEMENT not in body, path.name
    for out in OUTPUTS:
        assert ANN_SENTINEL not in out and STATEMENT not in out
