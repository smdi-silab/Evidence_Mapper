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


# AC-21: holdout timing (FR-16)


def test_ac21_holdout_rates_and_remaining_hand_worked() -> None:
    """Two batches: 2.5 h on 10 page-equivalents with 12 claims and 8 recommendations, and
    1.5 h on 6 with 7 and 5. Totals: 4 h, 16 pe, 32 occurrences; 240 / 16 = 15.0 minutes per
    page-equivalent; 240 / 32 = 7.5 minutes per occurrence. Batch 1 alone: 150 / 10 = 15.0
    and 150 / 20 = 7.5; batch 2: 90 / 6 = 15.0 and 90 / 12 = 7.5.

    Remaining: marked order a, b, c, d, e with estimates 1, 2, 3, 4, 5; a and b built.
    Stop 2: nothing left. Stop 4: c, d -> 2 clusters, 7 pe. Stop 5: c, d, e -> 3, 12."""
    from evidence_mapper.annotate import holdout as h

    def b(n: int, hours: float, pe: float, c: int, r: int) -> h.BatchLog:
        return h.BatchLog(
            batch=n,
            first_order=1,
            last_order=2,
            hours=hours,
            logged_at="x",
            page_equivalents=pe,
            claims=c,
            recommendations=r,
            lead_time_seconds=0,
            lead_time_tasks=0,
        )

    batches = [b(1, 2.5, 10, 12, 8), b(2, 1.5, 6, 7, 5)]
    t = h.totals(batches)
    assert (t.hours, t.page_equivalents, t.occurrences) == (4.0, 16.0, 32)
    assert (t.minutes_per_page, t.minutes_per_occurrence) == (15.0, 7.5)
    for one in batches:
        ot = h.totals([one])
        assert (ot.minutes_per_page, ot.minutes_per_occurrence) == (15.0, 7.5)
    left = h.remaining_to_stops(
        list("abcde"),
        {"a", "b"},
        dict(zip("abcde", [1.0, 2.0, 3.0, 4.0, 5.0], strict=True)),
        {"floor": 2, "target": 4, "ceiling": 5},
    )
    assert left == {"floor": (0, 0.0), "target": (2, 7.0), "ceiling": (3, 12.0)}


def test_ac21_estimate_uses_body_chars_and_registered_sections(holdout_env: object) -> None:
    """The order-3 representative has an 18-page attachment with sections pages 2–3 and 17
    (3 pages, all with text); its body is short. Estimate = body_chars / 2,900 + 3."""
    import json

    from fake_annotation import HOLDOUT_LONG_ORDER, HoldoutEnv

    from evidence_mapper.annotate import holdout as h
    from evidence_mapper.annotate import tasks as tasks_mod
    from evidence_mapper.split.lookup import SplitIndex
    from evidence_mapper.split.manifest import split_path
    from evidence_mapper.split.text import load_freeze, splits_dir

    assert isinstance(holdout_env, HoldoutEnv)
    env = holdout_env
    index = SplitIndex.load(split_path(splits_dir(env.data_dir), env.split_id))
    freeze = load_freeze(env.data_dir, env.freeze_id)
    cluster = tasks_mod.marked_holdout(index)[HOLDOUT_LONG_ORDER - 1]
    rows = [json.loads(x) for x in freeze.manifest_path.read_text().splitlines()]
    body = next(r["body_chars"] for r in rows if r.get("item_id") == cluster.representative)
    est = h.estimated_page_equivalents(freeze.manifest_path, cluster, 15)
    assert est == round(body / 2900 + 3, 3)


def test_ac21_timing_command_writes_report(holdout_env: object, tmp_path: object) -> None:
    import holdout_flow as hf
    from fake_annotation import HoldoutEnv

    from evidence_mapper.annotate import holdout as h

    assert isinstance(holdout_env, HoldoutEnv)
    env = holdout_env
    assert hf.batch(env, 4).exit_code == 0
    assert hf.import_all(env, tmp_path).exit_code == 0  # type: ignore[arg-type]
    assert hf.log_batch(env, 1, 1.0).exit_code == 0
    r = hf.cli("timing", env.set_id)
    assert r.exit_code == 0, r.output
    report = h.timing_path(env.data_dir, env.set_id).read_text()
    # 4 comments x (1 claim + 1 recommendation) = 8 occurrences in 1 hour: 60 / 8 = 7.5.
    assert "| 1 | 1–4 | 1.00 |" in report and "| 7.50 |" in report
    # 25 marked clusters, 4 built: 21 left at every stop (the fixture has no more).
    assert "not recorded yet" in report and "| floor | 30 | 21 |" in report
