# evidence-mapper (spike pipeline)

The feasibility-spike pipeline for the Regulatory Evidence Mapper. See the repository [README](../README.md) for setup and [spec 001](../openspec/changes/archive/2026-11-25-001-spike-foundation/spec.md) for what this package covers.

## Commands
- `uv run evidence-mapper config check`: list settings as set or not set (never values).
- `uv run --env-file .env evidence-mapper shortlist`: shortlist candidate EPA dockets from Regulations.gov ([spec 003](../openspec/changes/archive/2026-12-01-003-docket-shortlist/spec.md)). Read-only; needs `REGULATIONS_GOV_API_KEY`. `--help` lists the options and defaults.

- `uv run evidence-mapper shortlist-pdfs [--docket ID ...]`: list the URLs of the PDFs the latest complete run selected, as `pdf_urls.md` in the run folder. Reads the cache only; no key, no requests.
- `uv run evidence-mapper measure-pdfs`: measure the text layer of PDFs saved by hand under `data/manual_pdfs/<docket-id>/`, and add `manual_text_layer.{json,md}` to the run folder.
- `uv run evidence-mapper attachment-links <docket-id>`: write `data/sources/<docket-id>/links.html`, the attachment links from the bulk-download CSV, to click in a browser ([spec 004](../openspec/changes/archive/2026-12-01-004-import-and-freeze/spec.md)).
- `uv run evidence-mapper collect-attachments <docket-id> [--from DIR]`: move downloaded attachments from `~/Downloads` (or `DIR`) into the source folder, by exact file name.
- `uv run evidence-mapper import <docket-id> [--posted-count N] [--comments FILE --selection-note TEXT]`: freeze the docket into `data/raw/<docket-id>.v<n>/`, extract per-page text into `data/extracted/`, and write the manifest and completeness report to `data/manifests/freezes/`.
- `uv run evidence-mapper split ...`: cluster near-duplicates and lock the development/holdout split ([spec 005](../openspec/changes/archive/2026-12-03-005-cluster-and-split/spec.md)). Offline; no key.
  1. `split sweep <freeze-id>`: clusters at thresholds 0.50 to 0.95, by IDs and scores, to `data/manifests/splits/<freeze-id>.sweep.md`. Choose the threshold from it.
  2. `split review <freeze-id> --threshold T`: pairs within ±0.10 of `T`, side by side in `data/work/splits/<freeze-id>/review-T.html` (local). Mark each pair `same` or `different` in `<freeze-id>.review.json`; `different` keeps the pair apart.
  3. `split headings <freeze-id>`: attachments over 15 pages, with page counts and any table of contents, in `data/work/splits/<freeze-id>/headings.md` (local). Without a table of contents, read the section titles in the PDF. Choose by title only (fallback: the first section after the introduction, up to 15 pages), and enter page ranges and a note in `<freeze-id>.sections.json`.
  4. `split make <freeze-id> --threshold T`: write `data/manifests/splits/<freeze-id>.split<n>.json`. Refuses until every review pair and long attachment is decided, or if `docs/experiment-design.md` has uncommitted changes. Commit the manifest: that commit is the lock.
  5. `split verify <split-id>`: recompute hashes from the freeze and compare; exit 1 on any difference.

### Shortlist runs
- A run stops cleanly when its request budget (default 800) or the API's rate-limit reserve is reached, writes what finished, and says so. Rerun the same command (about an hour later, once the hourly limit has recovered) to continue: cached responses cost nothing.
- Outputs go to `data/manifests/shortlist/<run-id>/` and hold metadata only. The cache under `data/cache/` holds comment text, is gitignored, and is not a freeze.
- `downloads.regulations.gov` refuses scripted downloads (HTTP 403, found in the first live run), so the text-layer check runs on PDFs downloaded in a browser: `shortlist-pdfs`, download, then `measure-pdfs`.
- At the default 4 s between requests, an 800-request run takes about 55 minutes.
