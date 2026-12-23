# Regulatory Evidence Mapper: Instructions for Claude

## Project
Regulatory Evidence Mapper is an AI-assisted accelerator being built on spec for the Synectics Innovation Lab (SiLab). It is for people who review public comments in federal regulatory rulemaking, and could also serve state and local consultations (zoning, transportation, parks). It ingests public docket materials, starting with EPA dockets from Regulations.gov. From them it extracts atomic factual **claims** and policy **recommendations**, groups equivalent occurrences into canonical propositions, links each one to the evidence the commenter actually supplied, and proposes typed relationships such as conflicts and qualifications. Every output stays linked to its source passage. It never judges whether a comment is true or persuasive.

**Current phase:** the Argument Relationship Feasibility Spike ([ADR 0002](docs/decisions/0002-feasibility-spike-first.md)). This is a small, reproducible pipeline evaluated against team-created annotations, ending in a go, narrow, or stop decision. The web application comes only after a "go".

**Baseline documents:**
- [`docs/Regulatory_Evidence_Mapper_SiLab_Spec.md`](docs/Regulatory_Evidence_Mapper_SiLab_Spec.md): the SiLab spec, the project baseline. "SiLab §n" refers to its sections.
- [`docs/decision-register.md`](docs/decision-register.md): decisions to settle before and during the spike, with their status.

## Stack
**Spike (now):**
- **Language and tooling:** Python 3.12, Pydantic v2, pytest. Dependency management with `uv`. Lint/format with `ruff`.
- **Pipeline:** CLI package in `pipeline/` with JSONL artifacts and a hashed manifest (ADR 0006, proposed).
- **Models:** open-weight only, developed on AWS Bedrock and runnable on local hardware without code changes (ADR 0003). Called only through a client interface that doesn't depend on the provider (ADR 0005). Claude may also be used during the pilot (ADR 0012). The spike's model is Qwen3 32B on Bedrock, frozen in `data/manifests/runs/frozen-step5.json` (ADR 0023).
- **Infrastructure:** Terraform (HCL) with the AWS provider, in `infra/`. State is stored remotely in S3 with state locking, never in the repo.

**After the gate (provisional, ADR 0001):** FastAPI, SQLAlchemy 2.x, Alembic, PostgreSQL 16 (Docker locally, Amazon RDS in AWS), React + TypeScript (strict) frontend built with Vite and tested with Vitest (ADR 0013), and Docker Compose for local dev.

**Portability:** the app may need to be hosted outside AWS (D-01). Keep AWS-specific services behind configuration or adapters, so the same code runs locally and in AWS.

## Repo layout
```
CLAUDE.md            this file
openspec/            OpenSpec (ADR 0029)
  config.yaml        default schema (gate), project context, rules, archive guidance
  schemas/gate/      the gate schema and its templates
  specs/             capability specs: how the system behaves now (created by the first change that touches each)
  changes/           changes in flight, one folder each
    archive/         finished changes; specs 001 to 009 in the pre-OpenSpec spec/plan/tasks format
.agents/skills/      OpenSpec skills for Claude Code (.claude/skills/ links to them); refresh with `openspec update`
scripts/             repo checks (check_gate_archive.py)
docs/
  Regulatory_Evidence_Mapper_SiLab_Spec.md   project baseline ("SiLab §n")
  roadmap.md         what comes next, in what order, and the result of each finished item
  architecture.md    current system architecture (keep up to date)
  decision-register.md  living register of spike decisions and their status
  decisions/         Architecture Decision Records (ADRs)
pipeline/            spike: Python CLI package, one module per pipeline stage, tests
spikes/              exploratory throwaway code, one folder per question (see Testing policy)
data/                spike data: raw and extracted data gitignored; manifests committed
infra/               Terraform configuration (.tf files, .terraform.lock.hcl committed)
backend/             after the gate: FastAPI app, Alembic migrations, backend tests
frontend/            after the gate: React app and frontend tests
```

