"""Spec 006 T5: import of Label Studio exports (FR-3; AC-4, AC-5)."""

import json
from pathlib import Path
from typing import Any

import pytest
from fake_annotation import (
    ATT1,
    BODY,
    EVIDENCE_FIELDS,
    FISH,
    AnnEnv,
    R,
    export_task,
    occ_fields,
    utf16,
    write_export,
)
from typer.testing import CliRunner

from evidence_mapper.annotate import ls_import
from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.annotate.inputs import adjudication_path
from evidence_mapper.cli import app
from evidence_mapper.split.text import load_freeze

runner = CliRunner()


@pytest.fixture
def built(ann_env: AnnEnv) -> tuple[AnnEnv, str, str]:
    result = runner.invoke(
        app,
        [
            "annotate",
            "tasks",
            ann_env.split_id,
            ann_env.main,
            "--set",
            "t",
            "--issues",
            str(ann_env.issues_path),
        ],
    )
    assert result.exit_code == 0, result.output
    sid = f"{ann_env.freeze_id}.t"
    ls = json.loads(tasks_mod.task_file_path(ann_env.data_dir, sid, 1).read_text())
    return ann_env, sid, ls[0]["data"]["text"]


def _cross_span(text: str) -> tuple[int, int]:
    start = text.index("covers only one summer season.")
    return start, text.index("Page three says") + len("Page three says")


def _import(env: AnnEnv, sid: str, export: Path, annotator: str = "ann-a", *extra: str) -> Any:
    return runner.invoke(
        app,
        [
            "annotate",
            "import",
            str(export),
            "--set",
            sid,
            "--pass",
            "1",
            "--annotator",
            annotator,
            *extra,
        ],
    )


def _records(env: AnnEnv, sid: str, annotator: str = "ann-a") -> dict[str, list[dict[str, Any]]]:
    out = {}
    for kind in ls_import.RECORD_FILES:
        p = ls_import.raw_path(env.data_dir, sid, annotator, 1, kind)
        out[kind] = [json.loads(line) for line in p.read_text().splitlines()]
    return out


def _full_export(env: AnnEnv, text: str, tmp: Path) -> Path:
    regions = [
        R(
            "c1",
            "CLAIM",
            find="The proposed oxygen criteria are too strict",
            fields=occ_fields(
                scope_population_value="small utilities",
                scope_population_status=["explicit"],
                evidence="EVIDENCE_INCLUDED",
            ),
        ),
        R(
            "r1",
            "RECOMMENDATION",
            find="EPA should extend the compliance schedule by ten years",
            fields=occ_fields(
                rec=True,
                issue="ISS-COST",
                issue_secondary=["UNMAPPED"],
                uncertain=["uncertain"],
                notes="A note.",
            ),
        ),
        R("cue1", "CUE", find="because"),
        R("ev1", "EVIDENCE", span=_cross_span(text), fields=EVIDENCE_FIELDS),
        R("sc1", "SCOPE_SPAN", find="spawning reach"),
        R("rs1", "RESTATEMENT", find="Its last page about costs."),
    ]
    relations = [
        ("justified_by", "r1", "c1"),
        ("cue", "cue1", "c1"),
        ("evidence_for", "ev1", "c1"),
        ("scope:geography", "c1", "sc1"),  # drawn the other way: direction is ignored
        ("restates", "rs1", "r1"),
    ]
    return write_export(tmp / "a.json", [export_task(env.main, text, regions, relations)])


def test_full_export_builds_every_record_kind(
    built: tuple[AnnEnv, str, str], tmp_path: Path
) -> None:
    env, sid, text = built
    result = _import(env, sid, _full_export(env, text, tmp_path))
    assert result.exit_code == 0, result.output
    rec = _records(env, sid)
    occs = {o["kind"]: o for o in rec["occurrences"]}
    claim, recm = occs["claim"], occs["recommendation"]
    assert claim["scope"]["population"] == {
        "value": "small utilities",
        "status": "explicit",
        "span": None,
    }
    assert claim["scope"]["geography"]["span"][0]["doc_id"].endswith("_attachment_1")
    assert claim["scope"]["geography"]["status"] == "unknown"
    assert recm["action"] == {"value": "extend", "status": "explicit"}
    assert recm["issue_secondary"] == "UNMAPPED" and recm["uncertain"] is True
    assert len(recm["restatement_spans"]) == 1
    [ev] = rec["evidence_links"]
    assert ev["occurrence_id"] == claim["occurrence_id"]
    assert ev["included"] is True and ev["link_basis"] == "inferred"
    assert len(ev["locator"]) == 2 and ev["citation_text"] is None
    [pl] = rec["premise_links"]
    assert (pl["recommendation_id"], pl["claim_id"]) == (
        recm["occurrence_id"],
        claim["occurrence_id"],
    )
    assert pl["cue_span"][0]["doc_id"] == env.main
    manifest = ls_import.load_import_manifest(env.data_dir, sid)
    entry = manifest.imports["ann-a.pass1"]
    assert entry.counts["occurrences"] == 2
    assert entry.timing[0]["lead_time"] == 60.0


