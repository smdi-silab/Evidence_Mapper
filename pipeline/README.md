# evidence-mapper (spike pipeline)

The feasibility-spike pipeline for the Regulatory Evidence Mapper. See the repository [README](../README.md) for setup and [spec 001](../specs/001-spike-foundation/spec.md) for what this package covers.

## Commands
- `uv run evidence-mapper config check`: list settings as set or not set (never values).
- `uv run --env-file .env evidence-mapper shortlist`: shortlist candidate EPA dockets from Regulations.gov ([spec 003](../specs/003-docket-shortlist/spec.md)). Read-only; needs `REGULATIONS_GOV_API_KEY`. `--help` lists the options and defaults.

- `uv run evidence-mapper shortlist-pdfs [--docket ID ...]`: list the URLs of the PDFs the latest complete run selected, as `pdf_urls.md` in the run folder. Reads the cache only; no key, no requests.
- `uv run evidence-mapper measure-pdfs`: measure the text layer of PDFs saved by hand under `data/manual_pdfs/<docket-id>/`, and add `manual_text_layer.{json,md}` to the run folder.

### Shortlist runs
- A run stops cleanly when its request budget (default 800) or the API's rate-limit reserve is reached, writes what finished, and says so. Rerun the same command (about an hour later, once the hourly limit has recovered) to continue: cached responses cost nothing.
- Outputs go to `data/manifests/shortlist/<run-id>/` and hold metadata only. The cache under `data/cache/` holds comment text, is gitignored, and is not a freeze.
- `downloads.regulations.gov` refuses scripted downloads (HTTP 403, found in the first live run), so the text-layer check runs on PDFs downloaded in a browser: `shortlist-pdfs`, download, then `measure-pdfs`.
- At the default 4 s between requests, an 800-request run takes about 55 minutes.
