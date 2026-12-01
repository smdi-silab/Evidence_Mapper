# Spec 004: Import and freeze a docket

- **Status:** Implemented
- **Owner:** Tony Lizza
- **Created:** 2026-12-01
- **Branch:** feat/004-import-and-freeze

## Problem
The spike needs a frozen, hashed copy of one primary docket and one backup, with page-level text, before annotation and extraction can start (SiLab §7.4 items 2 and 4, ADR 0007). This is pre-development task 6 in the register.

Spec 003 found that `downloads.regulations.gov` refuses scripted attachment downloads (HTTP 403), while browser downloads work. ADR 0014 therefore makes ingestion go through source adapters, starting with a **local import** of files the lead downloads by hand. The Regulations.gov API becomes one source among several, and an agency's ETL or data-lake feed can be added after the gate without changing downstream stages.

## Users and context
- The project lead, who downloads the chosen docket's files and runs the import.
- Annotators and later pipeline stages, which read only the frozen data.
- Claude Code, which builds the command and runs it on the chosen docket.

DS-01 (which docket) is still Open. The command can be built and tested on fixtures before the choice; only the live import waits for it.

## Goals
- Import a docket from a local folder into one normalized record (docket, documents, comments, attachments), through an adapter boundary that other sources can implement later.
- Freeze it once: files as received, SHA-256 hashes, and a manifest that records IDs, hashes, the source, selection reasons and exclusions.
- Report how complete the import is against the docket's posted comment count, instead of assuming a download is complete.
- Extract normalized per-page text with locators, excluding pages with no text layer, so quoted spans can later be verified by exact match (AM-09).

## Non-goals
- The Regulations.gov API adapter and agency feeds (ADR 0014, later).
- Near-duplicate and campaign collapse (DS-02, ADR 0008). That is its own stage and spec, although it reads this spec's output.
- Choosing the 60–80 spike comments (SiLab §7.4 items 2 and 3). That selection is recorded against a freeze, in the annotation work.
- OCR for scanned pages (D-02, SiLab §3.2). Such pages are detected and excluded.
- Claim extraction or any model calls.

## User stories
- As the project lead, I want to point one command at the folder I downloaded and get a frozen, hashed docket with a report of what's missing, so I can trust the spike's inputs.
- As an annotator, I want each comment's text by page, with stable locators, so I can annotate spans that later checks can find again exactly.
- As a future integrator, I want a source adapter boundary, so an agency's feed can be added without touching extraction or evaluation code.

