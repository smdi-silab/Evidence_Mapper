# Tasks 003: Docket shortlist

- **Spec:** [spec.md](spec.md) · **Plan:** [plan.md](plan.md)
- **Status:** Done

Work top to bottom, one task at a time. Check off each task when its code and tests are done.
Each task names the requirements (FR) or acceptance criteria (AC) it covers.

## Tasks
- [x] **T1:** Verify the API assumptions live (plan, Risks). A throwaway script in the scratchpad, run with `uv run --env-file .env`, makes at most 15 GET requests. It checks: the `/documents` filters (`agencyId`, `documentType=Rule`, `postedDate` range); the page-size and page-count limits; `/comments?filter[docketId]` with `meta.totalElements`; `/comments/{id}?include=attachments` and the `fileFormats` shape; and the `X-RateLimit-*` headers. It also measures how many dockets would reach phase 2 with the default date range and exclusions. The script prints only field names, counts and headers, never comment text. Record the findings below. If anything differs from the plan, stop and update the plan before T2. (covers plan Risks)
- [x] **T2:** Add `httpx` and `pymupdf`, then re-lock. Turn `acquisition.py` into the `acquisition/` package with empty `regulations_gov.py`, `shortlist.py`, `pdf_text.py` and `report.py`. Ruff and the existing tests pass. (covers FR-1)
- [x] **T3:** API client in `regulations_gov.py`: `X-Api-Key` header only to `api.regulations.gov`; minimum interval with an injectable clock and sleep; request budget with `BudgetExhausted`; disk cache of 200 responses; 429 handling (`stop` or `wait`, never cached); retries on 5xx and timeouts; a separate download client without the key. Tests: `test_ac3_*`, `test_ac4_rerun_makes_no_repeat_requests`, download-client-sends-no-key. (covers FR-6, FR-7, AC-3, AC-4)
- [x] **T4:** Text-layer check in `pdf_text.py`: count pages with ≥20 non-whitespace characters, then store the result (pages, pages with text, size, SHA-256) in `results.json` and delete the PDF. Test: `test_ac6_one_text_page_one_without`. (covers FR-5, AC-6)
- [x] **T5:** Hand-made fixtures matching the shapes T1 confirmed. Phases 1–3 in `shortlist.py`: single-query discovery with a >5,000 warning, title and subtype exclusions with per-pattern counts, comment counts, document listing, final-rule and RTC detection, ranking. Pydantic models for shortlist rows. Tests: `test_ac2_*`. (covers FR-2, FR-3, AC-2)
- [x] **T6:** Phase 4 in `shortlist.py`: seeded sample of comment IDs, attachment details, format tallies, share with attachments, share with download links, restricted and downloadable attachment counts, summed `duplicateComments`, PDF selection with the size cap, text-layer figures per docket. Tests on fixtures. (covers FR-4, FR-5)
- [x] **T7:** `report.py`: `shortlist.jsonl`, `summary.md` and `run.json` under `data/manifests/shortlist/<run-id>/`, with request and download counts, `stopped_early` and reason, options, patterns, threshold and caveats. Incomplete dockets are marked by phase. Tests: `test_ac1_fixture_dockets_produce_expected_table`, `test_ac5_budget_caps_requests_and_reports_it`, `test_ac7_no_comment_or_attachment_text_or_key_in_outputs`. (covers FR-8, AC-1, AC-5, AC-7)
- [x] **T8:** `evidence-mapper shortlist` command in `cli.py` with the plan's options and defaults. It checks the key first, catches `BudgetExhausted` and 429 stops, and prints the output paths and request use. Test: `test_ac8_shortlist_without_key_exits_nonzero_naming_variable`. (covers FR-1, AC-8)
- [x] **T9:** Docs: `data/README.md` (`cache/`, `manifests/shortlist/`), `docs/architecture.md`, `pipeline/README.md`, `CLAUDE.md` Commands. Add the new paths to `test_gitignore.py`. (covers plan, Data layout and docs)
- [x] **T10:** Live run (AC-9). Before running, estimate the request count from T1's measurement and confirm it with you. Run with the defaults, rerunning after an hour if the budget stops it. Check that the outputs contain metadata only, then commit `data/manifests/shortlist/<run-id>/`. Record the results below. (covers AC-9)
- [x] **T12:** FR-5a: move the PDF selection into `select_pdfs`; add `acquisition/manual_pdfs.py` with `shortlist-pdfs` and `measure-pdfs`; tests `test_ac10_*`, `test_ac11_*`; docs (`data/README.md`, `pipeline/README.md`, `CLAUDE.md`, `test_gitignore.py`). Generate `pdf_urls.md` for the leading candidates. (covers FR-5a, AC-10, AC-11)
- [x] **T13:** After the lead downloads the PDFs: run `measure-pdfs`, check the outputs hold figures only, commit them, and record the results below. (covers FR-5a)
- [x] **T11:** Register: mark pre-development task 5 done; add the shortlist evidence to A-01 and A-02; note the PyMuPDF AGPL license next to DS-04. DS-01 stays Open for the people to decide (register task 7). Set the spec Status to Implemented. (covers spec Related)

