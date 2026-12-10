# Tasks 006: Annotation in Label Studio and agreement measurement

- **Spec:** [spec.md](spec.md) · **Plan:** [plan.md](plan.md)
- **Status:** Done, 2026-12-04 (code and setup check done; the pilot ran through in four rounds, spike 001). Holdout amendment tasks T15 to T24 done, 2026-12-08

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

### Holdout amendment (FR-12 to FR-18; plan approved 2026-12-08)
- [x] **T15:** `inputs.py`: `is_holdout`, the holdout annotations folder, and the guards. Refuse `agree1`, `adjudicate`, `groups-signoff`, `pairs` and `agreement` on holdout sets (covers FR-12 separation, FR-17 refusals, AC-20)
- [x] **T16:** Fixture: 25 made-up holdout clusters. `tasks --holdout --next N` with batches in `tasks.json`, the limits and the first-batch requirements (covers FR-12, AC-14, AC-15)
- [x] **T17:** `rubric_sha256` and `flagged` on records (left out when unset), the lock check in `tasks` and `import`, and the holdout import lock once groups exist. Dev byte-identity test (covers FR-13, AC-16)
- [x] **T18:** Pass 1 `flag` field in `config.py`; regenerate and commit the pass 1 XML files (covers FR-2 for Q9, AC-6)
- [x] **T19:** `adopt` and `adoption.json` (covers FR-14, AC-17)
- [x] **T20:** Holdout groups file location, the flags file, the review template and `groups-review` (covers FR-17, AC-18)
- [x] **T21:** `holdout.py` log, `batch-log` and `stop` (covers FR-15, AC-19)
- [x] **T22:** `timing` and `timing.md` (covers FR-16, AC-21)
- [x] **T23:** Privacy test across the holdout commands (covers FR-18, AC-22)
- [x] **T24:** Docs: holdout section in `docs/annotation-setup.md`, CLAUDE.md commands, `docs/architecture.md`, and the spec status set to Implemented for the amendment

## Definition of done
- [x] Every acceptance criterion has a passing test (AC-1 to AC-13, including the real Label Studio 1.23.2 export from T1b)
- [x] `ruff check`, `ruff format --check` and `pytest` pass
- [x] `docs/architecture.md` updated
- [x] ADR written for any significant decision (none beyond ADR 0017; plan decisions 1–4 recorded in plan.md)
- [x] Spec Status set to Implemented (after T1b and the real pilot inputs exist)

### Reviewed-draft holdout amendment (FR-19 to FR-25; plan approved 2026-12-10)
- [x] **T25:** `review.py` labels file and `build_draft`; `annotate draft` (covers FR-19, AC-23 quote checks)
- [x] **T26:** `retire_import` and `annotate retire-import`; draft import as `claude-draft` (covers FR-19, AC-23)
- [x] **T27:** Item content hash, review file model, `apply_review`, redraft and handled files; `annotate review-apply` (covers FR-21, AC-25, AC-26)
- [x] **T28:** Review server and page for pass 1; `annotate review --batch` (covers FR-20, AC-24, AC-30 escaping)
- [x] **T29:** `adopt --reviewed` (covers FR-22, AC-27)
- [x] **T30:** `batch-log` review counts and `--note` (covers FR-23, AC-28)
- [x] **T31:** Pass 2 page: `annotate review --groups`, flag-pair decisions, `groups-review` check (covers FR-24, AC-29)
- [x] **T32:** Privacy test across the new commands (covers AC-30)
- [x] **T33:** Docs: `docs/annotation-setup.md` §7, CLAUDE.md, `docs/architecture.md`, spec status (covers FR-25)
- [x] **T34 (operational, after T33; done 2026-12-10):** retire the `tony` import; redraft batch 1 as `claude-draft` with the lead's spans; the lead reviews batch 1; contamination log follow-up

### Early stop amendment (FR-26, AC-31; ADR 0025, approved 2026-12-10)
- [x] **T35:** Withdrawn batches in the task manifest and the active view; `adopted` stop with `--adr`; `stop` withdraws batches past it (covers FR-26, AC-31)
- [x] **T36:** Docs: ADR 0025, register, CLAUDE.md, `docs/annotation-setup.md` §7, spec status
- [x] **T37 (operational, done 2026-12-10):** record the early stop at 20 on the holdout (withdraws batch 3), take batch 3 out of the draft, re-import, confirm the adoption matches, and commit