## Functional requirements
- **FR-1:** An `evidence-mapper import` command takes a docket ID and a source folder, and runs the **local import adapter** (ADR 0014). It never contacts the network.
- **FR-2:** A source adapter interface defines the normalized record: docket metadata, documents, comments (ID, posted date, comment body text when present) and attachments (ID, comment ID, file, format, and restriction status when the source provides it). Fields a source lacks are optional and marked as absent, not guessed.
- **FR-3:** The freeze step, shared by every adapter, copies the source files as received into `data/raw/<freeze-id>/`, with freeze ID `<docket-id>.v<n>`. It never overwrites or edits an existing freeze; a new import of the same docket gets the next version (ADR 0007).
- **FR-4:** The freeze writes a manifest to `data/manifests/freezes/<freeze-id>.jsonl`: one row per comment, document and attachment, with IDs, SHA-256 hashes, sizes, and exclusions with reasons, plus a header row with the source (adapter name and version, how and when obtained), the posted comment count it was checked against, and the tool version and commit. Manifests hold metadata only.
- **FR-5:** A completeness report compares the import with the docket's posted comment count (from the spec 003 shortlist, or given on the command line). It lists comments that are missing, attachments that are referenced but have no file, files that match no comment, and restricted attachments.
- **FR-6:** Text extraction writes `data/extracted/<freeze-id>/pages.jsonl`: one row per page of each PDF attachment, and one row for each comment body. Each row has a locator (document or attachment ID, page number, and character offsets into that page's normalized text), the normalized text, and the extractor name and version. Normalization follows AM-09: Unicode NFC, collapsed whitespace, PDF de-hyphenation. Every rule is documented in the plan.
- **FR-7:** Pages with no text layer, under spec 003's threshold (≥20 non-whitespace characters), are excluded from `pages.jsonl` and listed in the manifest with the reason. Only **PDF and TXT** attachments are extracted (decided 2026-12-01). Every other format (for example DOCX, DOC, images) is frozen as received but excluded from extraction and listed in the manifest with its format, so the share of unextracted attachments is visible.
- **FR-8:** Source files are untrusted. The import refuses paths outside the source folder (including symbolic links), and records unreadable, encrypted or malformed files as excluded with a reason instead of failing the whole import.
- **FR-8a:** The import accepts a whole docket or a selection of its comments. A selection is recorded in the manifest header as a selection, with how it was made, and the completeness report counts it against the posted total, so it is never presented as the whole docket (SiLab §7.4 item 3).
- **FR-9:** The command is tested against small fixture folders built at test time, with no network access.

## Acceptance criteria
- **AC-1:** Given a fixture folder with comments, PDF attachments and a comment body, when `import` runs, then `data/raw/<docket-id>.v1/` holds the files as received and the manifest lists every item with a SHA-256 hash that matches the stored file.
- **AC-2:** Given an existing `.v1` freeze, when the same docket is imported again, then a `.v2` freeze is written and `.v1` is unchanged, byte for byte.
- **AC-3:** Given a posted comment count higher than the number of comments in the folder, and an attachment referenced without a file, then the completeness report lists the missing comments and the missing attachment, and says the freeze is incomplete.
- **AC-4:** Given a PDF with one text page and one scanned page, then `pages.jsonl` has a row for the text page only, and the manifest lists the scanned page as excluded with its reason.
- **AC-5:** Given extracted page text, when a span is cut from a row by its locator offsets, then it equals the row's normalized text at those offsets, and the normalization rules (NFC, whitespace, de-hyphenation) give the documented result on fixture strings.
- **AC-6:** Given a source folder containing a symbolic link or path that resolves outside it, and a corrupt PDF, then the import doesn't read outside the folder, records both as excluded with a reason, and completes.
- **AC-6a:** Given a DOCX and a TXT attachment, then the TXT text is extracted, and the DOCX is frozen and listed as excluded with its format.
- **AC-7:** The manifest, the completeness report and the logs contain no comment text, attachment text or submitter details (test with sentinel strings).
- **AC-8 (manual):** After DS-01 is decided, importing the lead's download of the primary docket produces a freeze, a manifest and a completeness report, recorded in tasks.md.

## Non-functional requirements
- **Privacy (SP-01, ADR 0011):** comment and attachment text lives only in `data/raw/` and `data/extracted/`, both gitignored. Logs hold IDs, counts, hashes, timings and errors.
- **Security (SP-02):** source files are untrusted data. No file is executed or opened by anything other than the parsers named in the plan.
- **Reproducibility:** importing the same folder twice gives identical hashes and identical `pages.jsonl` contents, apart from timestamps.
- **Portability (D-01):** paths come from settings (`EVIDENCE_MAPPER_DATA_DIR`), with no AWS dependency.
- **Cost:** none. No network calls and no AWS resources.

## Data
Public comments on one EPA docket: comment bodies, PDF attachments (and possibly other formats), and docket and document metadata, downloaded by hand from Regulations.gov. Comment text and attachments are kept internally (DS-07) and never committed. Only manifests (IDs, hashes, counts, reasons) are committed.

## Open questions
- [x] **What does the manual download look like?** *(Answered 2026-12-01 from the development docket's bulk download, inspected for structure only; no comment text was printed.)* The bulk download for EPA-HQ-OW-2017-0010 (Missouri lakes nutrient criteria: 139 posted comments, a 2017 proposed rule, no final rule, no RTC by title) is **one CSV file** with one row per docket item and 60 columns. That docket fails DS-01, so it was first the **development docket** for fitting the adapter. *(Superseded 2026-12-01: the lead chose it as the spike docket, ADR 0015.)*
  - **Rows:** 327 = 1 proposed rule + 139 public submissions + 187 supporting materials. The counts match the API.
  - **Comment bodies are included:** the `Comment` column is filled for all 139 submissions. Bodies run from 12 to 4,981 characters (median 621). The maximum sits just under 5,000, so long bodies may be **truncated**; this needs checking against the API (assumption). The longer content usually sits in attachments.
  - **Attachments are links, not files:** `Attachment Files` holds comma-separated `downloads.regulations.gov` URLs (`<comment-id>/attachment_<n>.pdf`). 27 of 139 comments have attachments, 30 PDFs in all. Supporting materials use `Content Files` instead (106 PDFs, 1 HTM). Because scripted downloads get HTTP 403 (spec 003), attachment files are downloaded by hand and placed next to the CSV.
  - **Campaigns are visible:** `Duplicate Comments` is 1 for 137 submissions (it counts the comment itself) and 57 and 1,101 for two others (subtype "Mass Mail Campaign"). So the 139 posted submissions represent about 1,295 received.
  - **Personal fields:** submitter name, address and organization columns are empty in this export, but `Title` and `Authors` can contain names, and comment bodies can contain anything. The whole CSV is raw comment data: gitignored, never committed, never logged.
  - **Restricted items:** 82 supporting materials are "Copyrighted", with no file links.
- [x] **Whole docket or a selection?** *(Answered 2026-12-01.)* A whole docket is preferred. A reasonable selection of comments from a docket is acceptable when a whole docket isn't available. FR-8a covers both, and a selection is always labeled as one.
- [x] **Which attachment formats are extracted?** *(Answered 2026-12-01.)* PDF and TXT only for now. Other formats are frozen and listed as excluded (FR-7).
- [x] **Text extraction here or in its own spec?** *(Answered 2026-12-01.)* Here.
- [x] **Where does the posted comment count come from?** *(Default set 2026-12-01; the lead may change it.)* In order: the `--posted-count` option if given, then the docket's row in the latest spec 003 shortlist run, otherwise "unknown". When it is unknown, the completeness report says so and checks only the internal consistency (attachments referenced vs files present). The manifest records which source the count came from.

## Related
- ADR 0014 (source adapters), ADR 0007 (fetch once and freeze, refined by ADR 0014), ADR 0011 (data handling), ADR 0008 (near-duplicate collapse), ADR 0009 (Pydantic as schema source of truth).
- Register: DS-01, DS-02, DS-04, DS-05, DS-07, D-02, D-06, AM-09; pre-development task 6.
- Spec 003 (shortlist, hand-download findings, `measure_pdf`), spec 001 (settings, logging).
- SiLab §3.2, §4.7, §7.4.
