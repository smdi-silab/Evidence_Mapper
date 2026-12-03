"""Spec 006 T8: groups, pairs and the pass 3 import (FR-6, FR-7; AC-9, AC-10)."""

import json
from itertools import combinations
from pathlib import Path
from typing import Any

import pytest
from fake_annotation import AnnEnv, R, export_task, occ_fields, write_export
from typer.testing import CliRunner

from evidence_mapper.annotate import groups as groups_mod
from evidence_mapper.annotate import ls_import
from evidence_mapper.annotate import pairs as pairs_mod
from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.cli import app

runner = CliRunner()

# (region ID, label, text to find, issue)
OCCURRENCES = [
    ("c1", "CLAIM", "The proposed oxygen criteria are too strict", "ISS-CRIT"),
    ("c2", "CLAIM", "Page three says sturgeon need more oxygen", "ISS-CRIT"),
    ("c3", "CLAIM", "Its last page about costs.", "ISS-COST"),
    ("c4", "CLAIM", "covers only one summer season", "ISS-COST"),
    ("r1", "RECOMMENDATION", "EPA should extend the compliance schedule by ten years", "ISS-COST"),
    ("r2", "RECOMMENDATION", "ammonia limits", "ISS-CRIT"),
]


def cli(*args: str) -> Any:
    return runner.invoke(app, ["annotate", *args])


def adjudicated(env: AnnEnv, tmp: Path) -> str:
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
                issue=issue, rec=label == "RECOMMENDATION", statement=f"Statement {rid}."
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


@pytest.fixture
def grouped(ann_env: AnnEnv, tmp_path: Path) -> tuple[AnnEnv, str]:
    sid = adjudicated(ann_env, tmp_path)
    result = cli("groups", sid, "--proposer", "ann-a")
    assert result.exit_code == 0, result.output
    return ann_env, sid


def _edit(env: AnnEnv, sid: str, change: str) -> None:
    gf = groups_mod.load_groups(env.data_dir, sid)
    assert gf is not None
    groups = list(gf.groups)
    if change == "mix_kind":
        claim = next(g for g in groups if g.issue == "ISS-CRIT" and g.kind == "claim")
        rec = next(g for g in groups if g.issue == "ISS-CRIT" and g.kind == "recommendation")
        groups.remove(rec)
        groups[groups.index(claim)] = claim.model_copy(
            update={"members": claim.members + rec.members}
        )
    elif change == "mix_issue":
        crit = next(g for g in groups if g.issue == "ISS-CRIT" and g.kind == "claim")
        cost = next(g for g in groups if g.issue == "ISS-COST" and g.kind == "claim")
        groups.remove(cost)
        groups[groups.index(crit)] = crit.model_copy(
            update={"members": crit.members + cost.members}
        )
    elif change == "missing":
        groups.pop()
    groups_mod.write_groups(env.data_dir, gf.model_copy(update={"groups": groups}))


@pytest.mark.parametrize(
    ("change", "expect"),
    [
        ("mix_kind", "mixes kinds"),
        ("mix_issue", "mixes primary issues"),
        ("missing", "in no group"),
        ("unreviewed", "isn't reviewed"),
    ],
)
def test_ac9_groups_rejected(grouped: tuple[AnnEnv, str], change: str, expect: str) -> None:
    env, sid = grouped
    if change != "unreviewed":
        _edit(env, sid, change)
    result = cli("pairs", sid, "--seed", "5")
    assert result.exit_code == 1
    assert expect in result.output
    assert not pairs_mod.pairs_path(env.data_dir, sid).exists()


def test_signoff_needs_another_person_and_edits_void_it(grouped: tuple[AnnEnv, str]) -> None:
    env, sid = grouped
    assert cli("groups-signoff", sid, "--reviewer", "ann-a").exit_code == 1
    assert cli("groups-signoff", sid, "--reviewer", "ann-b").exit_code == 0
    gf = groups_mod.load_groups(env.data_dir, sid)
    assert gf is not None and groups_mod.is_reviewed(gf)
    # Merge the two ISS-CRIT claims: valid, but the sign-off no longer holds.
    crit = [g for g in gf.groups if g.issue == "ISS-CRIT" and g.kind == "claim"]
    merged = crit[0].model_copy(update={"members": crit[0].members + crit[1].members})
    groups = [g for g in gf.groups if g not in crit] + [merged]
    groups_mod.write_groups(env.data_dir, gf.model_copy(update={"groups": groups}))
    result = cli("groups", sid)
    assert result.exit_code == 0 and "cleared" in result.output
    assert cli("pairs", sid, "--seed", "5").exit_code == 1


