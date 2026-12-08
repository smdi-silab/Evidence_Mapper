# Spec 007: Model shortlist and choice, prompts, thresholds and K on dev (experiment design step 5)

- **Status:** Draft (proposal for the lead's review; no plan or code until approved)
- **Owner:** Tony Lizza
- **Created:** 2026-12-08
- **Branch:** feat/007-model-development

## Problem
Experiment design step 5 (§4) comes next: shortlist and choose the open-weight model (MI-01), write the prompts, set the thresholds and K, all on dev only, and then **freeze** them so step 7 can run the variants on the holdout. None of this exists yet. The pipeline stage modules (`extraction.py`, `canonicalization.py`, `retrieval.py`, `classification.py`, `evaluation.py`) are empty placeholders. No code calls a model, and nothing writes the run manifests that design §9 needs (`data/manifests/runs/`).

The development targets exist: the adjudicated `EPA-HQ-OW-2023-0222.v1.dev30` set (362 occurrences, 349 groups, 400 capped pass 3 pairs). They are Claude's reading of rubric v1, not gold, and they never count toward the gate (ADR 0020).

Step 5 now runs **in parallel with the lead's holdout annotation** (design §3.3 option b; ADR 0022 item 9). After the lead reads any holdout comment, the lead may not review dev model output, approve prompt or threshold changes on the basis of output, or suggest prompt changes. So every choice this spec makes from dev output must follow a rule written down **before** the output exists, applied by Claude Code. The lead approves process (this spec, the plan, budgets, the freeze), not output-based choices.

## Users and context
- **Claude Code** builds the model client and stage code, runs dev experiments on Bedrock, and applies the pre-declared selection rules (D-04).
- **Claude (chat)** analyzes dev results and the error taxonomy (D-04). It may read dev output. It never sees holdout text.
- **The lead** approves this spec, the plan, each Bedrock budget and the final freeze. Once the lead has read a holdout comment, the lead doesn't read dev scores or dev model output, and doesn't judge prompt changes (ADR 0022 item 9).

## Goals
- A provider-agnostic model client with a Bedrock adapter (ADR 0003; ADR 0005 if accepted).
- Pydantic output schemas for each model step, with validation and bounded retry (MI-02; ADR 0009 if accepted), and exact span verification (AM-09).
- Variants A, B and C of design §5.1 runnable end to end **on dev comments only**.
- A model shortlist of 2 or 3 open-weight models of different sizes, and one chosen model, picked by a rule fixed in advance (MI-01).
- Prompts (E1, P1, P2, the pairwise-equivalence prompt for C, the whole-list prompt for B), thresholds (A's τ_eq and τ_r, C's merge rule), the cue lexicon for A and the retrieval K, each chosen on dev by a rule fixed in advance.
- Run manifests for every run, and a final **frozen configuration** with every hash, which step 7 uses unchanged.
- A cost check before every Bedrock run, and measured token counts and cost after it.

## Non-goals
- **Any holdout run.** Step 7 is a later spec. This spec's commands refuse holdout comments.
- **Gate metrics, the holdout pass 3 pool, strata and weighted rates** (design §5.3.2, §6.2, §6.3). These need their own spec before steps 7 and 8 (see Related).
- **The local runtime adapter and the parity run** (MI-05 is open, MI-06 runs on a holdout slice in step 7). The client interface must allow a local adapter later, but none is built here.
- **Changing the rubric, the issue list, the claim and recommendation semantics, the evidence taxonomy or the six pair labels** (CLAUDE.md). Gaps found are recorded as findings.
- **Re-annotating dev.** The dev30 adjudicated set is the target as it stands.
- **Claude runs as variants.** Claude may be used as a comparison stream (ADR 0012), but nothing in this spec needs it. If one is added, it is reported separately and never chosen.

## User stories
- As Claude Code, I want one client interface for every model call, so the same stage code later runs locally (D-01).
- As the lead, I want to see the expected Bedrock cost before a run starts, and the measured cost after, so I can approve budgets without seeing output.
- As Claude (chat), I want per-stage dev scores with numerators and denominators and an error list by occurrence ID, to analyze where each variant fails.
- As the gate report's reader, I want every holdout run in step 7 to use a configuration that was frozen, hashed and committed before it, so I know nothing was tuned on the holdout.

## Functional requirements
- **FR-1: Model client.** One interface for every model call. The Bedrock adapter uses Bedrock's Converse API with on-demand inference.
  - **Inputs:** a model ID, a system prompt, data blocks and an output schema. Comment text goes only inside clearly delimited data blocks (SP-02). The model is given no tools.
  - **Parameters:** temperature 0; a seed where the model supports one; a max output tokens setting.
  - **Each call records:** model ID, prompt ID and hash, parameters, input and output token counts, latency, retries, schema validity, and errors. It never records the prompt text with comment text in it, or the output, in logs (SP-01).
  - **Credentials:** the AWS profile from `AWS_PROFILE`; no keys in code or config (SP-04).
- **FR-2: Output schemas and validation (MI-02).** A Pydantic model for each step's output: E1 occurrences (span, kind, normalized statement, the six scope fields with status, issue from issue list v1 or `UNMAPPED`, evidence status, evidence links), pairwise equivalence judgments, whole-list groups, and pair labels (the six labels of ADR 0010, with subtype and indeterminate reason).
  - Each response is validated; an invalid one is retried up to 2 times; the outcome is recorded.
  - Each quoted span is verified **exactly** against the frozen normalized text and mapped to page locators (AM-09). A fuzzy fallback match is allowed but flagged, never silent.
- **FR-3: Dev-only guard (AM-06).** Every model command takes a dev set or dev comment IDs and checks them against the split. It refuses any holdout comment, names it, and calls no model. There is no flag to override it in this spec.
- **FR-4: Cost check before a run.** Every command that calls Bedrock first prints, per model and stage: the calls, the estimated input and output tokens, the price per million tokens, and the estimated cost.
  - Prices come from a committed price file that records each model's on-demand prices and the date they were checked against AWS's Bedrock pricing page.
  - A run whose estimate exceeds `--budget-usd` (no default) stops before any call.
  - After the run, the measured tokens and cost are written to the run manifest.
- **FR-5: Run manifests.** Each run writes `data/manifests/runs/<run-id>.json` (committed: IDs, hashes, numbers only):
  - the freeze, split and dev set IDs and hashes; the rubric and issue list versions and hashes;
  - the experiment design's version, last commit and SHA-256, read as spec 005 does; a run refuses to start if the design file has uncommitted changes, or isn't the frozen v1 (or a later recorded version);
  - the code commit; the variant; each prompt's ID and SHA-256; the model ID; parameters; thresholds; K; seeds;
  - token counts, cost, timings, schema validity and error counts.
  Model outputs go to the gitignored `data/work/runs/<run-id>/`.
- **FR-6: Model shortlist (MI-01).** A read-only listing of the open-weight text models offered on demand in the account's region. A committed shortlist file names 2 or 3 candidates of different sizes, with each one's Bedrock model ID, license (permissive preferred; custom licenses noted), context length, prices, and whether the same weights are published for local use (D-01). The lead approves the shortlist before any run.
- **FR-7: Variant A (design §5.1).** Sentence segmentation, boilerplate removal and a cue lexicon for kind; embedding agglomerative clustering with τ_eq; embedding top-K retrieval; rule-based pair labels with τ_eq and τ_r. Its lexicon and thresholds are tuned on dev.
- **FR-8: Extraction E1 (B and C).** Runs per comment on its task text (spec 006 FR-1, same offsets). Long attachments use only the DS-03 registered pages.
- **FR-9: Canonicalization.** B: whole-list clustering within each issue (MP-05). C: candidate pairs within issue, pairwise equivalence with scope fields, merging with cannot-link constraints, and the deterministic veto when an explicit scope field differs.
- **FR-10: Retrieval.** An open-weight embedding model run locally (MI-03; ADR 0004 if accepted). Embeddings alone, and issue-filtered embeddings over canonical propositions of the same kind, at K ∈ {5, 10, 20, 50}.
- **FR-11: Classification.** P1 (spans only) and P2 (spans and scope fields), plus C's deterministic check that downgrades a conflict when explicit scopes don't overlap.
- **FR-12: Dev scoring.** Per variant and stage, against dev30's adjudicated set, using the design's definitions where they apply on dev:
  - extraction recall, precision, kind accuracy and error counts, with AM-02 matching (reusing spec 006's matcher);
  - span verification and schema validity;
  - canonicalization pairwise precision and recall against dev30 groups;
  - Recall@K on dev30's relevant labeled pairs, weighted back by the recorded FR-7 strata (pool ÷ drawn), and stated as an estimate;
  - conditional classification P, R and F1 on dev30's 400 labeled pairs, and on the challenge set (FR-14) separately;
  - every figure with its numerator and denominator, and a Wilson 95% interval.
  The report says on top: "Development only. Targets are Claude's annotations (ADR 0020). Never gate results."
- **FR-13: Selection rules, fixed before any scored run.** The plan writes down, and the lead approves before the first scored run:
  - the model rule (for example: the highest E1 extraction recall on dev among models with schema validity ≥ 99% and precision within a set margin of the best; ties to the cheaper model);
  - the prompt iteration budget (a maximum number of versions per prompt) and the rule for keeping a version;
  - how each threshold and K is chosen (for example: K = the smallest tested K whose dev Recall@K is within a set margin of K = 50);
  - what happens when dev evidence is too thin to choose (dev30 has 6 multi-member groups and 2 conflict pairs): keep a stated default and record that the choice wasn't data-driven.
  Claude Code applies the rules and records each choice with the numbers behind it. A change to a rule after scored runs exist is a protocol deviation, logged in `docs/contamination-log.md`.
- **FR-14: Challenge set (SiLab §7.8; design §5.3.2).** 20 to 30 pairs built from dev occurrences plus written cases, including a few prompt-injection passages (SP-02), labeled `pair_source = challenge` and scored separately. Its cases are a design artifact (D-04: Claude (chat) with the lead); this spec only loads and scores it.
- **FR-15: Freeze.** `run freeze` writes `data/manifests/runs/frozen-<name>.json`: the chosen model and every prompt, threshold, K, lexicon, embedding model, parameter and seed, each with its hash, plus the run IDs whose results chose them. Committing it is the step 5 freeze. Step 7 refuses a configuration whose hashes differ from a frozen file.

## Acceptance criteria
- **AC-1:** Given a holdout comment ID or a set holding one, when any model command runs, then it exits non-zero, names the comment, and makes no model call.
- **AC-2:** Given a fake client that returns invalid JSON twice and then valid output, when a call runs, then it is retried twice, succeeds, and records 2 retries; given three invalid responses, it records a schema failure and the run continues.
- **AC-3:** Given an output span that isn't in the frozen text, when it is verified, then it is rejected or flagged as fuzzy, never accepted silently.
- **AC-4:** Given a price file and a token estimate above `--budget-usd`, when a run starts, then it prints the estimate and stops before any call.
- **AC-5:** Given a dirty experiment design file, or one whose version isn't frozen, when a run starts, then it refuses.
- **AC-6:** Given a completed run, then its manifest holds every field of FR-5, and no committed file and no log line contains a sentinel string planted in comment text or model output (SP-01).
- **AC-7:** Given hand-built predictions and dev targets, when dev scoring runs, then the counts equal hand-worked values, including a weighted Recall@K from recorded strata.
- **AC-8:** Given a frozen configuration, when any listed file changes, then loading the frozen configuration fails and names the file.
- **AC-9:** Given the same inputs and a fake client, when a stage runs twice, then occurrence IDs and outputs are byte-identical (TX-06).

## Non-functional requirements
- **Cost (Bedrock, on demand):** pay per token, no charge while idle. **Assumption, not measured:** one full dev pass of variants B and C over dev30 (about 97,000 characters, about 24,000 tokens of comment text) is about 3 million input tokens and 0.5 million output tokens per model, most of it C's pairwise equivalence calls. Across 3 models and several prompt versions that is tens of millions of tokens; at the assumed range of about $0.15 to $2 per million input tokens, roughly $10 to $100 in total. FR-4 replaces this with a measured estimate before every run.
- **Privacy (SP-01, ADR 0012):** comment text goes only to Bedrock and to gitignored `data/work/`. Logs and committed files hold IDs, hashes, counts, token counts, timings and costs.
- **Prompt injection (SP-02):** delimited data blocks, no tools, schema validation, exact span verification.
- **Reproducibility:** temperature 0, recorded seeds, deterministic IDs, run manifests.
- **Portability (D-01):** no Bedrock-specific type leaks past the adapter.
- **Tests:** not required for `pipeline/` spike code (CLAUDE.md), but the ACs above are proposed as tests, because a silent holdout leak or a wrong frozen hash would invalidate the gate.

## Data
- **Inputs:** freeze `EPA-HQ-OW-2023-0222.v1`; split `split1`; the dev30 task manifest, adjudicated occurrences, groups and pass 3 labels (gitignored records; committed manifests); rubric v1.1 and issue list v1; the challenge set; a committed price file and shortlist.
- **Gitignored outputs:** prompts' rendered inputs, model outputs, per-item scores with text.
- **Committed outputs:** prompts (they hold no comment text), schemas, the shortlist and price file, run manifests, dev score reports (IDs and numbers only), the frozen configuration.

## Open questions
- [ ] **1. ADRs 0004, 0005, 0009 and 0011 are Proposed, not Accepted.** This spec depends on all four (embedding model, model client, Pydantic schemas, data handling). *Recommendation:* accept them as written before the plan.
- [ ] **2. Who may read dev scores once the lead is reading the holdout?** *Recommendation:* committed dev reports hold scores only, but the lead doesn't read them or the PR diffs of prompt files after the first holdout read; Claude (chat) analyzes them. The lead approves budgets, rules and the freeze from the run manifests (cost and hashes). Alternative: keep dev score reports gitignored until holdout annotation ends.
- [ ] **3. Overfitting to 30 comments.** All tuning on dev30 risks fitting its few long letters. *Recommendation:* tune on dev30, then run the chosen configuration once on the 23 task10 pilot comments as a check (annotated by Claude under rubric v0.1 to v0.4, so read with care), and report it without retuning. Alternative: split dev30 by order into 20 for tuning and 10 for a check.
- [ ] **4. One spec or two?** This spec is large. *Recommendation:* keep it as one spec with plan phases (client and schemas; E1 and model choice; canonicalization, retrieval and classification; freeze), committing after each. Alternative: 007 for the client, E1 and model choice, and 008 for the later stages.
- [ ] **5. Which candidates?** From the 2026-12-02 listing (D-05). *Recommendation, to check in FR-6:* gpt-oss-20b, Qwen3 32B and gpt-oss-120b (Apache 2.0, three sizes, weights published). Llama and Gemma are left out unless their licenses are cleared for government use.
- [ ] **6. Embedding model (MI-03).** It needs a new dependency (sentence-transformers or an ONNX runtime) and a model download. *Recommendation:* a small Apache- or MIT-licensed model on CPU, pinned by revision hash.
- [ ] **7. Bedrock model access.** Some shortlisted models may need access enabled in the console. That changes the account, so it needs the lead's approval in the session (CLAUDE.md).

## Related
- Experiment design v1 (to be frozen) §4 step 5, §5.1, §5.2, §6.1, §6.2; ADRs 0003, 0004, 0005, 0009, 0010, 0011, 0012, 0020, 0021, 0022.
- Register: MI-01 (Open), MI-02, MI-03, MI-07, AM-02, AM-06, AM-09, SP-01, SP-02, SP-04.
- Spec 006 (task text and offsets, AM-02 matcher, dev30 records); spec 005 (split index, design hash).
- **Still to specify before steps 7 and 8:** the holdout variant runs, and the stratified holdout pass 3 pool with weighted rates (design §5.3.2, §6.2, §6.3; ADR 0022). That needs its own spec, or an amendment to spec 006 FR-7, before it is built.
