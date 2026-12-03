"""Spec 006 T7: adjudication (FR-5; AC-13)."""

import json
from pathlib import Path
from typing import Any

import pytest
from fake_annotation import AnnEnv, R, export_task, occ_fields, write_export
from typer.testing import CliRunner

from evidence_mapper.annotate import adjudicate as adj_mod
from evidence_mapper.annotate import ls_import
from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.annotate.inputs import adjudication_path
from evidence_mapper.cli import app

runner = CliRunner()
CLAIM = "The proposed oxygen criteria are too strict"
REC_A = "EPA should extend the compliance schedule by ten years"
REC_B = "EPA should extend the compliance schedule"


def _cli(*args: str) -> Any:
    return runner.invoke(app, ["annotate", *args])


@pytest.fixture
def two_annotators(ann_env: AnnEnv, tmp_path: Path) -> tuple[AnnEnv, str]:
    env = ann_env
    assert (
        _cli(
            "tasks", env.split_id, env.main, "--set", "t", "--issues", str(env.issues_path)
        ).exit_code
        == 0
    )
    sid = f"{env.freeze_id}.t"
    text = json.loads(tasks_mod.task_file_path(env.data_dir, sid, 1).read_text())[0]["data"]["text"]
    a = [
        R("c1", "CLAIM", find=CLAIM, fields=occ_fields(statement="A's claim.")),
        R("r1", "RECOMMENDATION", find=REC_A, fields=occ_fields(rec=True, issue="ISS-COST")),
        R("x1", "CLAIM", find="ammonia limits", fields=occ_fields()),
    ]
    b = [
        R(
            "c1",
            "CLAIM",
            find=CLAIM,
            fields=occ_fields(statement="B's claim.", evidence="EVIDENCE_INCLUDED"),
        ),
        R("r1", "RECOMMENDATION", find=REC_B, fields=occ_fields(rec=True, issue="ISS-COST")),
        R("y1", "CLAIM", find="Its last page about costs.", fields=occ_fields()),
    ]
    ea = write_export(
        tmp_path / "a.json", [export_task(env.main, text, a, [("justified_by", "r1", "c1")])]
    )
    eb = write_export(tmp_path / "b.json", [export_task(env.main, text, b)])
    for who, path in (("ann-a", ea), ("ann-b", eb)):
        result = _cli("import", str(path), "--set", sid, "--pass", "1", "--annotator", who)
        assert result.exit_code == 0, result.output
    return env, sid


def _raw_bytes(env: AnnEnv, sid: str) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(ls_import.raw_dir(env.data_dir, sid).iterdir())}


def _decide(env: AnnEnv, sid: str, decisions: dict[str, str]) -> adj_mod.AdjudicationFile:
    adj = adj_mod.load_adjudication(env.data_dir, sid)
    assert adj is not None
    items = []
    for item in adj.items:
        for suffix, value in decisions.items():
            if item.item_id.endswith(suffix):
                item = item.model_copy(
                    update={"final_value": value, "reason": "Discussed.", "decided_by": "lead"}
                )
        items.append(item)
    adj = adj.model_copy(update={"items": items})
    adj_mod.write_adjudication(env.data_dir, adj)
    return adj


