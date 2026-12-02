"""Frozen fixture dockets for spec 005 tests, built with the real import (spec 004).

Only made-up text. Bodies and attachment pages may carry sentinel strings, so tests can check
that no comment text reaches committed outputs, stdout or logs.
"""

from datetime import UTC, datetime
from pathlib import Path

from fake_docket import DOCKET, FakeComment, build_source

from evidence_mapper.acquisition.freeze import PostedCount, freeze_record
from evidence_mapper.acquisition.sources.csv_export import CsvExportAdapter

NOW = datetime(2099, 5, 1, tzinfo=UTC)


def build_freeze(
    tmp_path: Path,
    comments: list[FakeComment],
    files: dict[str, bytes] | None = None,
) -> tuple[Path, str]:
    """Freeze `comments` (and attachment `files`, name -> bytes) into `tmp_path/data`.

    Returns (data_dir, freeze_id).
    """
    root = build_source(tmp_path / "src", comments, files)
    data_dir = tmp_path / "data"
    record = CsvExportAdapter(root, DOCKET).read()
    result = freeze_record(
        record,
        data_dir,
        posted=PostedCount(value=len(comments), source="option"),
        now=NOW,
        commit="abc123",
    )
    return data_dir, result.freeze_id
