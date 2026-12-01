"""Tests for the freeze (spec 004: FR-3 to FR-8a; AC-1, AC-2, AC-3, AC-6, AC-6a, AC-7)."""

import hashlib
import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fake_api import PDF_SENTINEL, pdf_bytes
from fake_docket import (
    AUTHOR_SENTINEL,
    BODY_SENTINEL,
    DOCKET,
    TITLE_SENTINEL,
    FakeComment,
    build_source,
)

from evidence_mapper.acquisition.freeze import (
    FreezeResult,
    PostedCount,
    Selection,
    freeze_record,
    next_version,
    resolve_posted_count,
)
from evidence_mapper.acquisition.sources.csv_export import CsvExportAdapter

NOW = datetime(2099, 5, 1, tzinfo=UTC)
TEXT_PAGE = f"{PDF_SENTINEL} The proposed nutrient criteria lack monitoring data."


def standard(tmp_path: Path) -> tuple[Path, list[FakeComment]]:
    """Comment 3: a PDF with a text page and a scanned page, plus a TXT and a DOCX.
    Comment 4: body only. Comment 5: a campaign of 57. Comment 6: one PDF, not downloaded."""
    cs = [
        FakeComment(3, attachments=["pdf", "txt", "docx"]),
        FakeComment(4),
        FakeComment(5, duplicate_comments=57, subtype="Mass Mail Campaign"),
        FakeComment(6, attachments=["pdf"]),
    ]
    files = {
        cs[0].file_name(1): pdf_bytes([TEXT_PAGE, None]),
        cs[0].file_name(2): f"{PDF_SENTINEL} plain text attachment".encode(),
        cs[0].file_name(3): b"PK\x03\x04 fake docx",
    }
    return build_source(tmp_path / "src", cs, files), cs


def run_freeze(
    root: Path, data_dir: Path, posted: int | None = 4, selection: Selection | None = None
) -> FreezeResult:
    record = CsvExportAdapter(root, DOCKET).read()
    count = PostedCount(value=posted, source="option") if posted is not None else PostedCount()
    return freeze_record(
        record, data_dir, posted=count, selection=selection, now=NOW, commit="abc123"
    )


def manifest(result: FreezeResult) -> list[dict]:
    return [json.loads(line) for line in result.manifest.read_text(encoding="utf-8").splitlines()]


def by_kind(rows: list[dict], kind: str) -> list[dict]:
    return [r for r in rows if r["kind"] == kind]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_ac1_freeze_holds_files_as_received_with_matching_hashes(tmp_path: Path) -> None:
    """AC-1: raw holds the CSV and attachments byte for byte; every hash matches."""
    root, cs = standard(tmp_path)
    data = tmp_path / "data"
    result = run_freeze(root, data)
    assert result.freeze_id == f"{DOCKET}.v1"
    assert result.raw_dir == data / "raw" / f"{DOCKET}.v1"
    rows = manifest(result)
    (src,) = by_kind(rows, "source_file")
    frozen_csv = result.raw_dir / src["file"]
    assert frozen_csv.read_bytes() == (root / "abc-123.csv").read_bytes()
    assert src["sha256"] == sha(frozen_csv)
    attachments = {r["attachment_id"]: r for r in by_kind(rows, "attachment")}
    assert len(attachments) == 4
    for row in attachments.values():
        if row["sha256"]:
            frozen = result.raw_dir / "files" / row["file"]
            assert row["sha256"] == sha(frozen)
            assert frozen.read_bytes() == (root / "attachments" / row["file"]).read_bytes()
            assert frozen.stat().st_mode & 0o222 == 0  # read-only
    assert len(by_kind(rows, "comment")) == 4
    assert len(by_kind(rows, "document")) == 2
    header = rows[0]
    assert header["kind"] == "header"
    assert header["posted"] == {"value": 4, "source": "option", "shortlist_run": None}
    assert header["git_commit"] == "abc123"
    assert header["normalization"] == "v1"