def test_ac13_raw_unchanged_final_from_adjudication(two_annotators: tuple[AnnEnv, str]) -> None:
    env, sid = two_annotators
    before = _raw_bytes(env, sid)
    result = _cli("agree1", sid, "--a", "ann-a", "--b", "ann-b")
    assert result.exit_code == 0, result.output
    adj = adj_mod.load_adjudication(env.data_dir, sid)
    assert adj is not None
    fields = sorted(i.field for i in adj.items)
    assert fields == ["base", "base", "evidence_status", "keep", "keep", "span"]
    assert adj_mod.page_path(env.data_dir, sid).is_file()

    result = _cli("adjudicate", sid)
    assert result.exit_code == 1  # undecided items
    assert ":span" in result.output

    _decide(
        env,
        sid,
        {
            ":span": "b",
            ":evidence_status": "EVIDENCE_INCLUDED",
            "keep:a:" + _only(adj, "a"): "keep",
            "keep:b:" + _only(adj, "b"): "drop",
        },
    )
    result = _cli("adjudicate", sid)
    assert result.exit_code == 0, result.output
    assert _raw_bytes(env, sid) == before

    raw_a = adj_mod.load_raw(env.data_dir, sid, "ann-a")
    raw_b = adj_mod.load_raw(env.data_dir, sid, "ann-b")
    final = {o.occurrence_id: o for o in adj_mod.load_adjudicated_occurrences(env.data_dir, sid)}
    claim_b = next(o for o in raw_b.occurrences if o.normalized_statement == "B's claim.")
    claim_a = next(o for o in raw_a.occurrences if o.normalized_statement == "A's claim.")
    rec_b = next(o for o in raw_b.occurrences if o.kind == "recommendation")
    rec_a = next(o for o in raw_a.occurrences if o.kind == "recommendation")
    assert len(final) == 3  # two matches and A's kept claim; B's extra claim dropped
    # Same span, so the claim's ID is shared; base A supplies the statement; the evidence
    # status comes from its adjudication record.
    c = final[claim_a.occurrence_id]
    assert c.normalized_statement == "A's claim." and c.evidence_status == "EVIDENCE_INCLUDED"
    assert c.annotator == "adjudicated"
    # The span decision chose B, so the recommendation takes B's span and ID.
    r = final[rec_b.occurrence_id]
    assert r.spans == rec_b.spans and rec_a.occurrence_id not in final
    # A's premise link follows the remapped IDs.
    links = [
        json.loads(line)
        for line in adj_mod.adjudicated_path(env.data_dir, sid, "premise_links")
        .read_text()
        .splitlines()
    ]
    assert [(x["recommendation_id"], x["claim_id"]) for x in links] == [
        (rec_b.occurrence_id, claim_a.occurrence_id)
    ]
    assert claim_b.occurrence_id == claim_a.occurrence_id
    summary = json.loads(adj_mod.summary_path(env.data_dir, sid).read_text())
    assert summary["kept"] == 1 and summary["dropped"] == 1
    assert summary["occurrences"] == 3


def _only(adj: adj_mod.AdjudicationFile, side: str) -> str:
    item = next(i for i in adj.items if i.item_id.startswith(f"keep:{side}:"))
    return str(item.value_a if side == "a" else item.value_b)


def test_indeterminate_marks_uncertain_and_is_listed(two_annotators: tuple[AnnEnv, str]) -> None:
    env, sid = two_annotators
    assert _cli("agree1", sid, "--a", "ann-a", "--b", "ann-b").exit_code == 0
    adj = adj_mod.load_adjudication(env.data_dir, sid)
    assert adj is not None
    _decide(
        env,
        sid,
        {
            ":span": "a",
            ":evidence_status": "INDETERMINATE",
            "keep:a:" + _only(adj, "a"): "drop",
            "keep:b:" + _only(adj, "b"): "drop",
        },
    )
    assert _cli("adjudicate", sid).exit_code == 0
    final = adj_mod.load_adjudicated_occurrences(env.data_dir, sid)
    claim = next(o for o in final if o.kind == "claim")
    assert claim.uncertain is True and claim.evidence_status == "NO_EVIDENCE_IDENTIFIED"
    summary = json.loads(adj_mod.summary_path(env.data_dir, sid).read_text())
    assert len(summary["indeterminate_items"]) == 1


def test_incomplete_adjudication_refused(two_annotators: tuple[AnnEnv, str]) -> None:
    env, sid = two_annotators
    assert _cli("agree1", sid, "--a", "ann-a", "--b", "ann-b").exit_code == 0
    adj = adj_mod.load_adjudication(env.data_dir, sid)
    assert adj is not None
    _decide(
        env,
        sid,
        {
            ":span": "c",  # not allowed
            ":evidence_status": "EVIDENCE_INCLUDED",
            "keep:a:" + _only(adj, "a"): "keep",
            "keep:b:" + _only(adj, "b"): "keep",
        },
    )
    result = _cli("adjudicate", sid)
    assert result.exit_code == 1 and "isn't allowed" in result.output
    assert not adj_mod.adjudicated_path(env.data_dir, sid, "occurrences").exists()


def test_agree1_keeps_decisions_and_locks_raw(two_annotators: tuple[AnnEnv, str]) -> None:
    env, sid = two_annotators
    assert _cli("agree1", sid, "--a", "ann-a", "--b", "ann-b").exit_code == 0
    _decide(env, sid, {":span": "b"})
    assert _cli("agree1", sid, "--a", "ann-a", "--b", "ann-b").exit_code == 0
    adj = adj_mod.load_adjudication(env.data_dir, sid)
    assert adj is not None
    assert next(i for i in adj.items if i.field == "span").final_value == "b"
    assert adjudication_path(env.data_dir, sid).is_file()