## Definition of done
- [x] Every acceptance criterion has a passing test (AC-9: manual, recorded below)
- [x] `uv run ruff check .`, `uv run ruff format --check .` and `uv run pytest` pass (no type checker in scope; see plan 001)
- [x] `docs/architecture.md` updated
- [x] ADR written for any significant decision (none expected; PyMuPDF licensing goes to the register)
- [x] Spec Status set to Implemented

## Verification results

### T1: live API check (2026-11-25)
14 GET requests to `api.regulations.gov` (the hourly allowance went from 1,000 to 986 remaining). Raw responses are in `data/cache/t1/` (gitignored). Only field names, counts and headers were printed.

**Matches the plan:**
- `/documents` accepts `filter[agencyId]=EPA`, `filter[documentType]=Rule`, `filter[postedDate][ge|le]=YYYY-MM-DD` and `page[size]=250`. `meta` has `totalElements`, `totalPages`, `hasNextPage` and `numberOfElements`.
- `/comments?filter[docketId]=…` returns the posted comment count in `meta.totalElements` (e.g., 61 and 16 in two dockets).
- `/dockets/{id}` has no comment count, which confirms discovery should start from documents.
- `/documents?filter[docketId]=…` lists every document in the docket. Types seen: `Proposed Rule`, `Rule`, `Supporting & Related Material`.
- `/comments/{id}?include=attachments` returns `included[]` items of type `attachments`. Each has `fileFormats: [{fileUrl, format, size}]`, with `fileUrl` on `downloads.regulations.gov` and `format: "pdf"`.
- Headers `X-Ratelimit-Limit: 1000` and `X-Ratelimit-Remaining` are present on every response.

**Differs from the plan:**
1. **The 20-page limit is not enforced.** Page 21 at size 250 returned 250 rows on a query with 531,649 results. Month windows aren't needed: EPA posted 1,405 `Rule` documents from 2022 to 2024, so the whole range takes 6 pages.
2. **Phase 2 volume: about 1,100 dockets to count** (rough). Three sample months had 107 distinct dockets, and 92 remained after the title exclusions, which removed 14%. Scaled to 36 months, that is more than the 800 per-run budget, so phase 2 needs two runs about an hour apart.
3. **Restricted attachments.** In an old docket (EPA-HQ-OAR-1992-0084), all 3 sampled comments had an attachment with `restrictReasonType: "Other"` and `fileFormats: null`, meaning no download link. A recent docket's attachment was unrestricted. This bears on A-02.
4. **New fields worth using:** `Rule` documents have a `subtype` (sample: none 81, `Final Rule` 19, `Direct Final Rule` 6, `Correction` 6, `Withdrawal` 1, `Interim Final Rule` 1). Comment detail has `duplicateComments` and `pageCount`.
5. **Comment detail carries personal data** (`firstName`, `lastName`, `email`, `phone`, address fields). This confirms that outputs must exclude everything except IDs and counts.

### T10: live run (2026-12-01)
Two runs with the defaults; the second continued from the cache. Outputs committed under `data/manifests/shortlist/`.

| Run | Requests | Result |
|---|---|---|
| `shortlist-20261201T153111Z` | 800 of 800, all HTTP 200 | Stopped early (budget spent) during phase 2, as planned: 794 of 940 dockets counted. |
| `shortlist-20261201T172451Z` | 563 of 800 (800 cache hits), all HTTP 200; 37 downloads | Complete. No request was repeated across the two runs. |

**AC-9 met:** 25 EPA dockets have 300–1,000 posted comments and a final rule posted 2022–2024. 23 of 25 have at least one RTC candidate by title; the top 10 were sampled.

