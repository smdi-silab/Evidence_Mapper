"""Spec 008 T8 and T9: blind pass 3 tasks and the agents' label import (FR-5, FR-6, AC-6,
AC-7). Made-up text."""

import json
from pathlib import Path

import pytest

from evidence_mapper.annotate import pass3_holdout as p3
from evidence_mapper.annotate.groups import Group
from evidence_mapper.annotate.inputs import AnnotateError, RubricInfo
from evidence_mapper.annotate.models import Kind, Occurrence
from evidence_mapper.annotate.pool import PoolFile, PoolPair, Stratum

PAGE = "Sentinel text: criteria are too strict. EPA should finalize now."
PAGES = {("c1", 1): PAGE, ("c2", 1): PAGE}
SCOPE = {
    f: {"status": "unknown"}
    for f in ("population", "timeframe", "geography", "measurement_basis", "condition", "modality")
}


def _occ(oid: str, comment: str, start: int, end: int) -> Occurrence:
    return Occurrence.model_validate(
        {
            "occurrence_id": oid,
            "comment_id": comment,
            "annotator": "claude-draft",
            "kind": "claim",
            "spans": [{"doc_id": comment, "page": 1, "start": start, "end": end}],
            "normalized_statement": f"statement {oid}",
            "scope": {**SCOPE, "population": {"status": "explicit", "value": "small towns"}},
            "issue_primary": "I1",
            "evidence_status": "NO_EVIDENCE_IDENTIFIED",
            "rubric_version": "v1.1",
        }
    )


OCC = {
    "o1": _occ("o1", "c1", 15, 38),
    "o2": _occ("o2", "c2", 15, 38),
    "o3": _occ("o3", "c2", 40, 64),
}
GROUPS = {
    "grp_a": Group(group_id="grp_a", issue="I1", kind=Kind.claim, members=["o1"]),
    "grp_b": Group(group_id="grp_b", issue="I1", kind=Kind.claim, members=["o2"]),
    "grp_c": Group(group_id="grp_c", issue="I2", kind=Kind.claim, members=["o3"]),
}


def _pool() -> PoolFile:
    pairs = [
        PoolPair(pair_id="pair_ab", a="grp_a", b="grp_b", kind=Kind.claim, stratum="S1"),
        PoolPair(
            pair_id="pair_ac", a="grp_a", b="grp_c", kind=Kind.claim, stratum="S3", sub="rank1-5"
        ),
        PoolPair(pair_id="pair_bc", a="grp_b", b="grp_c", kind=Kind.claim, stratum="S5"),
    ]
    return PoolFile(
        set_id="x.holdout",
        seed=1,
        comments=2,
        groups_sha256="g",
        step7_sha256="s",
        caps={},
        same_comment_dropped=0,
        variants={},
        strata={"S1": Stratum(pool=1, drawn=1)},
        pairs=pairs,
    )


def test_ac6_tasks_hold_no_source_fields() -> None:
    pool = _pool()
    tasks, keymap = p3.build_tasks(pool.pairs, GROUPS, OCC, PAGES, "1:first")
    assert len(tasks) == 3 and set(keymap.values()) == {"pair_ab", "pair_ac", "pair_bc"}
    text = json.dumps(tasks)
    forbidden = ["pair_", "grp_", "S1", "S3", "S5", "rank1-5", "stratum", "variant", "rank"]
    assert all(f not in text for f in forbidden)
    for t in tasks:
        assert set(t) == {"task_id", "kind", "A", "B"}
        assert t["task_id"].startswith("t-") and len(t["task_id"]) == 10
    member = tasks[0]["A"]["members"][0]
    assert member["quote"] in PAGE and member["scope"] == {"population": "small towns"}
    again, keymap2 = p3.build_tasks(pool.pairs, GROUPS, OCC, PAGES, "1:first")
    assert again == tasks and keymap2 == keymap  # the seed fixes order and IDs


def _labels(tmp: Path, entries: list[dict]) -> Path:
    path = tmp / "labels.json"
    path.write_text(json.dumps(entries))
    return path


RUBRIC = RubricInfo(version="v1.1", sha256="r")


def _ok(tid: str, label: str = "RELATED_COMPATIBLE", **kw: object) -> dict:
    return {
        "task_id": tid,
        "label": label,
        "subtype": None,
        "dimension": None,
        "indeterminate_reason": None,
        "uncertain": False,
        "notes": None,
        **kw,
    }


def test_ac7_import_valid_labels(tmp_path: Path) -> None:
    pool = _pool()
    _, keymap = p3.build_tasks(pool.pairs, GROUPS, OCC, PAGES, "1:first")
    tids = list(keymap)
    entries = [_ok(tids[0], "DIRECT_CONFLICT", dimension="polarity"), _ok(tids[1]), _ok(tids[2])]
    records = p3.parse_labels([_labels(tmp_path, entries)], keymap, pool, "claude-draft", RUBRIC)
    by_pair = {r.pair_id: r for r in records}
    assert by_pair[keymap[tids[0]]].label.value == "DIRECT_CONFLICT"
    assert all(r.annotator == "claude-draft" and r.pair_source.value == "pooled" for r in records)


@pytest.mark.parametrize(
    "mutate, problem",
    [
        (lambda e: e[:2], "not labeled"),
        (lambda e: [*e, dict(e[0])], "labeled 2 times"),
        (lambda e: [*e, _ok("t-00000000")], "unknown task"),
        (lambda e: [_ok(e[0]["task_id"], "INDETERMINATE"), *e[1:]], "invalid label"),
        (lambda e: [_ok(e[0]["task_id"], "UNRELATED", dimension="value"), *e[1:]], "invalid label"),
        (lambda e: [{**e[0], "stratum": "S1"}, *e[1:]], "unexpected fields"),
    ],
)
def test_ac7_import_refuses_missing_unknown_invalid(tmp_path: Path, mutate, problem: str) -> None:  # noqa: ANN001
    pool = _pool()
    _, keymap = p3.build_tasks(pool.pairs, GROUPS, OCC, PAGES, "1:first")
    entries = [_ok(t) for t in keymap]
    with pytest.raises(AnnotateError, match=problem):
        p3.parse_labels([_labels(tmp_path, mutate(entries))], keymap, pool, "claude-draft", RUBRIC)


def test_second_sample_is_seeded() -> None:
    pool = _pool()
    a, b = p3.second_sample(pool, 5, n=2), p3.second_sample(pool, 5, n=2)
    assert a == b and len(a) == 2