def test_ac10_deterministic_same_kind_unique_complete(grouped: tuple[AnnEnv, str]) -> None:
    env, sid = grouped
    assert cli("groups-signoff", sid, "--reviewer", "ann-b").exit_code == 0
    result = cli("pairs", sid, "--seed", "5", "--cross-issue", "3")
    assert result.exit_code == 0, result.output
    path = pairs_mod.pairs_path(env.data_dir, sid)
    first = path.read_bytes()
    path.unlink()
    assert cli("pairs", sid, "--seed", "5", "--cross-issue", "3").exit_code == 0
    assert path.read_bytes() == first

    pf = pairs_mod.load_pairs(env.data_dir, sid)
    gf = groups_mod.load_groups(env.data_dir, sid)
    assert gf is not None
    kind = {g.group_id: g.kind for g in gf.groups}
    issue = {g.group_id: g.issue for g in gf.groups}
    assert all(kind[p.a] == kind[p.b] == p.kind for p in pf.pairs)
    unordered = [frozenset((p.a, p.b)) for p in pf.pairs]
    assert len(unordered) == len(set(unordered))
    assert all(p.a < p.b for p in pf.pairs)
    expected_within = {
        frozenset((x.group_id, y.group_id))
        for x, y in combinations(gf.groups, 2)
        if x.kind == y.kind and x.issue == y.issue
    }
    within = {frozenset((p.a, p.b)) for p in pf.pairs if p.pair_source == "within_issue"}
    assert within == expected_within and len(within) == 2
    cross = [p for p in pf.pairs if p.pair_source == "random_cross_issue"]
    assert len(cross) == 3 and pf.cross_issue_available == 5
    assert all(issue[p.a] != issue[p.b] for p in cross)
    assert sorted(p.order for p in pf.pairs) == list(range(len(pf.pairs)))
    # Another seed gives another order or sample.
    path.unlink()
    assert cli("pairs", sid, "--seed", "6", "--cross-issue", "3").exit_code == 0
    assert path.read_bytes() != first


def pass3_export(env: AnnEnv, sid: str, labels: dict[int, dict[str, Any]], lead: float) -> list:
    tasks = json.loads(tasks_mod.task_file_path(env.data_dir, sid, 3).read_text())
    out = []
    for i, t in enumerate(tasks):
        fields = labels.get(i, {"label": ["UNRELATED"]})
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


def test_pass3_import(grouped: tuple[AnnEnv, str], tmp_path: Path) -> None:
    env, sid = grouped
    assert cli("groups-signoff", sid, "--reviewer", "ann-b").exit_code == 0
    assert cli("pairs", sid, "--seed", "5", "--cross-issue", "3").exit_code == 0
    labels = {
        0: {"label": ["DIRECT_CONFLICT"], "dimension": ["value"], "notes": "A note."},
        1: {
            "label": ["INDETERMINATE"],
            "indeterminate_reason": ["ambiguous_term"],
            "uncertain": ["uncertain"],
        },
    }
    path = write_export(tmp_path / "p3.json", pass3_export(env, sid, labels, 30.0))
    result = cli("import", str(path), "--set", sid, "--pass", "3", "--annotator", "ann-a")
    assert result.exit_code == 0, result.output
    recs = [
        json.loads(line)
        for line in ls_import.raw_path(env.data_dir, sid, "ann-a", 3, "pair_labels")
        .read_text()
        .splitlines()
    ]
    assert len(recs) == 5
    assert {r["label"] for r in recs} >= {"DIRECT_CONFLICT", "INDETERMINATE", "UNRELATED"}
    entry = ls_import.load_import_manifest(env.data_dir, sid).imports["ann-a.pass3"]
    assert entry.counts["pairs"] == 5 and entry.timing[0]["lead_time"] == 30.0

    bad = write_export(
        tmp_path / "bad.json", pass3_export(env, sid, {0: {"label": ["INDETERMINATE"]}}, 30.0)
    )
    result = cli("import", str(bad), "--set", sid, "--pass", "3", "--annotator", "ann-b")
    assert result.exit_code == 1 and "invalid label" in result.output
