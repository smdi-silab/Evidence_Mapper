# Plan 004: Import and freeze a docket

- **Spec:** [spec.md](spec.md)
- **Status:** Draft

## Approach
A docket arrives as a Regulations.gov bulk-download CSV (comment bodies and metadata) plus attachment files downloaded by hand in a browser, because scripted downloads get HTTP 403 (spec 003). Five steps, each a small command or module in the acquisition stage:

1. **Links:** `evidence-mapper attachment-links` reads the CSV and writes a page of clickable attachment links. It is offline.
2. **Download:** the lead clicks the links. The site names each file `<comment-id>_attachment_<n>.<ext>` (seen in spec 003's downloads).
3. **Collect:** `evidence-mapper collect-attachments` moves the docket's files from the Downloads folder into the source folder, matched by name. Nothing is renamed or guessed.
4. **Import and freeze:** `evidence-mapper import` parses the CSV through the **CSV source adapter** into the normalized record (ADR 0014), copies the source files as received into a new versioned freeze, hashes everything, and writes the manifest and the completeness report.
5. **Extract:** the same command extracts normalized per-page text from PDF and TXT attachments and from comment bodies, with locators.

Tests use fixture folders built at run time (a small CSV plus PDFs made with PyMuPDF), with no network. Tests are optional for `pipeline/`, but the spec asks for them (FR-9, AC-1 to AC-7).

## Components affected
- [x] Pipeline: `acquisition/` gains `sources/` (adapter interface and the CSV adapter), `freeze.py` and `text.py`; three new CLI commands
- [x] Data layout: `data/sources/` (ignored) and the `raw/` subfolders; `data/README.md`
- [x] Docs: `docs/architecture.md`, `pipeline/README.md`, `CLAUDE.md` Commands
- [ ] Backend, database, frontend: none (ADR 0002)
- [ ] Infrastructure (AWS): none. No cost.

## Data layout
```
data/sources/<docket-id>/                   IGNORED: what the lead downloaded (working area)
  <any-name>.csv                            the bulk download, exactly one CSV
  attachments/<comment-id>_attachment_<n>.<ext>
  links.html                                written by attachment-links
data/raw/<docket-id>.v<n>/                  IGNORED: the freeze, read-only once written
  source/<csv name>                         the CSV, byte for byte
  files/<comment-id>_attachment_<n>.<ext>   attachments, byte for byte
data/extracted/<docket-id>.v<n>/            IGNORED
  items.jsonl                               normalized record: one row per docket item (holds comment bodies)
  pages.jsonl                               normalized text per page, with locators
data/manifests/freezes/                     TRACKED: metadata only
  <docket-id>.v<n>.jsonl                    header row + one row per item and file
  <docket-id>.v<n>.completeness.md          readable completeness report
```
`data/README.md` currently names `raw/<freeze-id>/api/`. It becomes `source/` (metadata files as received from any source: a CSV now, API JSON later).

## Decisions taken in this plan

### Source adapter interface (FR-2, ADR 0014)
`sources/base.py` defines a `SourceAdapter` protocol: `name`, `version`, `source_files() -> list[Path]` (the files to freeze as received), and `read() -> DocketRecord`. Pydantic models are the schema source of truth (ADR 0009):
- `DocketRecord`: `docket_id`, `items: list[Item]`, `source: SourceInfo` (adapter, version, how obtained, obtained date).
- `Item`: `item_id`, `kind` (`comment`, `document`), `document_type`, `subtype`, `posted_date`, `received_date`, `comment_on`, `duplicate_comments`, `restricted`, `body` (comment text, optional), `attachments: list[AttachmentRef]`. Fields a source lacks are `None`, never guessed.
- `AttachmentRef`: `attachment_id` (`<comment-id>_attachment_<n>`), `comment_id`, `n`, `url`, `format`, and `file` (the matched local path, or `None`).

Only `comment` items' attachments are frozen and extracted. Supporting materials, the proposed rule and any final rule appear as `document` items with metadata only; their files aren't downloaded in this spec. The RTC and final rule are a supplementary reference (SiLab §7.4 item 5) for a later step.

### CSV adapter (fitted to the development docket's download)
- Reads exactly one `*.csv` in the source folder with Python's `csv` module (UTF-8, with a byte-order mark tolerated, and a field size limit of 1 MB). Columns are found **by header name**, and a missing required column fails with its name. Required: `Document ID`, `Docket ID`, `Document Type`, `Posted Date`, `Comment`, `Attachment Files`. The others are optional.
- Every row's `Docket ID` must equal the docket being imported.
- `Attachment Files` is split on commas. Each URL must be on `downloads.regulations.gov` and match `/<comment-id>/attachment_<n>.<ext>`; anything else is recorded as an unparsable reference.
- **Matching files:** a file in `attachments/` matches a reference by exact name `<comment-id>_attachment_<n>.<ext>` (case-insensitive extension). Browser duplicates such as `… (1).pdf` and any other names are listed as unmatched, not guessed.
- **Truncation (assumption to verify in T1):** bodies of 4,990 characters or more are flagged `possibly_truncated` and counted in the report. T1 compares the CSV's and the API's body **lengths** for the longest few comments of the development docket (up to 5 API requests). If the CSV truncates, the plan stops for a decision (for example, an API fill-in step).

### Selection (FR-8a)
`import --comments FILE` takes a file of comment IDs, one per line, and `--selection-note TEXT` says how they were chosen. Without `--comments`, the import is the whole CSV. The header records `selection: {is_selection, note, comment_ids_hash}`, and the completeness report counts the selection against the posted total.

### Freeze (FR-3, FR-4, ADR 0007)
- **Freeze ID** `<docket-id>.v<n>`: `n` is one more than the highest version under `data/raw/` or `data/manifests/freezes/`, so a deleted raw folder can't reuse a published number.
- The freeze is written to a temporary folder next to the target, then renamed into place, so a failed import leaves nothing half-written. Files are copied as received (`shutil.copyfile`, then `chmod 0444`, read-only) and hashed while copying. An existing freeze folder is never opened for writing (AC-2).
- **Manifest rows** (metadata only): the `header` (freeze ID, docket ID, source info, posted count and where it came from, selection, tool version, git commit, created at, normalization version, extractor, counts, completeness summary), then one `source_file` row, one row per `comment` (ID, dates, subtype, `duplicate_comments`, SHA-256 of the body text, body length, `possibly_truncated`), one row per `document` (metadata only), and one row per `attachment` (ID, file name, SHA-256, size, format, status `extracted`/`excluded`/`missing`/`unmatched`, reason, pages total, pages with text, and the excluded page numbers).
- **Never in the manifest:** comment bodies, titles, authors, submitter fields, attachment text. Titles are left out because they often contain the commenter's name (as in spec 003).

### Posted comment count (FR-5, spec default)
In order: `--posted-count N`; then the docket's row in the latest complete spec 003 shortlist run; otherwise `unknown`. The header records which source the count came from.

### Completeness report (FR-5)
Counts with numerators and denominators: comments in the import against the posted count; comments with attachment references; references with a matched file / missing; unmatched files; restricted items; possibly truncated bodies; attachments extracted / excluded by reason; pages with text / total pages. It lists the missing attachment IDs and unmatched file names, and gives a verdict: **complete** (every referenced attachment is present, and the comment count equals the posted count or the import is a labeled selection) or **incomplete** with the reasons (AC-3).

### Text extraction (FR-6, FR-7, AM-09, DS-04)
- **PDF:** PyMuPDF `page.get_text("text")` per page. A page with fewer than 20 non-whitespace characters is excluded with reason `no_text_layer` (spec 003's threshold, an assumption). Encrypted, unreadable or non-PDF content (checked by the `%PDF-` signature) excludes the whole file with a reason.
- **TXT:** decoded as UTF-8, falling back to cp1252 (the encoding is recorded), as one page. Empty files are excluded.
- **Comment bodies:** one row each (`page` 1) when not empty. Short bodies such as "See attached" are kept: the threshold applies only to PDF pages.
- **Other formats** (DOCX, DOC, images, HTM) are frozen and excluded with reason `format_not_extracted:<ext>` (AC-6a).
- **Normalization v1**, applied in this order and recorded as `normalization: "v1"`:
  1. Line endings `\r\n` and `\r` become `\n`.
  2. Unicode NFC.
  3. Soft hyphens (U+00AD) are removed, and non-breaking spaces (U+00A0) become spaces.
  4. **De-hyphenation:** a letter, a hyphen, a line break and a lowercase letter become the two letters joined (`exam-\nple` → `example`). This also joins real compounds split at a line end (`well-\nknown` → `wellknown`), a known, documented cost.
  5. Every run of whitespace, line breaks included, becomes one space, and leading and trailing whitespace is stripped.
- **`pages.jsonl` row:** `freeze_id`, `item_id` (comment ID or attachment ID), `source` (`comment_body`, `attachment`), `page`, `char_start` (0), `char_end` (text length), `text`, `text_sha256`, `extractor` (`pymupdf <version>`, `txt`, or `csv`), `normalization`. A later span locator is `item_id` + `page` + offsets into that row's `text` (DS-04), so AC-5 holds by construction and is tested.

### Untrusted input (FR-8, SP-02)
- The source folder is resolved once, and every file is checked with `lstat`. Symbolic links, and paths that resolve outside the folder, are excluded with reason `outside_source` or `symlink` and never read (AC-6).
- File size cap: 100 MB per file (`--max-file-mb`). Larger files are excluded with reason `too_large` and not copied.
- Malformed PDFs are caught per file and excluded with reason `unreadable`. One bad file never fails the import.
- Nothing is executed. Files are only opened by `csv`, PyMuPDF, and plain text decoding.

### Download helpers
- **`evidence-mapper attachment-links <docket-id> [--comments FILE]`** reads the CSV only (offline) and writes `data/sources/<docket-id>/links.html`: one clickable link per attachment, grouped by comment, with the expected file name and a count. Open it in a browser and click each link; the browser saves each file under the site's name.
- **`evidence-mapper collect-attachments <docket-id> [--from ~/Downloads]`** moves files whose names exactly match an expected `<comment-id>_attachment_<n>.<ext>` for that docket from the given folder into `attachments/`. It never overwrites an existing file, and it prints what it moved, what is still missing, and any near-misses (such as `… (1).pdf`) for a person to check.

## CLI
- `evidence-mapper attachment-links <docket-id> [--source DIR] [--comments FILE]`
- `evidence-mapper collect-attachments <docket-id> [--from DIR] [--source DIR]`
- `evidence-mapper import <docket-id> [--source DIR] [--posted-count N] [--comments FILE --selection-note TEXT] [--obtained-on YYYY-MM-DD] [--max-file-mb 100]`

`--source` defaults to `data/sources/<docket-id>/`. `import` prints the freeze ID, the counts, the completeness verdict and the paths. It exits 0 when a freeze is written (complete or incomplete) and 1 on a usage error (missing CSV, missing required column, docket ID mismatch). No command needs the API key, and none contacts the network.

## Security and privacy
- Comment bodies and attachment text exist only in `data/sources/`, `data/raw/` and `data/extracted/`, all gitignored. Only the manifest and the completeness report are committed.
- Logs hold IDs, counts, hashes, sizes, timings and reasons (SP-01). The AC-7 test runs the CLI with DEBUG logging and checks every committed output, stdout and stderr against sentinel strings in the bodies, titles, authors and PDF text.
- Raw files are read-only after freezing. Corrections become a new version (ADR 0007).

## Testing strategy
| Acceptance criterion | Test(s) | Type |
|---|---|---|
| AC-1 | `test_import.py::test_ac1_freeze_holds_files_as_received_with_matching_hashes` | unit |
| AC-2 | `test_import.py::test_ac2_reimport_writes_v2_and_leaves_v1_unchanged` (hashes every `.v1` byte before and after) | unit |
| AC-3 | `test_import.py::test_ac3_completeness_lists_missing_comments_and_attachments` | unit |
| AC-4 | `test_text.py::test_ac4_scanned_page_excluded_and_listed` | unit |
| AC-5 | `test_text.py::test_ac5_locator_offsets_cut_exact_spans`; `test_ac5_normalization_rules` (NFC, whitespace, soft hyphen, de-hyphenation, `well-known` case) | unit |
| AC-6 | `test_import.py::test_ac6_symlink_outside_and_corrupt_pdf_excluded` | unit |
| AC-6a | `test_import.py::test_ac6a_txt_extracted_docx_excluded_with_format` | unit |
| AC-7 | `test_import.py::test_ac7_no_text_or_submitter_details_in_outputs_or_logs` | unit |
| AC-8 | Manual import of the chosen docket (last task); manifest and report committed | manual |

Also: the CSV adapter on a fixture that mirrors the development docket's 60 columns; a missing required column; docket ID mismatch; `attachment-links` and `collect-attachments` (moves only exact matches, never overwrites, reports near-misses); the selection labels in the header and report; and the posted-count precedence.

## Alternatives considered
- **Scripted attachment downloads with browser-like headers:** would get around a deliberate block. Not done.
- **Matching downloaded files by size or download order:** unnecessary, because the site names files by comment ID; exact names are verifiable and fail loudly.
- **The API for comment bodies:** the CSV already carries them. Kept as a fallback if T1 finds truncation.
- **Downloading supporting materials** (`Content Files`): not needed for comment analysis. The RTC and final rule can be added as reference documents later.
- **Keeping line breaks in normalized text:** preserves layout, but makes exact span matching fragile across extractors. AM-09 asks for collapsed whitespace.

## Risks
- **Truncated comment bodies** in the CSV (the longest is 4,981 characters, near 5,000). T1 checks; if confirmed, a fill-in from the API is needed.
- **The file-naming assumption:** spec 003's hand downloads arrived as `<comment-id>_attachment_<n>.pdf`. If a browser names them differently, `collect-attachments` reports every file as a near-miss and nothing is guessed. The fix is then a rename step, not silent matching.
- **Hand-downloading at scale:** a large docket can have hundreds of attachments. For the spike, attachments for the 60–80 selected comments are enough (`--comments`), with the selection labeled.
- **De-hyphenation joins real compounds** split at a line end. Documented. Span checks (AM-09) compare against this same normalized text, so they stay consistent.
- **The CSV format may differ between dockets** (for example, with submitter columns filled). Columns are read by name, and unknown columns are ignored and never written out.
