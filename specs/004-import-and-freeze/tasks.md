# Tasks 004: Import and freeze a docket

- **Spec:** [spec.md](spec.md) · **Plan:** [plan.md](plan.md)
- **Status:** In progress

Work top to bottom, one task at a time. Check off each task when its code and tests are done.
Each task names the requirements (FR) or acceptance criteria (AC) it covers.

## Tasks
- [x] **T1:** Truncation check (plan, Risks). A throwaway script in the scratchpad, run with `uv run --env-file .env`, makes at most 5 GET requests for the development docket's longest comment bodies. It compares the **lengths** of the CSV `Comment` field and the API `comment` attribute, and prints IDs and lengths only. Record the result below. If the CSV truncates bodies, stop and agree a change before T2.
- [x] **T2:** Package layout: `acquisition/sources/` (`__init__.py`, `base.py` with the `SourceAdapter` protocol and the `DocketRecord`, `Item`, `AttachmentRef` and `SourceInfo` models), and empty `freeze.py` and `text.py`. Ruff and the existing tests pass. (covers FR-2)
- [x] **T3:** CSV adapter in `sources/csv_export.py`: one CSV per source folder, columns found by header name, required-column and docket-ID checks, `Attachment Files` URL parsing, exact-name file matching (unmatched files and near-misses listed). Tests on a fixture CSV that mirrors the development docket's 60 columns. (covers FR-1, FR-2, FR-8a)
- [ ] **T4:** Text extraction in `text.py`: normalization v1 (line endings, NFC, soft hyphens and non-breaking spaces, de-hyphenation, whitespace), PDF pages with the 20-character threshold, TXT with encoding fallback, comment bodies, exclusions with reasons, `pages.jsonl` rows. Tests: `test_ac4_*`, `test_ac5_*`. (covers FR-6, FR-7, AC-4, AC-5)
- [ ] **T5:** Freeze in `freeze.py`: next version number from `raw/` and `manifests/freezes/`, temporary folder and rename, read-only copies hashed while copying, symlink, outside-path and size checks, manifest rows, `items.jsonl`, posted-count precedence, selection labels, completeness report. Tests: `test_ac1_*`, `test_ac2_*`, `test_ac3_*`, `test_ac6_*`, `test_ac6a_*`, `test_ac7_*`. (covers FR-3, FR-4, FR-5, FR-7, FR-8, FR-8a, AC-1, AC-2, AC-3, AC-6, AC-6a, AC-7)
- [ ] **T6:** CLI: `import`, `attachment-links` and `collect-attachments`, with the plan's options. Tests for each command, including AC-7 through the CLI with DEBUG logging. (covers FR-1, FR-9)
- [ ] **T7:** Docs: `data/README.md` (`sources/`; `raw/` subfolders `source/` and `files/`), `docs/architecture.md`, `pipeline/README.md`, `CLAUDE.md` Commands; new paths in `test_gitignore.py`.
- [ ] **T8:** Development run on EPA-HQ-OW-2017-0010 (the bulk-download CSV and the 30 hand-downloaded PDFs in `data/sources/`). Check that the manifest and completeness report hold metadata only, commit them, and record the results below. This docket fails DS-01, so this is not AC-8.
- [ ] **T9 (blocked on DS-01):** AC-8: import the lead's download of the primary docket, check the outputs, commit the manifest and report, and record the results below.
- [ ] **T10:** Register: pre-development task 6 status and any evidence for DS-01 and DS-02 (for example, campaign counts). Set the spec Status to Implemented after T9.

## Definition of done
- [ ] Every acceptance criterion has a passing test (AC-8: manual, recorded below)
- [ ] `uv run ruff check .`, `uv run ruff format --check .` and `uv run pytest` pass
- [ ] `docs/architecture.md` updated
- [ ] ADR written for any significant decision (none expected beyond ADR 0014)
- [ ] Spec Status set to Implemented

## Verification results

### Development docket download (2026-12-01)
The bulk-download CSV for EPA-HQ-OW-2017-0010 is in `data/sources/EPA-HQ-OW-2017-0010/`. The lead downloaded the 30 attachment PDFs referenced by its 27 comments with attachments in a browser. **All 30 arrived named exactly `<comment-id>_attachment_<n>.pdf`**, which confirms the plan's naming assumption. They were moved from `data/manual_pdfs/` into `attachments/` by exact name, with 0 missing and 0 unexpected.

### T1: truncation check (2026-12-01)
5 GET requests, for the five longest comment bodies in the development docket. IDs and lengths only were printed.

| Comment | CSV length | API length | Equal after removing API HTML and normalizing whitespace |
|---|---|---|---|
| EPA-HQ-OW-2017-0010-0189 | 4,981 | 5,054 | yes |
| EPA-HQ-OW-2017-0010-0264 | 4,976 | 5,044 | yes |
| EPA-HQ-OW-2017-0010-0187 | 4,947 | 4,978 | yes |
| EPA-HQ-OW-2017-0010-0185 | 4,892 | 4,947 | yes |
| EPA-HQ-OW-2017-0010-0184 | 4,824 | 4,844 | yes |

**No truncation.** The API body contains `<br/>` tags and HTML entities; the CSV holds the same text as plain text. The plan's `possibly_truncated` flag was dropped as unneeded. Bodies near 5,000 characters reflect the comment form's limit, not the export.
