"""Spec 006 T10: timing (FR-9; AC-12)."""

import pytest

from evidence_mapper.annotate.ls_import import ImportEntry, ImportManifest
from evidence_mapper.annotate.timing import timings


def _row(cid: str, lead: float | None, chars: int, updated: str = "2099-05-02T10:00:30Z") -> dict:
    return {
        "comment_id": cid,
        "annotation_id": 1,
        "lead_time": lead,
        "page_chars": chars,
        "created_at": "2099-05-02T10:00:00Z",
        "updated_at": updated,
    }


def test_ac12_minutes_per_page_hand_worked() -> None:
    """Two tasks: 300 s over 2,900 characters and 600 s over 5,800 characters. That is
    15 minutes over 3 page-equivalents: 5.0 minutes per page. Projected onto 125
    page-equivalents: 625 minutes = 10.42 hours. The second task was updated two hours after
    creation, so it's flagged as edited; the 30-second gap on the first isn't."""
    manifest = ImportManifest(
        set_id="s",
        imports={
            "ann-a.pass1": ImportEntry(
                annotator="ann-a",
                pass_no=1,
                export_sha256="0",
                files={},
                counts={},
                timing=[
                    _row("C-1", 300.0, 2900),
                    _row("C-2", 600.0, 5800, updated="2099-05-02T12:00:00Z"),
                ],
            )
        },
    )
    [t] = timings(manifest)
    assert t.minutes == pytest.approx(15.0)
    assert t.page_equivalents == pytest.approx(3.0)
    assert t.minutes_per_page == pytest.approx(5.0)
    assert t.projected_hours == pytest.approx(625 / 60)
    assert t.edited == ["C-2"]
    assert t.missing_lead_time == []


def test_missing_lead_time_is_listed() -> None:
    manifest = ImportManifest(
        set_id="s",
        imports={
            "ann-a.pass1": ImportEntry(
                annotator="ann-a",
                pass_no=1,
                export_sha256="0",
                files={},
                counts={},
                timing=[_row("C-1", None, 2900)],
            )
        },
    )
    [t] = timings(manifest)
    assert t.missing_lead_time == ["C-1"] and t.seconds == 0


def _manifest(rows: list[dict]) -> ImportManifest:
    return ImportManifest(
        set_id="s",
        imports={
            "ann-a.pass1": ImportEntry(
                annotator="ann-a", pass_no=1, export_sha256="0", files={}, counts={}, timing=rows
            )
        },
    )


def test_ac12_rate_uses_timed_tasks_only() -> None:
    """Bug (pilot 2026-12-04): untimed tasks counted as 0 seconds but kept their pages,
    so the rate was understated. 300 s over the one timed task's 2,900 characters is
    5.0 minutes per page, whatever the untimed task holds."""
    [t] = timings(_manifest([_row("C-1", 300.0, 2900), _row("C-2", None, 5800)]))
    assert t.minutes_per_page == pytest.approx(5.0)
    assert t.minutes_per_task == pytest.approx(5.0)
    assert t.missing_lead_time == ["C-2"]


def test_ac12_no_lead_time_gives_no_rate() -> None:
    """Bug (pilot 2026-12-04): with no lead time at all the report showed 0.00 minutes per
    page and a 0.0-hour projection. There is no rate to report."""
    [t] = timings(_manifest([_row("C-1", None, 2900), _row("C-2", None, 5800)]))
    assert t.minutes_per_page is None
    assert t.minutes_per_task is None
    assert t.projected_hours is None
