"""Tests for the CSV source adapter (spec 004: FR-1, FR-2, FR-8). No network."""

from pathlib import Path

import pytest
from fake_docket import COLUMNS, DOCKET, FakeComment, build_source, write_csv

from evidence_mapper.acquisition.sources.base import SourceError
from evidence_mapper.acquisition.sources.csv_export import CsvExportAdapter


def comments() -> list[FakeComment]:
    return [
        FakeComment(3, attachments=["pdf", "pdf"]),
        FakeComment(4, body="Short comment, see attached.", attachments=["txt"]),
        FakeComment(5, duplicate_comments=57, subtype="Mass Mail Campaign"),
        FakeComment(6, body=""),
    ]


def test_fixture_mirrors_the_real_export() -> None:
    assert len(COLUMNS) == 60


def test_reads_items_comments_and_documents(tmp_path: Path) -> None:
    cs = comments()
    files = {cs[0].file_name(1): b"%PDF-a", cs[1].file_name(1): b"text"}
    record = CsvExportAdapter(build_source(tmp_path, cs, files), DOCKET).read()
    assert record.docket_id == DOCKET
    assert [i.item_id for i in record.documents()] == [f"{DOCKET}-0001", f"{DOCKET}-0002"]
    assert record.documents()[1].restricted == "Copyrighted"
    by_id = {c.item_id: c for c in record.comments()}
    assert len(by_id) == 4
    first = by_id[cs[0].id]
    assert [a.attachment_id for a in first.attachments] == [
        f"{cs[0].id}_attachment_1",
        f"{cs[0].id}_attachment_2",
    ]
    assert first.attachments[0].file is not None
    assert first.attachments[1].file is None  # referenced, not downloaded
    assert by_id[cs[1].id].attachments[0].format == "txt"
    assert by_id[cs[2].id].duplicate_comments == 57
    assert by_id[cs[2].id].subtype == "Mass Mail Campaign"
    assert by_id[cs[3].id].body is None
    assert first.comment_on == f"{DOCKET}-0001"
    assert record.metadata_files == [tmp_path / "abc-123.csv"]
    assert record.source.adapter == "regulations-gov-csv"


def test_unmatched_files_and_browser_duplicates_are_listed_not_guessed(tmp_path: Path) -> None:
    cs = comments()
    files = {
        f"{cs[0].id}_attachment_2 (1).pdf": b"%PDF-dup",
        "random-notes.pdf": b"%PDF-x",
    }
    record = CsvExportAdapter(build_source(tmp_path, cs, files), DOCKET).read()
    kinds = {p.name: p.kind for p in record.problems}
    assert kinds == {
        f"{cs[0].id}_attachment_2 (1).pdf": "near_miss",
        "random-notes.pdf": "unmatched_file",
    }
    assert all(a.file is None for c in record.comments() for a in c.attachments)


def test_file_match_ignores_case_of_extension(tmp_path: Path) -> None:
    cs = [FakeComment(3, attachments=["pdf"])]
    name = cs[0].file_name(1).removesuffix(".pdf") + ".PDF"
    record = CsvExportAdapter(build_source(tmp_path, cs, {name: b"%PDF-"}), DOCKET).read()
    assert record.comments()[0].attachments[0].file is not None


def test_symlinked_attachment_is_passed_through_unfollowed(tmp_path: Path) -> None:
    cs = [FakeComment(3, attachments=["pdf"])]
    root = build_source(tmp_path / "src", cs)
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"%PDF-outside")
    (root / "attachments" / cs[0].file_name(1)).symlink_to(outside)
    (root / "attachments" / "stray-link.pdf").symlink_to(outside)
    record = CsvExportAdapter(root, DOCKET).read()
    link = record.comments()[0].attachments[0].file
    assert link is not None and link.is_symlink()  # passed through, never followed
    assert [(p.kind, p.name) for p in record.problems] == [("symlink", "stray-link.pdf")]


def test_bad_urls_are_unparsable_references(tmp_path: Path) -> None:
    root = build_source(tmp_path, [])
    write_csv(root / "abc-123.csv", [])
    cs = FakeComment(3, attachments=["pdf"])
    import csv as _csv

    path = root / "abc-123.csv"
    rows = list(_csv.DictReader(path.open(newline="", encoding="utf-8")))
    rows.append(
        {
            **{c: "" for c in COLUMNS},
            "Document ID": cs.id,
            "Docket ID": DOCKET,
            "Document Type": "Public Submission",
            "Posted Date": "2099-03-01T05:00Z",
            "Attachment Files": "https://evil.example/x.pdf,"
            f"https://downloads.regulations.gov/{DOCKET}-0999/attachment_1.pdf",
        }
    )
    with path.open("w", newline="", encoding="utf-8") as f:
        w = _csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    record = CsvExportAdapter(root, DOCKET).read()
    assert [p.kind for p in record.problems] == ["unparsable_reference"] * 2
    assert record.comments()[0].attachments == []


def test_missing_required_column_names_it(tmp_path: Path) -> None:
    (tmp_path / "x.csv").write_text("Document ID,Docket ID\nA,B\n", encoding="utf-8")
    with pytest.raises(SourceError, match="Document Type"):
        CsvExportAdapter(tmp_path, DOCKET).read()


def test_other_docket_rows_are_refused(tmp_path: Path) -> None:
    build_source(tmp_path, comments())
    with pytest.raises(SourceError, match="other dockets"):
        CsvExportAdapter(tmp_path, "EPA-HQ-OW-2099-9999").read()


@pytest.mark.parametrize("n_csv", [0, 2])
def test_exactly_one_csv_required(tmp_path: Path, n_csv: int) -> None:
    tmp_path.mkdir(exist_ok=True)
    for i in range(n_csv):
        write_csv(tmp_path / f"{i}.csv", [])
    with pytest.raises(SourceError, match="exactly one CSV"):
        CsvExportAdapter(tmp_path, DOCKET).read()


def test_utf8_bom_is_tolerated(tmp_path: Path) -> None:
    root = build_source(tmp_path, comments())
    path = root / "abc-123.csv"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    assert len(CsvExportAdapter(root, DOCKET).read().comments()) == 4
