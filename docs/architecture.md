# Architecture

> Keep this document current. Update it whenever a spec changes the shape of the system.

## Overview
Regulatory Evidence Mapper turns the public comments on a regulatory docket into source-linked claims, recommendations, evidence links, and proposed relationships. See the SiLab spec ([`specs/Regulatory_Evidence_Mapper_SiLab_Spec.md`](../specs/Regulatory_Evidence_Mapper_SiLab_Spec.md)) §1 and §4.

The project is in its **feasibility spike** ([ADR 0002](decisions/0002-feasibility-spike-first.md)). The system is currently a command-line pipeline that reads and writes files. The web application described under "After the gate" is built only if the spike ends in a "go".

## Spike pipeline (current)
A Python CLI package in `pipeline/` (ADR 0006, proposed). Each stage is a separate module that reads and writes versioned JSONL, so a failure can be traced to one stage.

Package skeleton (spec 001):
- `evidence_mapper/cli.py`: the `evidence-mapper` command (Typer). Subcommands are added by the stage specs.
- `evidence_mapper/config.py`: settings from environment variables only (Pydantic Settings). Missing settings fail only when a command needs them, with the variable's name and never its value.
- `evidence_mapper/log.py`: logging to stderr under SP-01, with a redaction filter for secret settings as a backstop.
- One module per stage: `acquisition`, `extraction`, `canonicalization`, `retrieval`, `classification`, `evaluation`.

Acquisition (`evidence_mapper/acquisition/`, a package since spec 003):
- `regulations_gov.py`: read-only Regulations.gov v4 client. The key goes only in the `X-Api-Key` header to `api.regulations.gov`. A request budget, a minimum interval between requests, a stop at an `X-Ratelimit-Remaining` reserve, and 429 handling (stop or wait) keep it inside the hourly limit. Every 200 response is cached on disk under `data/cache/regulations_gov/`, so a rerun repeats no finished request. A separate download client for `downloads.regulations.gov` never carries the key.
- `shortlist.py`: the docket shortlist in four phases: discover EPA final rules in a date range (with title and subtype exclusions), count posted comments per docket, list documents for dockets in the comment range (final rule present, RTC candidates by title), then sample comments for the top N (attachment formats, restricted and downloadable attachments, `duplicateComments`, text layer).
- `pdf_text.py`: text-layer check with PyMuPDF. Each sampled PDF is downloaded, measured and deleted; only page counts, size and SHA-256 are kept.
- `manual_pdfs.py`: because scripted downloads get HTTP 403, lists the selected PDFs' URLs from the cache (`shortlist-pdfs`) and measures PDFs downloaded by hand (`measure-pdfs`).
- `sources/`: source adapters (ADR 0014). `base.py` holds the normalized `DocketRecord` and the adapter protocol; `csv_export.py` reads a Regulations.gov bulk-download CSV plus attachments downloaded by hand (spec 004).
- `freeze.py`: the freeze shared by every adapter. It copies source files as received (hashed, read-only) into a new `data/raw/<docket-id>.v<n>/`, writes `items.jsonl` and `pages.jsonl` to `data/extracted/`, and a metadata-only manifest and completeness report to `data/manifests/freezes/`.
- `text.py`: per-page text extraction (PDF with PyMuPDF, TXT, comment bodies) and normalization v1 (AM-09). Pages with no text layer are excluded and listed.
- `downloads.py`: browser-download helpers (`attachment-links`, `collect-attachments`), because scripted downloads get HTTP 403.
- `report.py`: writes `shortlist.jsonl`, `summary.md` and `run.json` (metadata only) to `data/manifests/shortlist/<run-id>/`, which is committed as evidence for DS-01.
- Command: `evidence-mapper shortlist` (spec 003). The client becomes the API source adapter when one is needed (ADR 0014).

