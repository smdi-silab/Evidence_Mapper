# Tasks 006: Annotation in Label Studio and agreement measurement

- **Spec:** [spec.md](spec.md) · **Plan:** [plan.md](plan.md)
- **Status:** Done, 2026-12-04 (code and setup check done; the pilot ran through in four rounds, spike 001)

Work top to bottom, one task at a time. Check off each task when its code and tests are done.
Each task names the requirements (FR) or acceptance criteria (AC) it covers.

## Tasks
- [x] **T1:** Label Studio setup guide `docs/annotation-setup.md` (pinned 1.23.2; data dir, localhost, analytics, Sentry, version check) (covers FR-11). The setup-check files in `docs/annotation-setup/` (task, config, steps) are generated from the test fixture once T3 and T4 exist; see T4
- [x] **T1b (done 2026-12-04, automated with a headless browser on made-up text):** run the setup check: label the check task, export JSON, confirm no requests leave 127.0.0.1, give the export to Claude Code to commit as `pipeline/tests/fixtures/ls_1_23_2_export.json`. Confirms the export shape, `whenLabelValue` and `lead_time` on reopen (plan: Risks)
- [x] **T2:** `annotate/models.py` (rubric §6 records and enums) and `annotate/inputs.py` (issue-list loader with `UNMAPPED`, rubric version and hash) (covers FR-2, FR-3 groundwork)
- [x] **T3:** Test fixture `tests/fake_annotation.py` (freeze with a no-text page and a long attachment, split manifest with sides and sections, fixture issue list, export builder); `annotate/tasks.py` and `annotate tasks` (covers FR-1, AC-1, AC-2, AC-3). The offset map lives in the committed task manifest's segments (numbers only), so no separate `offsets.json` is written
- [x] **T4:** `annotate/config.py` and `annotate config`; commit `pass3.xml` (pass 1 config waits for issue list v0) (covers FR-2, AC-6)
- [x] **T5:** `annotate/ls_import.py` and `annotate import` (code-point offsets, corrected after T1b; locators, exact span check, records, manifest) (covers FR-3, AC-4, AC-5)
- [x] **T6:** `annotate/match.py` (AM-02 candidates, Hungarian) and pass 1 agreement in `annotate/agreement.py` (covers FR-4, AC-7)
- [x] **T7:** `annotate/adjudicate.py`, `annotate agree1` (disagreement page, adjudication template) and `annotate adjudicate` (covers FR-5, AC-13)
- [x] **T8:** `annotate/groups.py`, `annotate groups` and `groups-signoff`; `annotate/pairs.py` and `annotate pairs` (covers FR-6, FR-7, AC-9, AC-10)
- [x] **T9:** Pass 3 agreement: κ (six and collapsed), FCE-1969 interval, confusion matrix, distinct groups (covers FR-8, AC-8)
- [x] **T10:** `annotate/timing.py`, `annotate/report.py` and `annotate agreement` (covers FR-9, FR-10, AC-12)
- [x] **T11:** Privacy test across every command (covers AC-11, SP-01)
- [x] **T12:** Docs: CLAUDE.md commands, `docs/architecture.md`, register task 10 note
- [x] **T13 (FR-7 amendment, 2026-12-04; done, both pilot rounds rerun):** pair every recommendation group across issues (`cross_issue_recommendation`); sample the 10 from the remaining cross-issue pairs; `--no-cross-issue-recommendations` for the original pairing. Rebuild pass 3 for both pilot rounds and rerun it (covers FR-7, AC-10)
- [x] **T14 (FR-7 amendment, 2026-12-08):** `--max-pairs` cap for large sets: drop same-comment pairs, seeded stratified sample, strata recorded (covers FR-7, AC-10)

## Definition of done
- [x] Every acceptance criterion has a passing test (AC-1 to AC-13, including the real Label Studio 1.23.2 export from T1b)
- [x] `ruff check`, `ruff format --check` and `pytest` pass
- [x] `docs/architecture.md` updated
- [x] ADR written for any significant decision (none beyond ADR 0017; plan decisions 1–4 recorded in plan.md)
- [x] Spec Status set to Implemented (after T1b and the real pilot inputs exist)