def test_ac4_cross_page_span_two_locators_exact_and_stable_id(
    built: tuple[AnnEnv, str, str], tmp_path: Path
) -> None:
    env, sid, text = built
    cross = R("x", "CLAIM", span=_cross_span(text), fields=occ_fields())
    export = write_export(tmp_path / "a.json", [export_task(env.main, text, [cross])])
    assert _import(env, sid, export).exit_code == 0
    [occ] = _records(env, sid)["occurrences"]
    assert [(loc["page"]) for loc in occ["spans"]] == [1, 3]
    pages = tasks_mod.page_texts(load_freeze(env.data_dir, env.freeze_id), env.main)
    first, second = occ["spans"]
    assert pages[(first["doc_id"], 1)][first["start"] : first["end"]] == (
        "covers only one summer season."
    )
    assert first["end"] == len(ATT1[0])
    assert pages[(second["doc_id"], 3)][second["start"] : second["end"]] == "Page three says"
    assert second["start"] == 0
    first_id = occ["occurrence_id"]
    assert _import(env, sid, export).exit_code == 0  # rerun: same records
    assert _records(env, sid)["occurrences"][0]["occurrence_id"] == first_id


def test_ac4_code_point_offsets(built: tuple[AnnEnv, str, str], tmp_path: Path) -> None:
    """AC-4: Label Studio 1.23.2 exports code-point offsets (setup check, T1b). A span after the
    non-BMP character imports at its Python offset; the same span in UTF-16 units is refused."""
    env, sid, text = built
    region = R("c", "CLAIM", find="for small utilities", fields=occ_fields())
    s, e = region.offsets(text)
    assert FISH in BODY and utf16(text, s) == s + 1  # UTF-16 would shift it by one
    export = write_export(tmp_path / "a.json", [export_task(env.main, text, [region])])
    assert _import(env, sid, export).exit_code == 0
    [occ] = _records(env, sid)["occurrences"]
    assert occ["spans"][0]["start"] == BODY.index("for small utilities")
    task = export_task(env.main, text, [region])
    for res in task["annotations"][0]["result"]:
        res["value"]["start"], res["value"]["end"] = utf16(text, s), utf16(text, e)
    wrong = write_export(tmp_path / "w.json", [task])
    result = _import(env, sid, wrong, "ann-b")
    assert result.exit_code == 1 and "region c" in result.output


def test_ac4_escaped_line_end_in_span_text(built: tuple[AnnEnv, str, str], tmp_path: Path) -> None:
    """AC-4: Label Studio 1.23.2 adds an escaped `\\n` to a span's text where the selection
    touches a line end (setup check, T1b). The offsets decide; any other text difference is
    refused."""
    env, sid, text = built
    region = R("c", "CLAIM", find="for small utilities", fields=occ_fields())

    def with_text(suffix: str) -> dict[str, Any]:
        task = export_task(env.main, text, [region])
        res = task["annotations"][0]["result"][0]
        res["value"]["text"] += suffix
        return task

    ok = write_export(tmp_path / "ok.json", [with_text("\\n")])
    assert _import(env, sid, ok).exit_code == 0
    bad = write_export(tmp_path / "bad.json", [with_text("x")])
    result = _import(env, sid, bad, "ann-b")
    assert result.exit_code == 1 and "span text differs" in result.output


def test_ac5_span_touching_header_refused(built: tuple[AnnEnv, str, str], tmp_path: Path) -> None:
    env, sid, text = built
    head = text.index("[Attachment 1, page 1]")
    bad = R("hdr", "CLAIM", span=(head + 1, head + 30), fields=occ_fields())
    good = R("ok", "CLAIM", find="Second attachment", fields=occ_fields())
    export = write_export(tmp_path / "a.json", [export_task(env.main, text, [good, bad])])
    result = _import(env, sid, export)
    assert result.exit_code == 1
    assert env.main in result.output and "region hdr" in result.output
    assert "header" in result.output
    assert not ls_import.raw_dir(env.data_dir, sid).exists()
    assert not ls_import.import_manifest_path(env.data_dir, sid).exists()


def test_ac5_task_text_hash_mismatch_refused(
    built: tuple[AnnEnv, str, str], tmp_path: Path
) -> None:
    env, sid, text = built
    changed = text.replace("summer", "winter")
    export = write_export(tmp_path / "a.json", [export_task(env.main, changed, [])])
    result = _import(env, sid, export)
    assert result.exit_code == 1
    assert env.main in result.output and "hash" in result.output
    assert not ls_import.raw_dir(env.data_dir, sid).exists()