Split (`evidence_mapper/split/`, spec 005): reads a freeze and never writes to it.
- `text.py`: freeze metadata, clustering text (body, then attachment pages) and exact groups (text hash plus attachment file hashes).
- `minhash.py`: in-house bottom-k MinHash (keyed BLAKE2b, 256-hash sketches) with exact count-ratio pruning.
- `cluster.py`: merges in falling-similarity order with cannot-link pairs from the merge review; cluster IDs and representatives (longest text).
- `sweep.py`, `review.py`, `headings.py`: the threshold sweep report, the merge review (committed decisions, local side-by-side page) and long-attachment headings with the committed sections file (DS-03).
- `strata.py`, `assign.py`: strata from each representative; a seeded 40/60 split per stratum and the annotation order, all from SHA-256 keys of a fixed seed.
- `manifest.py`: `split make` writes the split manifest with exclusive create (the holdout lock, AM-06); `split verify` checks it against the freeze.
- `lookup.py`: `SplitIndex`, the one place later stages learn whether a comment is development or holdout.

Annotation (`evidence_mapper/annotate/`, spec 006): file exchange with Label Studio 1.23.2, which each annotator runs locally (ADR 0017). The pipeline never calls it. Dev sets, and the holdout set `<freeze-id>.holdout` (amendment 2026-12-08, FR-12 to FR-18): one annotator, batches in split order, records under `data/annotations/holdout/`; dev-only commands refuse it.
- `models.py`, `inputs.py`: rubric §6 records and enums (the schema, ADR 0009); the issue list (TX-05, `UNMAPPED` always available); the rubric version and hash; set IDs (`<freeze-id>.<name>`) and paths.
- `tasks.py`: `annotate tasks` builds one task per development representative from the frozen pages (header line per page, DS-03 sections only) and commits a manifest of hashes and page-offset segments.
- `config.py`: `annotate config` generates the Label Studio XML from the enums and the issue list (escaping `Text` tag; evidence fields on the evidence region).
- `ls_import.py`: `annotate import` reads code-point offsets, cuts spans into page locators, checks each exactly against the freeze (AM-09), resolves relations by region label and writes records atomically.
- `match.py`, `agreement.py`: AM-02 matching (Jaccard or containment, pure-Python Hungarian), span F1, field agreement, Cohen's kappa with the Fleiss-Cohen-Everitt interval.
- `adjudicate.py`: `annotate agree1` (disagreement items and a local side-by-side page) and `annotate adjudicate` (the adjudicated set; raw records never change).
- `groups.py`, `pairs.py`: pass 2 groups file with sign-off; pass 3 pairs (all within-issue same-kind pairs plus a seeded cross-issue sample) and the pass 3 import.
- `timing.py`, `report.py`: minutes per page from `lead_time` with the A-05 projection; `annotate agreement` writes the committed report from IDs and numbers only.
- `holdout.py` and the holdout paths in `tasks.py`, `adjudicate.py`, `groups.py`: `tasks --holdout --next N` (batches in split order; rubric v1.1 and issue list v1 locked by hash at the first batch), `adopt` (one annotator's labels as the reference), `batch-log` and `stop` (hours and the stopping point, never raised), `groups-review` (the positive review, with flagged pairs), `timing` (rates and metadata estimates of what is left). Holdout groups, flags and review files stay gitignored; the committed holdout log holds their hashes.

Ingestion (ADR 0014): every source (a manual download, the API, later an agency ETL or data-lake feed) goes through an adapter that produces one normalized docket record. A shared freeze step hashes the files and writes the manifest, recording the source. Downstream stages read only frozen data. Spec 004 builds the local-import adapter first.

```text
Regulations.gov API (read-only)
  -> 1. Docket shortlist          candidate EPA dockets with comment counts, attachment types, RTC availability
  -> 2. Ingest and freeze         source adapter (manual download first, API later) -> files as received, SHA-256, manifest (ADR 0007, ADR 0014)
  -> 3. Text extraction           PyMuPDF; pages with no text layer excluded; page + offset locators
  -> 4. Near-duplicate collapse   MinHash; one representative per cluster, all member IDs kept (ADR 0008)
                                  and the locked development/holdout split (spec 005, AM-06)
     (team) Reference annotation     Label Studio tasks, import, agreement, adjudication (spec 006, AM-03)
  -> 5. Extraction                claims and recommendations with verbatim spans
  -> 6. Canonicalization          group equivalent occurrences
  -> 7. Candidate retrieval       embeddings + issue filters, high recall (ADR 0004)
  -> 8. Pair classification       six spike labels (ADR 0010), with abstention
  -> 9. Evaluation                metrics, error analysis, cost and stability report
```

"RTC" is the agency's response-to-comments document.

| Piece | Where it runs | Notes |
|-------|---------------|-------|
| Source data | Regulations.gov (API v4, or files downloaded by hand) | Public data. The API needs an api.data.gov key from the environment and is throttled to the published rate limits (DS-06). Any source enters through an adapter (ADR 0014); an agency deployment would add its own feed. |
| Frozen dataset | `data/` on the developer machine | Everything is gitignored except `data/manifests/` and the README. Layout (spike only) in [`data/README.md`](../data/README.md). |
| LLM inference | AWS Bedrock (open-weight models) or a local runtime (Ollama/vLLM) | Chosen by configuration through one client interface (ADR 0003, ADR 0005). Claude may be used during the pilot (ADR 0012). |
| Embeddings | Local, CPU (sentence-transformers class) | ADR 0004 (proposed). |
| Annotation | Label Studio, local per annotator (AM-10, ADR 0017) | File import and export only; data folder under gitignored `data/work/`; analytics off. Tooling in spec 006. |

**Bedrock access:** granted 2026-12-02 (D-05); AWS profile `silab`, region us-east-1. Model selection (MI-01) is unblocked and is made on the development set only. MI-04 is moot: development runs on Bedrock.

## Portability
D-01 requires that the app can be hosted on local hardware, not only in AWS. Rules that follow from that:
- Model access goes through the client interface that doesn't depend on the provider. No pipeline code calls Bedrock directly.
- The app reads configuration and secrets from environment variables. In AWS, Secrets Manager injects them. Locally, they come from the shell or a gitignored `.env` passed with `uv run --env-file .env`; the app never reads `.env` itself.
- AWS-specific services (S3, RDS, ECS) are deployment choices kept behind configuration, not dependencies in the app code.
- The local hardware envelope is still unknown (MI-05). It determines the largest feasible model and the cost projection.

## After the gate (provisional, not yet built)
The SiLab spec §4.8 proposes PostgreSQL (optionally pgvector) with relational entity and link tables instead of a graph database, Python processing jobs, and FastAPI query endpoints. Where §4.8 proposes Streamlit for the UI, we use a React + TypeScript app instead (ADR 0013, resolving §9.8). It may use Cytoscape.js for the graph drill-down.

### Local development (after the gate)
Everything runs in Docker Compose:
- `db`: PostgreSQL 16
- `backend`: FastAPI (served by uvicorn) on port 8000
- `frontend`: Vite dev server (React) on port 5173

### Target AWS architecture (after the gate)
| Piece | AWS service | What it does |
|-------|-------------|--------------|
| Frontend hosting | S3 + CloudFront | S3 stores the built frontend files; CloudFront serves them fast over HTTPS. |
| Backend | ECS on Fargate, behind an Application Load Balancer | Runs the FastAPI Docker container without managing servers; the load balancer routes web traffic to it. |
| Container images | ECR | Private registry for the backend's Docker images. |
| Database | RDS for PostgreSQL | Managed Postgres with backups, in private subnets the internet can't reach. |
| Documents | S3 | Original comment files and extracted text (SiLab §4.8). |
| Model inference | Bedrock | Serves open-weight models through an API (ADR 0003). |
| Secrets | Secrets Manager | Database password and other secrets, injected into the backend as environment variables at runtime. |
| Logs and metrics | CloudWatch | Application logs and basic monitoring. |
| Networking | VPC | The private network all of the above lives in. |
| Infrastructure as code | Terraform (AWS provider) | Defines all of the above in code in `infra/`. |
| Terraform state | S3 (with state locking) | Stores Terraform's record of what it has created. Kept remotely, never in the repo. |

To be confirmed in an ADR before the deployment spec is written. A locally hosted deployment would replace these services with their Docker Compose equivalents.

### Terraform state
Terraform keeps a *state file* that maps the code in `infra/` to the real AWS resources it manages. State can contain sensitive values (such as generated passwords), so it is never committed to git. It is stored remotely in an S3 bucket with versioning and encryption enabled, and Terraform's S3 backend state locking (`use_lockfile = true`) prevents two people or processes from changing infrastructure at the same time. The state bucket itself is created once, by hand or by a small bootstrap configuration, before the main configuration is initialized.

## Environments
- **local:** developer machine (spike pipeline now; Docker Compose after the gate)
- **dev:** AWS (to be created; during the spike, Bedrock access only)
- **prod:** AWS or locally hosted (to be decided after the gate)