def test_ac1_extracted_items_and_pages(tmp_path: Path) -> None:
    root, cs = standard(tmp_path)
    result = run_freeze(root, tmp_path / "data")
    pages = [
        json.loads(line)
        for line in (result.extracted_dir / "pages.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    keys = [(p["item_id"], p["page"], p["source"]) for p in pages]
    assert (cs[0].id, 1, "comment_body") in keys
    assert (f"{cs[0].id}_attachment_1", 1, "attachment") in keys
    assert (f"{cs[0].id}_attachment_2", 1, "attachment") in keys
    assert len([k for k in keys if k[2] == "comment_body"]) == 4
    items = (result.extracted_dir / "items.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(items) == 6
    first = json.loads(next(i for i in items if cs[0].id in i))
    assert first["attachments"][0]["file"] == cs[0].file_name(1)


def test_ac2_reimport_writes_v2_and_leaves_v1_unchanged(tmp_path: Path) -> None:
    """AC-2: a second import gets .v2; every byte of .v1 is unchanged."""
    root, _ = standard(tmp_path)
    data = tmp_path / "data"
    first = run_freeze(root, data)

    def snapshot() -> dict[str, str]:
        out = {}
        for base in (first.raw_dir, first.extracted_dir):
            for f in sorted(base.rglob("*")):
                if f.is_file():
                    out[str(f)] = sha(f)
        out[str(first.manifest)] = sha(first.manifest)
        return out

    before = snapshot()
    second = run_freeze(root, data)
    assert second.freeze_id == f"{DOCKET}.v2"
    assert snapshot() == before
    assert next_version(data, DOCKET) == 3


def test_version_never_reuses_a_published_number(tmp_path: Path) -> None:
    root, _ = standard(tmp_path)
    data = tmp_path / "data"
    first = run_freeze(root, data)
    for f in first.raw_dir.rglob("*"):
        if f.is_file():
            f.chmod(0o644)
    import shutil

    shutil.rmtree(first.raw_dir)
    assert run_freeze(root, data).freeze_id == f"{DOCKET}.v2"


def test_ac3_completeness_lists_missing_comments_and_attachments(tmp_path: Path) -> None:
    """AC-3: posted count above the comments present, and a referenced file absent."""
    root, cs = standard(tmp_path)
    result = run_freeze(root, tmp_path / "data", posted=10)
    c = result.completeness
    assert c.complete is False
    assert c.attachments_missing == [f"{cs[3].id}_attachment_1"]
    assert "1 referenced attachment(s) have no file" in c.reasons
    assert "4 comments in the source, 10 posted" in c.reasons
    report = result.report.read_text(encoding="utf-8")
    assert "**Incomplete:**" in report
    assert f"`{cs[3].id}_attachment_1`" in report
    assert "| Posted comments | 10 (from option) |" in report


def test_complete_when_everything_matches(tmp_path: Path) -> None:
    cs = [FakeComment(3, attachments=["pdf"])]
    root = build_source(tmp_path / "src", cs, {cs[0].file_name(1): pdf_bytes([TEXT_PAGE])})
    result = run_freeze(root, tmp_path / "data", posted=1)
    assert result.completeness.complete is True
    assert "**Complete.**" in result.report.read_text(encoding="utf-8")


def test_campaign_counts_reported(tmp_path: Path) -> None:
    root, _ = standard(tmp_path)
    c = run_freeze(root, tmp_path / "data").completeness
    assert c.duplicate_comments_total == 1 + 1 + 57 + 1
    assert c.comments_with_duplicates == 1


def test_ac4_scanned_page_listed_in_manifest(tmp_path: Path) -> None:
    root, cs = standard(tmp_path)
    rows = manifest(run_freeze(root, tmp_path / "data"))
    pdf = next(r for r in by_kind(rows, "attachment") if r["attachment_id"].endswith("_1"))
    assert pdf["attachment_id"] == f"{cs[0].id}_attachment_1"
    assert (pdf["status"], pdf["pages_total"], pdf["pages_with_text"]) == ("extracted", 2, 1)
    assert pdf["excluded_pages"] == [2]


def test_ac6_symlink_outside_and_corrupt_pdf_excluded(tmp_path: Path) -> None:
    """AC-6: a symlinked file and a corrupt PDF are excluded with reasons; the import completes
    and nothing outside the source folder is read."""
    cs = [FakeComment(3, attachments=["pdf"]), FakeComment(4, attachments=["pdf"])]
    root = build_source(tmp_path / "src", cs, {cs[1].file_name(1): b"%PDF-1.7 garbage"})
    secret = tmp_path / "secret.pdf"
    secret.write_bytes(pdf_bytes(["SECRET OUTSIDE TEXT that must never be read or copied"]))
    (root / "attachments" / cs[0].file_name(1)).symlink_to(secret)
    result = run_freeze(root, tmp_path / "data", posted=2)
    rows = {r["attachment_id"]: r for r in by_kind(manifest(result), "attachment")}
    assert (
        rows[f"{cs[0].id}_attachment_1"]["status"],
        rows[f"{cs[0].id}_attachment_1"]["reason"],
    ) == (
        "excluded",
        "symlink",
    )
    assert rows[f"{cs[1].id}_attachment_1"]["reason"] == "unreadable"
    assert not (result.raw_dir / "files" / cs[0].file_name(1)).exists()
    pages = (result.extracted_dir / "pages.jsonl").read_text(encoding="utf-8")
    assert "SECRET OUTSIDE" not in pages
    assert result.completeness.unsafe_files == [cs[0].file_name(1)]


def test_ac6a_txt_extracted_docx_excluded_with_format(tmp_path: Path) -> None:
    """AC-6a: TXT is extracted; DOCX is frozen and listed as excluded with its format."""
    root, cs = standard(tmp_path)
    result = run_freeze(root, tmp_path / "data")
    rows = {r["attachment_id"]: r for r in by_kind(manifest(result), "attachment")}
    txt = rows[f"{cs[0].id}_attachment_2"]
    docx = rows[f"{cs[0].id}_attachment_3"]
    assert (txt["status"], txt["encoding"]) == ("extracted", "utf-8-sig")
    assert (docx["status"], docx["reason"]) == ("excluded", "format_not_extracted:docx")
    assert (result.raw_dir / "files" / docx["file"]).exists()
    assert result.completeness.attachments_excluded == {"format_not_extracted:docx": 1}


def test_selection_is_labeled(tmp_path: Path) -> None:
    root, cs = standard(tmp_path)
    selection = Selection(comment_ids=[cs[0].id, cs[1].id, "EPA-HQ-OW-2099-0010-9999"],
                          note="test selection")  # fmt: skip
    result = run_freeze(root, tmp_path / "data", posted=4, selection=selection)
    header = manifest(result)[0]
    assert header["selection"]["is_selection"] is True
    assert header["selection"]["comment_count"] == 2
    assert len(by_kind(manifest(result), "comment")) == 2
    c = result.completeness
    assert c.selection_ids_not_found == ["EPA-HQ-OW-2099-0010-9999"]
    assert "4 comments in the source" not in " ".join(c.reasons)  # a selection isn't short
    report = result.report.read_text(encoding="utf-8")
    assert "| Comments in this freeze | 2 (selection) |" in report
    assert "Selection of 2 comments of 4 posted: test selection" in report


def test_unknown_posted_count_is_noted(tmp_path: Path) -> None:
    cs = [FakeComment(3)]
    root = build_source(tmp_path / "src", cs)
    result = run_freeze(root, tmp_path / "data", posted=None)
    assert result.completeness.complete is True
    assert "Posted comment count unknown" in result.report.read_text(encoding="utf-8")


def test_posted_count_precedence(tmp_path: Path) -> None:
    data = tmp_path / "data"
    assert resolve_posted_count(12, data, DOCKET) == PostedCount(value=12, source="option")
    assert resolve_posted_count(None, data, DOCKET) == PostedCount()
    run = data / "manifests" / "shortlist" / "shortlist-20990101T000000Z"
    run.mkdir(parents=True)
    from evidence_mapper.acquisition.shortlist import ShortlistOptions

    (run / "run.json").write_text(
        json.dumps({"stopped_early": False, "options": ShortlistOptions().model_dump(mode="json")})
    )
    (run / "shortlist.jsonl").write_text(
        json.dumps({"docket_id": DOCKET, "posted_comment_count": 321}) + "\n"
    )
    assert resolve_posted_count(None, data, DOCKET) == PostedCount(
        value=321, source="shortlist", shortlist_run=run.name
    )
    assert resolve_posted_count(5, data, DOCKET).source == "option"


def test_too_large_file_is_not_copied(tmp_path: Path) -> None:
    cs = [FakeComment(3, attachments=["pdf"])]
    root = build_source(tmp_path / "src", cs, {cs[0].file_name(1): pdf_bytes([TEXT_PAGE])})
    record = CsvExportAdapter(root, DOCKET).read()
    result = freeze_record(
        record, tmp_path / "data", posted=PostedCount(), max_file_mb=0.000001, now=NOW
    )
    (row,) = by_kind(manifest(result), "attachment")
    assert (row["status"], row["reason"]) == ("excluded", "too_large")
    assert not any((result.raw_dir / "files").iterdir())


def test_failed_freeze_leaves_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root, _ = standard(tmp_path)
    data = tmp_path / "data"
    import evidence_mapper.acquisition.freeze as freeze_mod

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(freeze_mod, "_write_jsonl", boom)
    with pytest.raises(RuntimeError):
        run_freeze(root, data)
    assert list((data / "raw").iterdir()) == []
    assert list((data / "extracted").iterdir()) == []
    assert not (data / "manifests").exists()


def test_ac7_no_text_or_submitter_details_in_outputs_or_logs(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """AC-7: manifest, report and logs hold no comment text, titles, authors or PDF text."""
    caplog.set_level(logging.DEBUG)
    root, _ = standard(tmp_path)
    result = run_freeze(root, tmp_path / "data")
    texts = {
        "manifest": result.manifest.read_text(encoding="utf-8"),
        "report": result.report.read_text(encoding="utf-8"),
        "logs": caplog.text,
    }
    for name, text in texts.items():
        for sentinel in (BODY_SENTINEL, TITLE_SENTINEL, AUTHOR_SENTINEL, PDF_SENTINEL, "SENTINEL"):
            assert sentinel not in text, f"{sentinel!r} in {name}"
    # The gitignored extracted text does hold them: that's where text belongs.
    assert BODY_SENTINEL in (result.extracted_dir / "pages.jsonl").read_text(encoding="utf-8")


def test_ratio_never_rounds_up_to_100_percent() -> None:
    from evidence_mapper.acquisition.freeze import _ratio

    assert _ratio(244, 245) == "244/245 (99.6%)"
    assert _ratio(245, 245) == "245/245 (100%)"
    assert _ratio(1, 2) == "1/2 (50%)"
    assert _ratio(0, 0) == "0/0"
