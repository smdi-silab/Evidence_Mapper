# Architecture

> Keep this document current. Update it whenever a spec changes the shape of the system.

## Overview
Regulatory Evidence Mapper turns the public comments on a regulatory docket into source-linked claims, recommendations, evidence links, and proposed relationships. See the SiLab spec ([`docs/Regulatory_Evidence_Mapper_SiLab_Spec.md`](Regulatory_Evidence_Mapper_SiLab_Spec.md)) §1 and §4.

The project is in its **feasibility spike** ([ADR 0002](decisions/0002-feasibility-spike-first.md)). The system is currently a command-line pipeline that reads and writes files. The web application described under "After the gate" is built only if the spike ends in a "go".

## Spike pipeline (current)
A Python CLI package in `pipeline/` (ADR 0006, proposed). Each stage is a separate module that reads and writes versioned JSONL, so a failure can be traced to one stage.

Package skeleton (spec 001):
- `evidence_mapper/cli.py`: the `evidence-mapper` command (Typer). Subcommands are added by the stage specs.
- `evidence_mapper/config.py`: settings from environment variables only (Pydantic Settings). Missing settings fail only when a command needs them, with the variable's name and never its value.
- `evidence_mapper/log.py`: logging to stderr under SP-01, with a redaction filter for secret settings as a backstop.
- One package per stage: `acquisition`, `extraction`, `canonicalization`, `retrieval`, `classification`, `evaluation` (packages since specs 003 and 007).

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
- `holdout.py` and the holdout paths in `tasks.py`, `adjudicate.py`, `groups.py`: `tasks --holdout --next N` (batches in split order; rubric v1.1 and issue list v1 locked by hash at the first batch), `adopt` (one annotator's labels as the reference), `batch-log` and `stop` (hours and the stopping point, never raised; `stop --at adopted --adr NNNN` stops early at the adopted comments and marks later batches withdrawn, which every command then leaves out, FR-26, ADR 0025), `groups-review` (the positive review, with flagged pairs), `timing` (rates and metadata estimates of what is left). Holdout groups, flags and review files stay gitignored; the committed holdout log holds their hashes.
- `review.py` (reviewed-draft amendment 2026-12-10, FR-19 to FR-25, ADR 0024): Claude Code drafts holdout passes 1 and 2 and the lead reviews every item. `draft` turns a labels file (spans by exact quote) into a Label Studio-format draft, imported as `claude-draft` through the normal checks; `retire-import` takes an earlier import out of use (hashes kept); `review` serves a local page (127.0.0.1, session token, nonce CSP) where each Agree, Disagree or Not sure is saved with the item's content hash, so a redrafted item comes back unreviewed; `review-apply` builds the reviewed set and the redraft list; `adopt --reviewed` refuses while anything is unanswered; `batch-log` records the review counts. `review --groups` does the same for pass 2.

Model development on dev (spec 007, experiment design step 5). Every model command is dev-only and runs only on Bedrock or a fake client; nothing in CI calls AWS.
- `models/`: the client interface (ADR 0005). `client.py` has `ModelRequest`, bounded retry with validation (MI-02), and `CallRecord`, which holds IDs, hashes, tokens, timings and errors and never any text (SP-01). `bedrock.py` is the Converse adapter, on demand. `fake.py` gives scripted answers for tests. Also `prompts.py` (prompt files with SHA-256), `prices.py`, `shortlist.py`, `limits.py` (R8a output caps), `cost.py` (the FR-4 estimate and budget gate), `items.py` (how a statement is shown to W, Q, P1 and P2) and `output_schemas.py` (JSON Schema export to `pipeline/schemas/`).
- `extraction/`:
  - `chunk.py`: chunker v1 (6,000 characters, sentence ends).
  - `spans.py`: the AM-09 verifier (exact, ambiguous, fuzzy, rejected).
  - `schemas.py`: `E1Output` and occurrence IDs (ADR 0009).
  - `baseline.py`: variant A's segmenter, boilerplate filter and cue lexicon.
- `canonicalization/`:
  - `embed_cluster.py`: variant A, agglomerative clustering at τ_eq.
  - `whole_list.py`: variant B, the W prompt per (kind, issue) bucket.
  - `pairwise.py`: variant C, the Q prompt on top-M candidate pairs.
  - `merge.py`: union-find with cannot-link and the scope veto.
- `retrieval/`:
  - `embed.py`: `BAAI/bge-small-en-v1.5`, pinned by revision and run locally on CPU (ADR 0004). It needs the optional `embed` extra, and tests use a fake embedder.
  - `topk.py`: embeddings alone, and issue-filtered top K.
- `classification/`:
  - `rules.py`: variant A's rules (τ_eq, τ_r, negation and number mismatch).
  - `pair_prompt.py`: P1 (quotes) and P2 (quotes and scope fields).
  - `scope_check.py`: C's downgrade of a conflict to `INDETERMINATE`.
- `evaluation/`: dev scoring, every figure with its numerator, denominator and Wilson interval (FR-12). It covers extraction (reusing `annotate.match`), canonical pairwise precision and recall, weighted Recall@K, pair labels, and the challenge set (FR-14).
- `runs/`: the `evidence-mapper run` commands.
  - **Checks before any call, in order:** `guard.py` refuses holdout comments (FR-3, no override); `design.py` refuses a dirty or unfrozen experiment design; then the cost estimate and the per-phase budget gate (`budget.v1.json`, a $30 ceiling for step 5).
  - **Stage runs:** `e1.py`, `canon.py`, `pairs.py`, `baseline.py` and `retrieve.py`. Each writes a committed manifest (`manifest.py`, FR-5) and a gitignored score report (`report.py`), whose hash goes in the manifest.
  - **Selection and freeze:** `select.py` applies rules R1 to R7 and appends to `selections.json`. `freeze.py` writes `frozen-<name>.json`, hashing every file the configuration names. Loading the freeze re-checks those hashes (AC-8).
  - **Pilot check:** `pilot.py` is the FR-16 check. It refuses unless the configuration built from the code matches the freeze (AC-11), and it runs once.
- **Committed:** prompts in `pipeline/prompts/<id>/v<n>.md` and lexicons in `pipeline/lexicons/`, which hold no comment text. Also, in `data/manifests/runs/`: the price file, shortlist, budget, output limits, challenge manifest, run manifests, `selections.json`, `frozen-step5.json` and `pilot-step5.json`.
- **Gitignored:** model outputs, call records and score reports, all under `data/work/runs/<run-id>/`.
- **Who sees what (ADR 0022 item 9):** the terminal and the lead see IDs, costs, call counts and hashes, never scores.
- **The step 5 freeze (2026-12-10):**

  | What | Frozen value |
  |---|---|
  | Model | Qwen3 32B (ADR 0023) |
  | Prompts | E1 v1, W v1, Q v2, P1 v1, P2 v1 |
  | Variant A | lexicon v1, τ_eq 0.85, τ_r 0.70 |
  | Variant C | M = 10 |
  | Retrieval | K = 20 |
  | Run settings | temperature 0, reasoning effort `low` |

  Step 7 runs the variants on the holdout from this file unchanged.

Holdout runs and gate scoring (specs 008 and 009, experiment design steps 7 and 9):
- `runs/holdout.py` and `holdout_cli.py`: `run holdout ...` runs each frozen variant and ablation once on the adopted holdout comments. Each run refuses a changed frozen configuration, a dirty tree or a comment that isn't adopted, and is recorded in `data/manifests/runs/holdout-step7.json`. `c-p2` (spec 009) runs C's P2 on the drawn pass 3 pool.
- `evaluation/gate_inputs.py`: `gate check` loads every scoring input and checks it against its committed hash (FR-1).
- `evaluation/gate_scores.py` and `gate_engineering.py`: holdout scores for extraction, canonicalization, retrieval, relationships and rarity, plus validity, stability, cost and coverage rows. Every figure carries its numerator and denominator.
- `evaluation/uncertainty.py`: dependence-adjusted Wilson intervals (DEFF, n_eff and the fallbacks), the bootstrap and concentration.
- `evaluation/verdict.py`: the experiment design §8.1 rows, readings and verdicts, and the §8.3 outcome.
- `evaluation/judgments.py`: blind judgment tasks for the judging agent (`docs/gate-judging-agent.md`), import, the lead's local review page for the "no" answers, and adoption (ADR 0027).
- `evaluation/gate_report.py` and `gate_cli.py`: `gate score` writes the committed `data/manifests/gate/scorecard.v1.json` (counts, intervals and hashes; never overwritten, so a rerun writes v2). `gate report` regenerates the marker blocks in `docs/gate-report.md`, and `--check` fails on any run of 30 characters shared with holdout text, outputs or labels (AC-9). No model calls.

G0, the unit gate (iteration 2, change `g0-unit`; being built). It measures which unit (U1 atomic, U2 sentence-anchored atomic, U3 sentence, U4 passage) readers agree on, a person agrees with, and Qwen3 32B outputs validly. It changes no pipeline stage. Package `evidence_mapper/evaluation/g0/`, CLI group `evidence-mapper g0`:
- `guard.py`: the check every command runs first (dev30, the pilot comments for smoke runs, the fallback-2 fresh set; nothing else). `grid.py`: the fixed grids (U2 and U3 sentences, U4 passages of whole sentences up to 800 characters) and the anchor order. `freeze.py`: the G0 freeze manifest and its check. `tasks.py`: the reader task files. `reads.py`: reader label schemas and import. `validity.py`: Qwen3 32B validity runs. `anchor.py`: the lead's local labeling page. `score.py`: agreement, anchor gap, resolution lost, shuffle baseline and bootstrap. `cli.py`: the commands.
- **Commands, in order:** `g0 grid`, `g0 anchor-order`, `g0 tasks`, `g0 freeze`, `g0 anchor`, `g0 import`, `g0 validity`, `g0 score`. Every command refuses a comment outside dev30, the 23 pilot comments (smoke runs only) and the fallback-2 fresh set. Once the freeze exists, scored commands refuse a changed configuration. `g0 score` refuses until the anchor is complete.
- **Committed:** in `data/manifests/g0/`, `<set-id>.grids.json` (unit IDs and offsets, no text), `anchor.json`, `frozen.json` (exclusive create; committing it is the freeze), `reads.json` (hashes, counts, model IDs) and `scorecard.json`. Validity run manifests go to `data/manifests/runs/`.
- **Gitignored:** reader task files in `data/work/g0/<set-id>/tasks/<unit>/`, the lead's labels in `data/work/g0/anchor/lead.json`, reader labels under `data/work/g0/`, and model outputs in `data/work/runs/<run-id>/`.

G0b, the acceptability anchor (iteration 2, change `g0b-acceptability`; being built). It measures, at memoryless U2, how often the lead disagrees with a Claude reader's labels or finds one missing (D), and measures A and V again. It changes no pipeline stage. Package `evidence_mapper/evaluation/g0b/`, CLI group `evidence-mapper g0b`. It imports from `evaluation/g0/` and edits none of G0's frozen files:
- **Reused from G0:** `grid.py` (`comment_grid()`, unchanged), the task file format (`tasks.py`), the U2 reader schema and grid checks (`reads.py`), the validity runs and spend guard (`validity.py`, with two backward-compatible keyword parameters: `expected_prompt` and `naming`), the local page server (`anchor.py`), U2 matching, the bootstrap and the shuffle baseline (`score.py`), and the freeze pattern (`freeze.py`).
- **Modules:** `guard.py` (dev30 for A and V; the 23 pilot comments for smoke runs only; the anchor pool, the 91 dev clusters in neither dev30 nor task10 a to d; the holdout refused by name). `anchor_set.py` (the anchor rule: strata, cuts and the cut grid). `tasks.py` (reader task files in G0's format, pointing to `reader-u2m.md`). `constants.py` (review wording, reason list, seeds, thresholds). `freeze.py`. `validity.py` (G0b's run naming, its $1 and 300-attempt ledger, the repeat-run check). `review.py` (the lead's review page). `score.py` (A, V and D). `cli.py`.
- **Commands, in order:** `g0b anchor-order`, `g0b grid`, `g0b tasks --set {dev30,anchor}`, `g0b freeze`, `g0b import`, `g0b validity`, `g0b review`, `g0b score`. Once the freeze exists, scored commands refuse a changed configuration or a dirty tree.
- **Committed:** in `data/manifests/g0b/`, `anchor.json` (sentence counts, strata, the chosen comments and cuts; no text), `anchor.grids.json` (unit IDs and offsets, no text), `frozen.json` (exclusive create; committing it is the freeze), `reads.json` (hashes, counts, model IDs) and `scorecard.json`. Validity run manifests go to `data/manifests/runs/`. Instructions: `docs/g0b/reader-u2m.md` and `docs/g0b/lead-review.md`; prompt `pipeline/prompts/g0-u2/v2.md`.
- **Gitignored:** reader task files in `data/work/g0b/<set>/tasks/`, reader labels under `data/work/g0b/`, the lead's review in `data/work/g0b/anchor/review.json`, and model outputs in `data/work/runs/<run-id>/`.

G1r, the lead's review of Qwen3 32B (iteration 2, change `g1r-qwen-review`; archived 2026-12-23, GO: D = 1/181). It measures D, how often the lead disagrees with or adds to Qwen3 32B's memoryless U2 propositions from G0b's run `run-20261219T030906Z-g0b-qwen3-32b-u2m-run1`, on dev30's 28 shorter comments (all but -0313 and -0338). It makes no model calls and changes no pipeline stage. Package `evidence_mapper/evaluation/g1r/`, CLI group `evidence-mapper g1r`:
- **Reused from G0 and G0b:** G0's dev30 grids and U2 `Σ min` matching (`g0/score.py`, for run agreement); G0b's review page (`g0b/review.py`, with the review file's path and the page's help line, title and wording made parameters, and its navigation fixed: → marks the comment done once every proposition is marked, and the progress line links the comments not yet done), its D scoring (`g0b/score.py`'s `comment_d` and `d_interval`) and its split guard (`g0b/guard.py`). The freeze pattern is G0's and G0b's.
- **Modules:** `constants.py` (page wording copied from G0b, reasons, run IDs and input hashes, the excluded comments, D's definition, seed 20261224, the threshold and minimums). `labels.py` (the run's outputs as the review's `ReaderLabels`). `freeze.py`. `score.py` (D, the Missing rate and run agreement). `cli.py`.
- **Commands, in order:** `g1r freeze`, `g1r review`, `g1r score`. `review` and `score` refuse unless `frozen.json` is committed and unchanged and the configuration equals it; `score` also refuses a dirty tree or an incomplete review.
- **Committed:** in `data/manifests/g1r/`, `frozen.json` (exclusive create; committing it is the freeze) and `scorecard.json` (counts, ratios, hashes and minutes open; no text). Instructions: `docs/g1r/lead-review.md`, with the rules in `docs/g0b/reader-u2m.md`.
- **Gitignored:** the lead's review in `data/work/g1r/review.json`, and the model outputs it reads in `data/work/runs/<run-id>/g0-outputs.json`.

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
| LLM inference | AWS Bedrock (open-weight models, on demand) or a local runtime (Ollama/vLLM, not built yet) | Chosen by configuration through one client interface (ADR 0003, ADR 0005). The spike's model is Qwen3 32B (ADR 0023). Claude may be used during the pilot (ADR 0012). |
| Embeddings | Local, CPU (sentence-transformers class) | ADR 0004. |
| Annotation | Label Studio, local per annotator (AM-10, ADR 0017) | File import and export only; data folder under gitignored `data/work/`; analytics off. Tooling in spec 006. |

**Bedrock access:** granted 2026-12-02 (D-05); AWS profile `silab`, region us-east-1. Model selection (MI-01) was made on the development set only: Qwen3 32B (ADR 0023). MI-04 is moot: development runs on Bedrock.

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
