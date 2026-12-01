# evidence-mapper (spike pipeline)

The feasibility-spike pipeline for the Regulatory Evidence Mapper. See the repository [README](../README.md) for setup and [spec 001](../specs/001-spike-foundation/spec.md) for what this package covers.

## Commands
- `uv run evidence-mapper config check`: list settings as set or not set (never values).
- `uv run --env-file .env evidence-mapper shortlist`: shortlist candidate EPA dockets from Regulations.gov ([spec 003](../specs/003-docket-shortlist/spec.md)). Read-only; needs `REGULATIONS_GOV_API_KEY`. `--help` lists the options and defaults.

### Shortlist runs
- A run stops cleanly when its request budget (default 800) or the API's rate-limit reserve is reached, writes what finished, and says so. Rerun the same command (about an hour later, once the hourly limit has recovered) to continue: cached responses cost nothing.
- Outputs go to `data/manifests/shortlist/<run-id>/` and hold metadata only. The cache under `data/cache/` holds comment text, is gitignored, and is not a freeze.
- At the default 4 s between requests, an 800-request run takes about 55 minutes.