## How we work: OpenSpec
We use [OpenSpec](https://github.com/Fission-AI/OpenSpec) 2.4.1 (ADR 0029). A change lives in `openspec/changes/<name>/`. Capability specs in `openspec/specs/` describe how the system behaves now. Project context and rules are in `openspec/config.yaml`. In Claude Code the workflow steps are skills: `/openspec-explore`, `/openspec-new-change`, `/openspec-continue-change`, `/openspec-propose`, `/openspec-apply-change`, `/openspec-verify-change`, `/openspec-update-change`, `/openspec-sync-specs` and `/openspec-archive-change`.

**Flow:** explore → new change → proposal → (gate) → specs → design → tasks → review → apply → results → archive.

**Roadmap:** [`docs/roadmap.md`](docs/roadmap.md) holds the work that hasn't started, its order and dependencies, and the result of each finished item. OpenSpec holds the rest.
- **Before proposing** a change (`/openspec-propose`, `/openspec-new-change`): read `docs/roadmap.md`. Propose the first item in Now whose dependencies are Done, unless the lead names a different one. If the request isn't on the roadmap, say so and offer to add it.
- **When archiving** (`/openspec-archive-change`): in the same commit, move the item to Done with a one-line result (for a gate, the decision recorded in `results.md`), then update every item that depended on it. If a gate failed and took its fallback, rewrite the affected Next items and flag the change to the lead.

**Schemas:** gates use the default `gate` schema (proposal → gate → specs → design → tasks → results). Non-gate changes (tooling, docs, imports, training code) are created with `--schema spec-driven` (proposal → specs → design → tasks).

1. **No code without a change** (except exploratory spikes in `spikes/`; see [Testing policy](#testing-policy)). Use `/openspec-explore` while the question is still open; it writes no artifacts. Then `/openspec-new-change` (or `openspec new change <name>`), and `/openspec-continue-change` to write **one artifact at a time**, so the lead reviews each before the next. Use `/openspec-propose`, which writes them all at once, only when the lead asks.
2. **Read before you write.** Before changing code, read the change's artifacts and the capability specs it touches (`openspec show <name>`). If a request isn't covered by a change, say so and offer to start one or update one.
3. **The proposal and the specs are the what and why, and the lead owns them.** Do not change requirements, scenarios, thresholds or acceptance criteria without asking. Propose changes instead. The proposal cites the register IDs and ADRs it depends on.
4. **`gate.md` is written before any scored run** (gate changes). Its thresholds, stop criteria and fallback are the lead's to set. After the first scored run they change only through a new ADR. A gate that only measures sets `skip_specs: true` in its `.openspec.yaml` instead of inventing a requirement.
5. **`design.md` is the how and `tasks.md` is the checklist.** Draft them, then stop for review: the lead reads the change, and `openspec status --change <name>` and `openspec validate <name> --strict` pass. Implement only after approval.
6. **Apply** (`/openspec-apply-change`): work through `tasks.md` in order, one task at a time. Mark each `[x]` when done. Commit after each task or small logical group.
7. **If reality disagrees with the docs, stop.** When implementation shows an artifact is wrong or incomplete, flag it and agree on a change before continuing, then update the artifacts (`/openspec-update-change`).
8. **`results.md` comes after the runs** (gate changes): run IDs, manifest hashes, cost, measured counts with numerators and denominators, a verdict per metric (experiment design §8.2), and the gate decision. Never holdout text.
9. **Verify, then archive** (`/openspec-verify-change`, `/openspec-archive-change`). Archiving merges the change's delta specs into `openspec/specs/`. A gate change is archived only when `results.md` has a gate decision; CI enforces this with `scripts/check_gate_archive.py`.
10. **Record significant decisions** as ADRs in `docs/decisions/` (copy `_template.md`, next number). If the decision comes from the register, update the register's status and "Captured in" column in the same change.
11. **Test the acceptance criteria** (each requirement's scenarios). See [Testing policy](#testing-policy).

Specs 001 to 009 are archived in `openspec/changes/archive/` in their old spec/plan/tasks format. Their history is kept, and they are read, never edited.

## Testing policy
**Spikes** are exploratory code written to answer one specific question.
- They live in `spikes/NNN-short-name/`, with a `README.md` that states the question and, when the spike is finished, the answer.
- Tests are not required for spikes.
- Spike code is never imported by or copied into `backend/` or `frontend/`. If we keep an idea from a spike, it gets a spec and is rebuilt properly, with tests.

**Feasibility spike code** in `pipeline/` still follows the spec process, but tests are not required. It just needs to work.

**All code in `backend/`, `frontend/`, and `infra/` needs tests:**
- Every acceptance criterion (AC-n) has at least one test, with the AC ID in the test name or docstring.
- **Backend:** pytest. Unit tests for logic. Integration tests for API endpoints and database access, run against a real Postgres (the Docker Compose database), not mocks.
- **Frontend:** Vitest and React Testing Library, for components and the API client.
- **Infrastructure:** `terraform fmt -check`, `terraform validate`, and a reviewed `terraform plan` count as the checks.

**For code that requires tests:**
- A task in `tasks.md` is not done until its tests pass.
- A bug fix starts with a test that reproduces the bug.
- Every `plan.md` fills in the Testing strategy table, mapping each AC to its tests.

## Feasibility-phase guardrails
- **What's binding.** Only *Decided* register entries and *Accepted* ADRs are binding. *Proposed* ADRs are recommendations. Don't treat them as settled. If a task depends on one, say so and ask.
- **Who does what (D-04).** Claude in chat produces design artifacts (rubric, experiment design) and analyzes results. Claude Code builds the repo, acquires data, and runs models.
- **Don't redefine the semantics.** Don't silently change the claim and recommendation semantics (SiLab §4.4), the evidence-status taxonomy (§4.6), or the six spike pair labels (§7.5, ADR 0010). Propose changes instead. Generated relationships are proposals, never verified facts.
- **Frozen data.** Never re-fetch, edit, or overwrite frozen raw data during the spike (ADR 0007). Corrections go into a new, versioned freeze. Never commit raw comment data or attachments.
- **Holdout.** Never read or use holdout comments or their labels when developing prompts, thresholds, or rubrics (AM-06).
- **What counts toward the gate.** Results from interim models (before Bedrock access), from Claude, or from synthetic cases never count toward the gate, and are reported separately (MI-04, ADR 0012, SiLab §7.8).
- **Where comment data may go (ADR 0012).** Local runtimes, AWS Bedrock, and Claude. Any other hosted model API needs approval first.
- **Logging (SP-01).** Log IDs, hashes, token counts, timings, and errors. Never log full comment text, prompts containing it, or model outputs.
- **Prompt injection (SP-02).** Comment text is untrusted data. Put it in clearly delimited data blocks, give the model no tools, validate every output against the schema, and verify every quoted span against the source.
- **Secrets (SP-04).** Never read, print, or commit `.env` files, API keys, or credential files. The api.data.gov key and AWS credentials come from the environment.
- **Claims about quality.** Every claim about quality must come from measured outputs, with numerators and denominators. Mark assumptions as assumptions.

## Git
- Work on a branch per spec: `feat/NNN-short-name`. Don't commit directly to `main`.
- Small commits with clear messages, e.g. `feat(001): add health check endpoint`.
- Ask before pushing, merging, or rewriting history.
- Never commit secrets, credentials, or `.env` files.

## AWS safety rules
- The developer is new to AWS. When introducing an AWS service or concept for the first time, explain briefly what it is and why it's needed.
- **Never run commands that create, change, or delete AWS resources or Terraform state without explicit approval in the current session.** This includes `terraform apply`, `terraform destroy`, `terraform import`, any `terraform state` command that changes state (`mv`, `rm`, `push`, `replace-provider`), and any `aws` command that creates, updates, puts, or deletes. Enabling Bedrock model access and requesting quota changes count too.
- These are fine without asking: `terraform fmt`, `terraform validate`, `terraform init`, `terraform plan`, and read-only `aws` commands (`describe`, `list`, `get`, `aws sts get-caller-identity`).
- Always show `terraform plan` output and summarize it (what will be created, changed, and destroyed) before proposing an apply.
- Terraform state lives in a remote S3 backend with state locking. Never commit state files or `.tfvars` files containing real values; commit only `*.tfvars.example`.
- Never hardcode credentials. Use the AWS profile in `AWS_PROFILE`. Application code reads secrets from environment variables. In AWS, those are injected from AWS Secrets Manager, so the same code runs locally.
- Prefer the smallest, cheapest resource sizes in dev, and point out anything that costs money while idle. Point out Bedrock token costs before large model runs.

## Conventions
- **Python:** type hints everywhere; `ruff` clean.
- **Pipeline (spike):** one module per stage (acquisition, extraction, canonicalization, retrieval, classification, evaluation), so failures can be traced to a stage (SiLab §10). Pydantic models are the schema source of truth (ADR 0009). Every output records the model, prompt version, run ID, and source locators (SiLab §4.7).
- **Config:** settings from environment variables (Pydantic Settings); `.env.example` documents every variable.
- **After the gate:** FastAPI routers grouped by domain under `backend/app/api/`, with API routes versioned under `/api/v1`. Database schema changes go only through Alembic migrations, never by hand. Frontend API calls go in a dedicated client module, not scattered through components.

## Commands
- OpenSpec (standalone binary in `~/.local/bin`, no Node needed; install with `curl -fsSL https://openspec.dev/cli/install.sh | sh`, or `npm install -g @fission-ai/openspec` with Node 22.20.0 or later): `openspec new change <name>` (gate) or `openspec new change <name> --schema spec-driven` (build), `openspec status --change <name>`, `openspec instructions <artifact> --change <name>`, `openspec show <name>`, `openspec list` (`--specs` for capabilities), `openspec validate --all --strict`, `openspec schema validate gate`, `openspec archive <name>`. `openspec update` refreshes the skills after an upgrade.
- Gate archive check: `python3 scripts/check_gate_archive.py`
- Pipeline setup: `cd pipeline && uv sync`
- Pipeline tests: `cd pipeline && uv run pytest`
- Pipeline lint: `cd pipeline && uv run ruff check .`
- Pipeline format check: `cd pipeline && uv run ruff format --check .` (`uv run ruff format .` to fix)
- Pipeline CLI help: `cd pipeline && uv run evidence-mapper --help`
- Import and freeze a docket (spec 004; no key, no network): put the bulk-download CSV in `data/sources/<docket-id>/`, then `cd pipeline && uv run evidence-mapper attachment-links <docket-id>` (writes `links.html` to click), `uv run evidence-mapper collect-attachments <docket-id>` (moves files from ~/Downloads by exact name), and `uv run evidence-mapper import <docket-id>` (freeze to `data/raw/<docket-id>.v<n>/`; manifest and completeness report in `data/manifests/freezes/`).
- Cluster and split a freeze (spec 005; offline): `cd pipeline && uv run evidence-mapper split sweep <freeze-id>` (choose a threshold), `split review <freeze-id> --threshold T` (decide pairs in `data/manifests/splits/<freeze-id>.review.json`), `split headings <freeze-id>` (enter page ranges in `<freeze-id>.sections.json`), `split make <freeze-id> --threshold T` (commit the manifest: the holdout lock), `split verify <split-id>`. Review pages and headings go to the gitignored `data/work/`.
- Annotation (spec 006; offline, dev comments only; Label Studio 1.23.2 per `docs/annotation-setup.md`): `annotate tasks <split-id> <comment-id>... --set <name> --issues data/manifests/issues/issues.v1.json`, `annotate config --issues ...`, `annotate import <export> --set <set-id> --pass {1,3} --annotator <name>`, `annotate agree1 <set-id> --a A --b B`, `annotate adjudicate <set-id>`, `annotate groups <set-id> --proposer A`, `annotate groups-signoff <set-id> --reviewer B`, `annotate pairs <set-id> --seed N [--max-pairs N]`, `annotate agreement <set-id>` (committed report). Text goes only to `data/work/` and `data/annotations/`.
- Holdout annotation, reviewed drafts (spec 006 FR-12 to FR-25; ADR 0024; see `docs/annotation-setup.md` §7): Claude Code builds batches (`annotate tasks <split-id> --holdout --set holdout --next N --issues .../issues.v1.json`), writes the labels file `data/work/annotation/<set-id>/drafts/labels.json` (rubric v1.1, spans by exact quote), runs `annotate draft <set-id>` and `annotate import <draft> --set <set-id> --pass 1 --annotator claude-draft --replace`. The lead reviews with `annotate review <set-id> --batch N` (a local page; every click saved). Then `annotate review-apply <set-id>` (reviewed set and `drafts/redraft.json`; Claude Code redrafts, lists the handled keys in `drafts/handled.json`, re-imports, and the lead reviews again), `annotate batch-log <set-id> --batch N --hours H` (the lead's review hours), `annotate adopt <set-id> --reviewed`. Also `stop` (`--at adopted --adr NNNN` stops early at the adopted comments and withdraws later batches, FR-26, ADR 0025; the holdout stopped at 20 on 2026-12-10), `timing`, `retire-import`, and for pass 2 `groups --proposer claude-draft`, `review <set-id> --groups`, `groups-review --reviewer <lead>`. Claude Code may read holdout text **for drafting and redrafting only**: it never changes a file `frozen-step5.json` lists, never uses holdout text or labels for development, and never passes holdout text to Claude (chat). Holdout pass 3 (pairs, ADR 0026): a fresh Claude Code agent labels every pair, blind to variant and stratum; the lead reviews only the positive labels (`DIRECT_CONFLICT`, `PARTIAL_OR_QUALIFIED_CONFLICT`, `EQUIVALENT`). Spec 008 (done 2026-12-11): step 7 runs `run holdout {c --run N, a, b-w, ablation-1, ablation-4 --model M, b-p1} <split-id> --budget-usd X` (each once; refuses a changed frozen configuration, a dirty tree or a comment that isn't adopted; `--estimate-only`; record in `data/manifests/runs/holdout-step7.json`), then `annotate pool <split-id> --seed N`, `annotate pass3-tasks <split-id> --seed N` (blind slices; agents follow `docs/pass3-labeling-agent.md`), `annotate pass3-import <set-id> --labels F... --annotator {claude-draft,claude-draft-2}`, `annotate review-pairs <set-id>` (the lead), `annotate pass3-log <set-id> --hours H`, `annotate pass3-adopt <set-id>`. `annotate pairs` still refuses holdout sets.
- Model development on dev (spec 007; dev comments only, holdout refused with no override; every Bedrock command needs `uv run --env-file .env` and an approved `--budget-usd`, prints its estimate first and refuses over budget): `models list` and `models access-check <model-id>...` (read-only), `models shortlist`, `models smoke` and `models smoke-stages` (T15, T16), `models embed-download` (once; needs `uv sync --extra embed`), `models schemas`. Runs: `run estimate {e1,w,q,pairs} <split-id> ...` (no call), `run e1 <split-id> --model M --prompt e1@vN --phase P --budget-usd X`, `run canon {w,q} <split-id> --model M --prompt ...`, `run pairs <split-id> --model M --version N`, `run baseline`, `run baseline-tune`, `run canon-r6`, `run retrieve` (no model calls; all four need the embed extra, as does `run canon q`), `run challenge`, `run select <R1..R7> --run <run-id>...` (appends to `selections.json`). Manifests go to `data/manifests/runs/`, outputs and score reports to gitignored `data/work/runs/<run-id>/`. Terminal output and messages to the lead hold run IDs, costs, call counts and hashes, never dev scores (ADR 0022 item 9).
- Step 5 freeze and pilot check (spec 007 FR-15, FR-16): `run freeze <name> --draft <file>` (exclusive create; committing it is the freeze; done: `step5`), `run pilot-check <name> <split-id> --budget-usd X` (`--estimate-only` for checks and estimate; refuses a configuration unlike the freeze, and runs once; done 2026-12-10). After the freeze, never edit a file `frozen-step5.json` lists (prompts, lexicon, prices, output limits, `selections.json`, issue list, rubric, challenge set): step 7 refuses a changed configuration.
- Gate scoring and report (spec 009, step 9; no model calls; `score` needs the embed extra): `gate check <split-id>` (hash-check every input), `gate judge-tasks <split-id> --seed N` (blind tasks; the judging agent follows `docs/gate-judging-agent.md`), `gate judge-import --judgments F`, `gate review` (the lead reviews the "no" answers, ADR 0027), `gate judge-adopt`, `gate review-log --hours H`, `gate score <split-id> --false-merges-ok|--false-merges-mislead --false-merges-reason "..."` (writes `data/manifests/gate/scorecard.v1.json`; never overwrites; `--draft` for a provisional one), `gate report <split-id>` (regenerates the marker blocks in `docs/gate-report.md`; `--check` changes nothing and fails on stale tables or shared holdout text).
- G1r, the lead's review of Qwen3 32B (change `g1r-qwen-review`; no model calls; dev30's 28 shorter comments only): `g1r freeze` (from a clean tree; writes `data/manifests/g1r/frozen.json` by exclusive create; committing it is the freeze), `g1r review` (the lead's local review page; refuses until the freeze is committed; every click saved to `data/work/g1r/review.json`; `--no-browser`), `g1r score` (from a clean tree and a complete review; writes `data/manifests/g1r/scorecard.json`, never overwritten). Instructions: `docs/g1r/lead-review.md`.
- Pipeline settings check: `cd pipeline && uv run evidence-mapper config check` (names only; never prints secret values)
- Docket shortlist (spec 003; read-only, needs `REGULATIONS_GOV_API_KEY`): `cd pipeline && uv run --env-file .env evidence-mapper shortlist` (`--help` for options). Rerunning continues from `data/cache/` without repeating requests; outputs go to `data/manifests/shortlist/<run-id>/`. Scripted attachment downloads get HTTP 403, so: `uv run evidence-mapper shortlist-pdfs` (URLs from the cache), download in a browser into `data/manual_pdfs/<docket-id>/`, then `uv run evidence-mapper measure-pdfs`.
- CI: `.github/workflows/pipeline.yml` runs `uv sync --locked`, ruff check, ruff format check and pytest on every PR to `main` and push to `main` (spec 002), then ruff on `scripts/`, `openspec validate --all --strict` and the gate archive check (ADR 0029; OpenSpec 2.4.1 from npm on Node 22.20.0). Run the same commands locally before pushing.
- Infra format check: `cd infra && terraform fmt -check -recursive`
- Infra validate: `cd infra && terraform init && terraform validate`
- Infra plan (read-only preview): `cd infra && terraform plan`