@pytest.mark.parametrize(
    ("regions", "relations", "expect"),
    [
        ([R("e", "EVIDENCE", find="ammonia", fields=EVIDENCE_FIELDS)], [], "linked to nothing"),
        ([R("c", "CLAIM", find="ammonia", fields=occ_fields(action_value="x"))], [], "belong"),
        ([R("c", "CLAIM", find="ammonia", fields={"statement": "S"})], [], "primary issue"),
        ([R("c", "CLAIM", find="ammonia", fields=occ_fields(issue="NOPE"))], [], "NOPE"),
        (
            [
                R("c", "CLAIM", find="ammonia", fields=occ_fields()),
                R("d", "CLAIM", find="costs", nth=0, fields=occ_fields()),
            ],
            [("justified_by", "c", "d")],
            "joins CLAIM and CLAIM",
        ),
        (
            [R("c", "CLAIM", find="ammonia", fields=occ_fields(scope_condition_value="if"))],
            [],
            "no status",
        ),
    ],
)
def test_invalid_annotations_refused(
    built: tuple[AnnEnv, str, str],
    tmp_path: Path,
    regions: list[R],
    relations: list[tuple[str, str, str]],
    expect: str,
) -> None:
    env, sid, text = built
    export = write_export(tmp_path / "a.json", [export_task(env.main, text, regions, relations)])
    result = _import(env, sid, export)
    assert result.exit_code == 1
    assert expect in result.output
    assert not ls_import.raw_dir(env.data_dir, sid).exists()


def test_same_span_split_gets_statement_suffix(
    built: tuple[AnnEnv, str, str], tmp_path: Path
) -> None:
    env, sid, text = built
    regions = [
        R("a", "CLAIM", find="ammonia limits", fields=occ_fields(statement="One.")),
        R("b", "CLAIM", find="ammonia limits", fields=occ_fields(statement="Two.")),
    ]
    export = write_export(tmp_path / "a.json", [export_task(env.main, text, regions)])
    assert _import(env, sid, export).exit_code == 0
    ids = [o["occurrence_id"] for o in _records(env, sid)["occurrences"]]
    assert len(set(ids)) == 2 and all("-" in i for i in ids)


def test_one_submitted_annotation_required(built: tuple[AnnEnv, str, str], tmp_path: Path) -> None:
    env, sid, text = built
    export = write_export(tmp_path / "a.json", [export_task(env.main, text, [], cancelled=[False])])
    result = _import(env, sid, export)
    assert result.exit_code == 1 and "exactly 1" in result.output


def test_replace_before_adjudication_only(built: tuple[AnnEnv, str, str], tmp_path: Path) -> None:
    env, sid, text = built
    one = write_export(tmp_path / "1.json", [export_task(env.main, text, [])])
    two = write_export(
        tmp_path / "2.json",
        [export_task(env.main, text, [R("c", "CLAIM", find="ammonia", fields=occ_fields())])],
    )
    assert _import(env, sid, one).exit_code == 0
    result = _import(env, sid, two)
    assert result.exit_code == 1 and "--replace" in result.output
    assert _import(env, sid, two, "ann-a", "--replace").exit_code == 0
    adjudication_path(env.data_dir, sid).parent.mkdir(parents=True, exist_ok=True)
    adjudication_path(env.data_dir, sid).write_text("{}")
    result = _import(env, sid, one, "ann-a", "--replace")
    assert result.exit_code == 1 and "locked" in result.output


REAL_EXPORT = Path(__file__).parent / "fixtures" / "ls_1_23_2_export.json"


@pytest.mark.skipif(not REAL_EXPORT.exists(), reason="setup check (T1b) export not yet committed")
def test_real_ls_1_23_2_export_imports(ann_env: AnnEnv) -> None:
    result = runner.invoke(
        app,
        [
            "annotate",
            "tasks",
            ann_env.split_id,
            ann_env.main,
            "--set",
            "setupcheck",
            "--issues",
            str(ann_env.issues_path),
        ],
    )
    assert result.exit_code == 0
    sid = f"{ann_env.freeze_id}.setupcheck"
    result = _import(ann_env, sid, REAL_EXPORT, "setupcheck")
    assert result.exit_code == 0, result.output
    # What the setup check (T1b, 2026-12-04) export proves about Label Studio 1.23.2:
    rec = _records(ann_env, sid, "setupcheck")
    occ = {o["kind"]: o for o in rec["occurrences"]}
    assert set(occ) == {"claim", "recommendation"}
    claim, recommendation = occ["claim"], occ["recommendation"]
    # code-point offsets: the claim holds the non-BMP character and starts where Python says
    assert claim["spans"][0]["start"] == BODY.index("The proposed oxygen")
    assert claim["scope"]["geography"]["span"] is not None  # scope:geography relation
    assert recommendation["restatement_spans"]  # restates relation
    assert recommendation["action"]["status"] == "explicit"  # whenLabelValue fields exported
    [link] = rec["evidence_links"]
    assert link["occurrence_id"] == claim["occurrence_id"] and link["link_basis"] == "inferred"
    [premise] = rec["premise_links"]
    assert premise["recommendation_id"] == recommendation["occurrence_id"]
    assert premise["claim_id"] == claim["occurrence_id"] and premise["cue_span"] is not None
