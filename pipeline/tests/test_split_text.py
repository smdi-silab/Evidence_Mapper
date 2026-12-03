"""Tests for clustering text and exact groups (spec 005: FR-1, FR-2; AC-1)."""

from pathlib import Path

import pytest
from fake_api import pdf_bytes
from fake_docket import FakeComment
from fake_freeze import build_freeze

from evidence_mapper.split.text import (
    SplitInputError,
    clustering_texts,
    exact_groups,
    load_freeze,
    sha256_text,
)

SEE_ATTACHED = "See attached file(s)"
# Pages need at least 20 non-whitespace characters to count as text (spec 004).
P1 = "First file, page one, about dissolved oxygen."
P3 = "First file, page three, about spawning seasons."
P4 = "Second file, its only page, about costs."


def test_ac1_same_body_different_attachments_are_different_exact_groups(tmp_path: Path) -> None:
    """AC-1: identical bodies with different attachment files are not one exact group."""
    cs = [
        FakeComment(10, body=SEE_ATTACHED, attachments=["pdf"]),
        FakeComment(11, body=SEE_ATTACHED, attachments=["pdf"]),
        FakeComment(12, body=SEE_ATTACHED, attachments=["pdf"]),
    ]
    files = {
        cs[0].file_name(1): pdf_bytes(["Nutrient criteria need more monitoring stations."]),
        cs[1].file_name(1): pdf_bytes(["The compliance schedule is too short for utilities."]),
        # 12 has the same text as 10 but a different file (an extra blank page): different hash.
        cs[2].file_name(1): pdf_bytes(["Nutrient criteria need more monitoring stations.", None]),
    }
    data_dir, freeze_id = build_freeze(tmp_path, cs, files)
    texts = clustering_texts(load_freeze(data_dir, freeze_id))

    assert texts[cs[0].id].text_sha256 == texts[cs[2].id].text_sha256
    assert texts[cs[0].id].attachment_keys != texts[cs[2].id].attachment_keys
    groups = exact_groups(texts)
    assert [cs[0].id] in groups and [cs[1].id] in groups and [cs[2].id] in groups


def test_identical_body_and_files_form_one_exact_group(tmp_path: Path) -> None:
    cs = [FakeComment(n, body="Please protect the river's aquatic life.") for n in (20, 21, 22)]
    cs.append(FakeComment(23, body="A different comment altogether."))
    data_dir, freeze_id = build_freeze(tmp_path, cs)
    groups = exact_groups(clustering_texts(load_freeze(data_dir, freeze_id)))
    assert [cs[0].id, cs[1].id, cs[2].id] in groups
    assert [cs[3].id] in groups


def test_clustering_text_is_body_then_attachment_pages_in_order(tmp_path: Path) -> None:
    c = FakeComment(30, body="Body text.", attachments=["pdf", "pdf"])
    files = {
        c.file_name(1): pdf_bytes([P1, None, P3]),
        c.file_name(2): pdf_bytes([P4]),
    }
    data_dir, freeze_id = build_freeze(tmp_path, [c], files)
    ct = clustering_texts(load_freeze(data_dir, freeze_id))[c.id]
    assert ct.text == f"Body text. {P1} {P3} {P4}"
    assert ct.text_sha256 == sha256_text(ct.text)
    assert ct.has_attachment_text


def test_missing_attachment_file_keeps_comment_out_of_exact_groups(tmp_path: Path) -> None:
    cs = [FakeComment(n, body=SEE_ATTACHED, attachments=["pdf"]) for n in (40, 41)]
    data_dir, freeze_id = build_freeze(tmp_path, cs)  # no files downloaded
    texts = clustering_texts(load_freeze(data_dir, freeze_id))
    assert all(k.startswith("missing:") for k in texts[cs[0].id].attachment_keys)
    assert not texts[cs[0].id].has_attachment_text
    assert exact_groups(texts) == [[cs[0].id], [cs[1].id]]


def test_missing_freeze_raises(tmp_path: Path) -> None:
    with pytest.raises(SplitInputError):
        load_freeze(tmp_path, "EPA-HQ-OW-2099-0010.v9")
