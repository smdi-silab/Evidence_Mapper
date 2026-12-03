# Tasks 005: Cluster near-duplicates and lock the holdout split

- **Spec:** [spec.md](spec.md) · **Plan:** [plan.md](plan.md)
- **Status:** Done

Work top to bottom, one task at a time. Check off each task when its code and tests are done.
Each task names the requirements (FR) or acceptance criteria (AC) it covers.

## Tasks
- [x] **T1:** Package skeleton (`evidence_mapper.split`) and a frozen fixture docket for tests (built with `fake_docket` and the real import). Clustering text and exact keys. (covers FR-1, FR-2, AC-1)
- [x] **T2:** Bottom-k MinHash: shingles, keyed hashing, sketches, estimate, exact pruning bound. (covers FR-3)
- [x] **T3:** Merges in falling-similarity order with cannot-link (also through a third comment), cluster IDs and representatives. (covers FR-3, FR-6, AC-2, AC-3)
- [x] **T4:** `split sweep` command and the committed sweep report. (covers FR-4, FR-14)
- [x] **T5:** `split review`: band pairs with exact Jaccard, local escaped HTML, committed review file that keeps earlier decisions. (covers FR-5, FR-14)
- [x] **T6:** `split headings`: table of contents or font-size headings to a local file; committed sections file. (covers FR-10, FR-14)
- [x] **T7:** Strata with the explicit subtype table (built from the freeze's subtypes); seeded 40/60 split with controlled rounding; annotation order and targets. (covers FR-7, FR-8, FR-9, AC-5)
- [x] **T8:** `split make`: enforce review and sections files, write the manifest with exclusive create, git and design hashes. (covers FR-11, FR-12 lock, FR-14, AC-4, AC-6, AC-10)
- [x] **T9:** `split verify` and the lookup function. (covers FR-12, FR-13, AC-7, AC-9)
- [x] **T10:** Privacy and frozen-data tests (sentinels with DEBUG logging; text only in ignored paths; frozen trees unchanged). Docs: `data/README.md`, `pipeline/README.md`, `docs/architecture.md`, `CLAUDE.md` Commands. (covers AC-8, NFRs)
- [x] **T12:** Must-link from `same` decisions; review recomputed as joining merges and closest near-misses with cluster sizes; `split make` checks the recomputed items (amended FR-5; covers AC-11, AC-12). Done before T11, from the first review at 0.80.
- [x] **T11:** Manual run on `EPA-HQ-OW-2023-0222.v1` with the lead: sweep, threshold choice, review, headings and sections, make, verify; commit the split manifest (the lock).

## Definition of done
- [x] Every acceptance criterion has a passing test
- [x] Lint and type checks pass
- [x] `docs/architecture.md` updated if the architecture changed
- [x] ADR written for any significant decision (none needed: the review and sections changes are amendments to FR-5, FR-10 and experiment design §3.2, recorded there)
- [x] Spec Status set to Implemented