- **Discovery:** 1,405 `Rule` documents in 6 pages; 1,179 dockets, 239 excluded (`Pesticide Tolerances?` 209, `Approval and Promulgation of` 13, `Air Plan Approval` 9, subtype `Correction` 9, `Withdrawal` 1), 940 counted. T1's estimate of about 1,100 was high.
- **Comment range:** 25 of 940 counted dockets (2.7%) are in range; 915 are outside it.
- **Metadata only:** both runs' outputs were checked for submitter fields, email addresses and comment bodies. The only matches were "Address…" inside public rule and docket titles. The key is covered by the AC-7 tests (the `.env` file is not read, SP-04).

**Differs from the plan (needs a decision before T11):**
1. **Every attachment download was refused.** All 37 PDF downloads from `downloads.regulations.gov` returned HTTP 403 from CloudFront (`x-cache: Error from cloudfront`), starting with the first request of the run. A header-only check with curl also got 403, so the cause is the server refusing scripted downloads, not our rate or our client. T1 never tested a download. As a result, **no text-layer figures were measured** (FR-5 is unmet in the live run, though AC-6 passes on fixtures), and the ≥80% text-extractable criterion in DS-01 is still unanswered. We did not try to get around the block (for example, by sending a browser User-Agent).
2. **Download links vs attachments (A-02):** some dockets have attachments on almost every sampled comment but no links. EPA-HQ-OAR-2003-0118: 30/30 comments with attachments, 0/30 with download links. EPA-HQ-OW-1987-0001: 30/30 and 1/30.
3. **RTC title matching over-counts in some dockets.** EPA-HQ-OLEM-2022-0903 has 14 candidates, which are per-plant "Response to Comments" letters from a state permit program. EPA-HQ-OPPT-2020-0642 lists a methylene chloride RTC alongside the TCE one. Candidates still need a person to confirm them, as designed.
4. **`duplicateComments` is often 1 per comment.** Many samples sum to exactly 30 over 30 comments, so the field probably counts the comment itself. It isn't evidence of campaigns.
5. **Legacy dockets:** several in-range dockets are decades old (e.g. EPA-HQ-OW-1987-0001, EPA-HQ-OAR-1994-0099/0100, EPA-HQ-OAR-2002-0085) and only received a final rule in 2022–2024. Their comments may span many years.

**Strongest candidates on the measured figures** (for the DS-01 review, register task 7; not a decision):
- EPA-HQ-OAR-2002-0085 and EPA-HQ-OAR-2003-0051 (coke ovens): 712 and 658 posted comments. Attachments on 27/30 and 30/30 sampled comments, download links on 23/30 and 28/30. The RTC "Summary of Public Comments and Responses" is present in both.
- EPA-HQ-OAR-2021-0668 (ozone transport FIP): 746 posted comments, attachments on 12/30, all 12 with download links, all PDF. RTC "Response to Public Comments on Proposed Rule" is present.
- EPA-HQ-OPPT-2020-0642 (TCE): 486 posted comments, attachments on 9/30 (pdf 7, docx 3, jpg 1). RTC present.

### T13: hand-downloaded PDFs (2026-12-01)
The lead downloaded the PDFs listed in `pdf_urls.md` in a browser. `measure-pdfs` results are in `manual_text_layer.{json,md}` in the run folder. Outputs hold file names (comment IDs), SHA-256 hashes, sizes and page counts only.

| Docket | PDFs measured | Pages with text | PDFs with ≥80% text pages |
|---|---|---|---|
| EPA-HQ-OPPT-2020-0642 (TCE) | 5 of 5 | 221/231 (96%) | 5/5 |
| EPA-HQ-OAR-2002-0085 (coke ovens) | 5 of 5 | 5/5 | 5/5 |
| EPA-HQ-OAR-2003-0051 (coke ovens) | 5 of 5 | 5/5 | 5/5 |
| EPA-HQ-OAR-2021-0668 (ozone transport) | 5 of 5 | 299/317 (94%) | 4/5 |

- **19 of 20 PDFs are mostly text.** The exception is a 17-page scan in the ozone docket (EPA-HQ-OAR-2021-0668-0320, 0/17 pages with text), which would be excluded under D-02. With 5 PDFs per docket this is indicative only.
- **The coke-oven PDFs are short.** Every one is a single page of 91–257 words (3–4 KB). The similar lengths may point to form letters. That needs campaign detection (DS-02) to confirm, so it is noted as a question, not a finding. TCE's PDFs run to 2–194 pages.
- **The ozone PDFs arrived later** and were measured in a second `measure-pdfs` run, which rewrote the same two files.
