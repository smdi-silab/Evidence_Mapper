"""Spec 006 T3: task building (FR-1; AC-1, AC-2, AC-3)."""

import json

import pytest
from fake_annotation import ATT1, ATT2, BODY, LONG_SECTIONS, AnnEnv
from typer.testing import CliRunner

from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.annotate.inputs import manifests_dir, work_dir
from evidence_mapper.cli import app
from evidence_mapper.split.text import load_freeze

runner = CliRunner()


def _run(env: AnnEnv, *ids: str, name: str = "t") -> object:
    return runner.invoke(
        app,
        ["annotate", "tasks", env.split_id, *ids, "--set", name, "--issues", str(env.issues_path)],
    )


def _built(env: AnnEnv, name: str = "t") -> tuple[tasks_mod.TaskManifest, dict[str, str]]:
    sid = f"{env.freeze_id}.{name}"
    manifest = tasks_mod.load_task_manifest(env.data_dir, sid)
    ls = json.loads(tasks_mod.task_file_path(env.data_dir, sid, 1).read_text())
    return manifest, {t["data"]["comment_id"]: t["data"]["text"] for t in ls}


def test_ac1_task_text_order_headers_and_offset_map(ann_env: AnnEnv) -> None:
    result = _run(ann_env, ann_env.main)
    assert result.exit_code == 0, result.output
    manifest, texts = _built(ann_env)
    text = texts[ann_env.main]
    rec = manifest.task(ann_env.main)
    assert rec.text_sha256 == tasks_mod.sha256_text(text)

    # Order and headers: body, attachment 1 pages 1 and 3 (page 2 has no text), attachment 2.
    headers = [line for line in text.split("\n") if line.startswith("[")]
    assert headers == [
        "[Comment body]",
        "[Attachment 1, page 1]",
        "[Attachment 1, page 3]",
        "[Attachment 2, page 1]",
        "[Attachment 2, page 2]",
    ]
    assert [(s.page) for s in rec.segments] == [1, 1, 3, 1, 2]
    assert all("page 2" not in h for h in headers[1:3])

    # Every character outside the headers maps to the right page character.
    freeze = load_freeze(ann_env.data_dir, ann_env.freeze_id)
    pages = tasks_mod.page_texts(freeze, ann_env.main)
    covered: set[int] = set()
    for seg in rec.segments:
        page = pages[(seg.doc_id, seg.page)]
        assert seg.length == len(page)
        for k in range(seg.length):
            assert text[seg.task_start + k] == page[k]
        covered.update(range(seg.task_start, seg.task_end))
    outside = "".join(c for i, c in enumerate(text) if i not in covered)
    assert outside == "".join(("\n\n" if i else "") + h + "\n" for i, h in enumerate(headers))
    assert pages[(ann_env.main, 1)] == BODY
    assert ATT1[0] in text and ATT1[2] in text and ATT2[1] in text
    assert rec.page_chars == sum(s.length for s in rec.segments)


@pytest.mark.parametrize("which", ["holdout", "member", "unknown"])
def test_ac2_refuses_holdout_nonrepresentative_unknown(ann_env: AnnEnv, which: str) -> None:
    bad = {
        "holdout": ann_env.holdout,
        "member": ann_env.member,
        "unknown": "EPA-HQ-OW-2099-0010-9999",
    }[which]
    result = _run(ann_env, ann_env.main, bad)
    assert result.exit_code == 2
    assert bad in result.output
    sid = f"{ann_env.freeze_id}.t"
    assert not manifests_dir(ann_env.data_dir, sid).exists()
    assert not work_dir(ann_env.data_dir, sid).exists()


def test_ac3_long_attachment_only_registered_pages(ann_env: AnnEnv) -> None:
    assert _run(ann_env, ann_env.long).exit_code == 0
    manifest, _ = _built(ann_env)
    pages = [s.page for s in manifest.task(ann_env.long).segments if s.doc_id != ann_env.long]
    assert pages == [p for lo, hi in LONG_SECTIONS for p in range(lo, hi + 1)]


def test_rerun_is_byte_identical_and_changed_inputs_refused(ann_env: AnnEnv) -> None:
    assert _run(ann_env, ann_env.main).exit_code == 0
    path = tasks_mod.manifest_path(ann_env.data_dir, f"{ann_env.freeze_id}.t")
    first = path.read_bytes()
    assert _run(ann_env, ann_env.main).exit_code == 0
    assert path.read_bytes() == first
    result = _run(ann_env, ann_env.main, ann_env.rep)
    assert result.exit_code == 1
    assert "already exists" in result.output
