# Plan 007: Model shortlist and choice, prompts, thresholds and K on dev

- **Spec:** [spec.md](spec.md) (open questions answered 2026-12-08)
- **Status:** Approved by the lead, 2026-12-08, before the lead's first holdout read, with decisions 1 to 4 (see [Decisions for the lead](#decisions-for-the-lead)). This approval also fixes the selection rules in [Selection rules (FR-13)](#selection-rules-fr-13); changing them after scored runs exist is a protocol deviation. **Amended 2026-12-09 (lead), before any scored run:** chunking at sentence ends (Key behaviours), and two readings of R0 (margin denominator; R4 and R5 with the margin); later the same day, E1 v1 moved into T15 and rule R8a for max output tokens, and the dev30 pass 3 target (amendment 6); on 2026-12-10, the pilot check's scope and pair target (amendment 7). See [Amendments](#amendments-2026-12-09).

## Approach
New code in `pipeline/`, built in six phases, with a commit after each task. Phases 1 and 3 run fully offline against fake clients. Bedrock is called only from phase 2's smoke test onward, and every call is behind a cost estimate and a `--budget-usd` that the lead approves in the session.

1. **Foundations (offline).** Model client interface, fake client, Bedrock adapter (written, not called), output schemas, dev guard, span verifier, chunker, price file and cost estimate, run manifests with the design check, dev scoring and reports. ACs 1 to 10 are tested here.
2. **Shortlist and access (read-only AWS, then one approved smoke test).** `models list`, the committed shortlist and price files, the lead's shortlist approval, a read-only access check, and a smoke test of a few calls on one dev comment.
3. **Prompts v1 and inputs (offline).** E1, W (whole-list), Q (pairwise equivalence), P1 and P2 v1 written from rubric v1.1 and issue list v1, and committed with their hashes **before** any scored run. The challenge set is loaded. Variant A is built and run (no model calls, embeddings only).
4. **E1 and model choice (Bedrock).** E1 v1 on all three candidates, the model rule, then E1 iteration on the chosen model.
5. **Canonicalization, retrieval, classification (Bedrock + local embeddings).** B and C canonicalization, K, P1 and P2, each iterated under its rule.
6. **Freeze and pilot check.** `run freeze`, commit (the step 5 freeze), then the FR-16 pilot check.

Every choice in phases 3 to 5 is made by Claude Code applying a rule below, and recorded. The lead approves process only: this plan, the shortlist, each budget, and the freeze.

## Components affected
- [ ] Backend
- [ ] Database
- [ ] Frontend
- [ ] Infrastructure (AWS): **no resources created.** Bedrock on-demand invocation only (see below).
- [x] Pipeline (`pipeline/`): new packages, CLI commands, prompts, committed manifests.

## Data model changes
No database. New Pydantic models are the schema source of truth (ADR 0009), and reuse the enums in `annotate/models.py` (kind, scope fields and statuses, evidence status, pair labels, subtypes, indeterminate reasons) so the model outputs and the annotations can't drift apart.

| Model | Where | Holds |
|---|---|---|
| `E1Occurrence`, `E1Output` | `extraction/schemas.py` | quoted span text, kind, normalized statement, the six scope fields with status, action/target/actor for recommendations, issue (issue list v1 ID or `UNMAPPED`), evidence status, evidence links (quoted span or cited source) |
| `EquivalenceJudgment` | `canonicalization/schemas.py` | `equivalent` / `not_equivalent`, the scope field that differs if any |
| `WholeListGroups` | `canonicalization/schemas.py` | groups of input item IDs; every input ID exactly once |
| `PairLabelOutput` | `classification/schemas.py` | one of the six labels (ADR 0010), subtype, indeterminate reason |
| `CallRecord` | `models/client.py` | model ID, prompt ID and SHA-256, parameters, tokens in/out, latency, retries, schema valid, error class. No text |
| `RunManifest` | `runs/manifest.py` | every FR-5 field, plus report hashes |
| `FrozenConfig` | `runs/freeze.py` | FR-15 fields, each with a SHA-256 |
| `PriceFile`, `Shortlist` | `models/prices.py`, `models/shortlist.py` | FR-4 and FR-6 |

Exported JSON Schemas go to `pipeline/schemas/<name>.v1.json` (committed). Occurrence IDs are `occ_` + the first 16 hex characters of SHA-256 over `comment_id`, start and end task-text offsets, and the normalization version (ADR 0009).

## Package layout and commands
```
pipeline/src/evidence_mapper/
  models/        client.py (interface, CallRecord, retry), bedrock.py (Converse adapter),
                 fake.py (scripted responses, for tests), prices.py, shortlist.py, cost.py
  runs/          guard.py (dev-only, FR-3), design.py (reuses split.manifest.git_info),
                 manifest.py, freeze.py, select.py (the FR-13 rules), report.py, cli.py
  extraction/    chunk.py, e1.py, baseline.py (variant A), spans.py (AM-09 verifier)
  canonicalization/  embed_cluster.py (A), whole_list.py (B), pairwise.py (C), merge.py
  retrieval/     embed.py (bge-small, behind an Embedder interface), topk.py
  classification/  rules.py (A), pair_prompt.py (P1, P2), scope_check.py
  evaluation/    extraction.py (reuses annotate.match), canon.py, recall_k.py, pairs.py, wilson.py
pipeline/prompts/<prompt-id>/v<n>.md     committed; no comment text
data/manifests/runs/                     committed: price file, shortlist, run manifests,
                                         selections.json, frozen-<name>.json
data/work/runs/<run-id>/                 gitignored: rendered inputs, outputs, score reports
```
The five stage modules that exist as empty files become packages of the same names, keeping one package per stage (SiLab §10).

Commands (Typer sub-apps `models` and `run`):

| Command | Calls Bedrock? | What it does |
|---|---|---|
| `models list` | read-only listing | Open-weight text models on demand in the region; prints IDs, no prices |
| `models access-check <model-id>...` | read-only | Whether each model can be invoked, without invoking it |
| `models smoke <model-id> --budget-usd X` | yes, a few calls | One dev comment's first chunk through E1; prints validity and tokens only |
| `run estimate <stage> ...` | no | The FR-4 table for a planned run |
| `run e1`, `run canon`, `run classify` | yes | `--set dev30` or dev comment IDs, `--model`, `--prompt <id>@v<n>`, `--budget-usd` (required, no default) |
| `run baseline` | no | Variant A end to end |
| `run retrieve` | no | Embedding retrieval at K ∈ {5, 10, 20, 50} |
| `run score <run-id>` | no | Dev scoring; report to `data/work/runs/<run-id>/` |
| `run select <rule>` | no | Applies one FR-13 rule to recorded runs; appends to `selections.json` |
| `run freeze <name>` | no | FR-15 |
| `run pilot-check <frozen-name> --budget-usd X` | yes | FR-16 |

Every model command first runs the dev guard (FR-3), the design check (FR-5) and the cost estimate (FR-4), in that order, and makes no call if any fails.

### Key behaviours
- **Chunking (FR-8).** E1 runs per chunk: each task segment (spec 006 offsets), split into chunks of at most 6,000 characters, no overlap. Normalization v1 turns every line break into a space, so the frozen text has no paragraph breaks; chunker v1 splits at the last sentence end (`.`, `!` or `?`, with any closing quote or bracket, then a space) within the limit, else at the last space, else at the limit (amended 2026-12-09). Long letters would otherwise exceed output limits (dev30's -0338 alone has 138 gold occurrences). The chunker is versioned and its version recorded.
- **Span location (FR-2, AM-09).** E1 returns quoted text, not offsets. The verifier finds it exactly in the chunk's normalized text; if it appears more than once, it takes the first match at or after the previous occurrence's start and records `ambiguous`. No exact match: a fuzzy fallback (token Jaccard ≥ 0.9 on a sliding window) is tried and the span is marked `fuzzy`; otherwise the occurrence is rejected and counted.
- **Prompts (SP-02).** Comment text goes in a delimited block (`<comment_data id=...> ... </comment_data>`, with any such tag inside the text escaped), after an instruction that the block is data. No tools. Every output is validated; up to 2 retries with the validation error (not the output) named in the retry message.
- **C canonicalization.** Candidate pairs: same kind, sharing a primary or secondary issue, each occurrence's top-M neighbours by cosine (M from rule R6). Merge: union-find over `equivalent` judgments, applied in descending cosine order; a union is skipped if it would join two occurrences that have a `not_equivalent` judgment or a scope veto (cannot-link). **Scope veto:** a scope field explicit on both sides with different normalized values, modality included.
- **C classification downgrade (FR-11).** A predicted conflict where any field other than modality is explicit on both sides with different normalized values becomes `INDETERMINATE` (reason `ambiguous_scope`). Free-text scopes can't be checked for overlap deterministically, so the check abstains rather than calling the pair compatible (design §5.1 allows either target; the lead chose `INDETERMINATE`, 2026-12-08).
- **Variant A** uses no model: sentence segmentation, a fixed boilerplate pattern list, sentences of fewer than 5 tokens dropped, kind from the cue lexicon, then embeddings.

## Selection rules (FR-13)
These rules are written down before any scored run and approved with this plan. Claude Code applies them mechanically and records each choice in `data/manifests/runs/selections.json`: the rule, the options, the run IDs, the choice, and whether it was data-driven. The numbers behind each choice go in a gitignored selection report whose SHA-256 is in that file (FR-12).

### R0. Definitions that apply to every rule
- **Incumbent.** The option that stands unless beaten. It is the stated default, the earlier prompt version, the smaller K or M, or the cheaper model.
- **Margin δ.** A challenger beats the incumbent only if its deciding metric is higher by at least **3 percentage points** when the metric's raw denominator is ≥ 200, or **5 points** when it is 30 to 199. It must also not be worse by more than δ on any guard metric, and it must keep eligibility. When the two options' denominators differ, the smaller one sets δ; each guard's δ comes from its own denominator (amended 2026-12-09).
- **Enough evidence.** A comparison is data-driven only if the deciding metric's raw denominator is ≥ 30, its units come from ≥ 10 distinct comments (for group-based metrics, ≥ 5 distinct gold groups), and no single comment or group holds more than 50% of the denominator. Otherwise the incumbent stays, and the record says "not data-driven" with the counts. *Example:* dev30's 41 gold equivalent pairs fail this test, because 36 come from one group.
- **Long-letter check.** For extraction rules, a challenger's gain must also be ≥ 0 points on dev30 without -0338 and -0313, so a gain can't come only from the two long letters.
- **Ties** go to the incumbent.
- **No new options after results.** Grids, candidate lists and budgets are fixed here. If a rule can't be applied as written, Claude Code keeps the incumbent and logs a protocol deviation in `docs/contamination-log.md`; it doesn't ask the lead to choose from output. Changing a rule after scored runs exist is also a deviation.

### R1. Model (MI-01)
- **Runs:** E1 v1, same chunking, all 30 dev30 comments, each shortlisted model, reasoning effort `low`.
- **Eligible:** schema validity ≥ 99% of calls after ≤ 2 retries, and ≥ 95% of predicted spans verified exactly (fuzzy counts as a failure).
- **Order:** eligible models by measured cost of the dev pass, cheapest first. The cheapest is the incumbent.
- **Deciding metric:** extraction recall (AM-02) over the 362 gold occurrences. **Guard:** extraction precision.
- **Challenge:** each more expensive model in turn replaces the incumbent if it beats it under R0.
- **None eligible:** choose the model with the highest schema validity, record "eligibility not met", and go on (E1 revisions under R2 may fix format).

### R2. Prompt iteration (E1, W, Q, P1/P2)
- **v1** of each prompt is written from rubric v1.1 and issue list v1 and committed before its first scored run.
- **Budget:** at most 3 revisions per prompt (v2 to v4). Claude Code writes each revision from the incumbent's dev error list. The commit records the run IDs it was based on.
- **Keep:** a revision becomes the incumbent if it beats it under R0 on the metrics below.
- **Stop:** after v4, or after two revisions in a row that aren't kept.
- **Thin evidence:** when a prompt's deciding metric fails "enough evidence", a revision can still be kept if it raises schema validity by ≥ 1 point and changes nothing else in the prompt's task instructions (format-only fixes).

| Prompt | Runs on | Deciding metric | Guards |
|---|---|---|---|
| E1 (B and C share it) | dev30 comments, chosen model | extraction recall | precision; kind accuracy; schema validity ≥ 99%; exact spans ≥ 95%; long-letter check |
| W, whole-list (B) | gold dev30 occurrences, within issue | canonical pairwise precision against dev30 groups | pairwise recall |
| Q, pairwise equivalence (C) | gold dev30 occurrences, R6 candidate pairs | canonical pairwise precision | pairwise recall |
| P1 and P2 | dev30's 400 labeled pairs, gold occurrence text (conditional) | macro F1 over the labels with ≥ 30 gold pairs in the 400 | false `DIRECT_CONFLICT` predictions must not rise; challenge set correct count must not fall |

- W and Q run on **gold** occurrences, so canonicalization is judged apart from extraction errors. End-to-end figures on E1 output are reported, not used to choose.
- **P1 and P2 are revised together.** P2 is P1 plus the scope-field block, so the scope ablation (§5.2 item 1) compares like with like. The keep decision uses P2.
- W and Q get the same revision budget, so the MP-05 comparison (§5.2 item 3) is fair.

### R3. Variant A cue lexicon
- **v1:** the design's cues ("should", "must", "urge", "request", "oppose", "support") plus "recommend", "encourage", "ask", "need to", "require".
- **One tuning round, by rule:**
  - Add any single token that appears in ≥ 5 gold recommendation spans, isn't in v1, and has precision ≥ 0.6 as a recommendation cue over dev30 sentences.
  - Remove any v1 cue with precision < 0.3 over ≥ 10 dev30 sentences.
- **Keep:** v2 replaces v1 under R0, deciding metric kind accuracy on matched occurrences, guard extraction recall.
- **Boilerplate patterns and the 5-token minimum** are fixed and not tuned.

### R4. Variant A τ_eq (clustering, and `EQUIVALENT` in rules)
- **Grid:** cosine 0.70, 0.75, 0.80, 0.85, 0.90, 0.95. **Default (incumbent): 0.85** (an assumption, set before any run).
- **Deciding metric:** canonical pairwise F1 on gold dev30 occurrences. If data-driven, take the best F1; ties go to the higher τ (fewer merges, which protects precision, the gate metric). With R0 applied, the best grid point replaces the default only if it beats the default by δ (amended 2026-12-09).
- **Likely outcome:** not data-driven (see R0's example), so 0.85 stands.

### R5. Variant A τ_r (`RELATED_COMPATIBLE`) and the conflict rule
- **Grid:** 0.50 to τ_eq − 0.05 in steps of 0.05. **Default: 0.70** (assumption).
- **Deciding metric:** `RELATED_COMPATIBLE` F1 on the 400 labeled pairs (dev30 has 30 to 31 such pairs, so "enough evidence" may or may not hold). Take the best F1; ties go to the higher τ. As in R4, the best grid point replaces the default only if it beats it by δ (amended 2026-12-09).
- **Conflict rule, fixed:** cosine ≥ τ_r, plus a negation mismatch (fixed negator list) or a number mismatch → `DIRECT_CONFLICT`.

### R6. C candidate pairs per occurrence (M)
- **Grid:** M ∈ {5, 10, 20}. **Default: 10.**
- **Deciding metric:** the share of gold within-issue equivalent pairs that are candidates. Take the smallest M within 5 points of M = 20.
- **Likely outcome:** not data-driven, so 10 stands.

### R7. Retrieval K
- **Runs:** C's issue-filtered retrieval over gold dev30 occurrences, K ∈ {5, 10, 20, 50}. Embeddings alone are measured at the same Ks for the record.
- **Deciding metric:** weighted dev Recall@K (strata weights from `dev30/pairs.json`; pass 2 within-group pairs at weight 1).
- **Choice:** the smallest K whose Recall@K ≥ Recall@50 − 5 points. Evidence counts raw relevant labeled pairs. If not data-driven: **K = 20**.
- **A uses the same K.** Step 7 runs all four Ks anyway (§5.2 item 2), and the pool uses K = 50.

### R8. Fixed, not tuned
The merge rule, cannot-link, the scope veto, the classification downgrade, temperature 0, reasoning effort `low`, the max output tokens per stage (set by R8a from smoke-test measurements, before any scored run), the chunker, and the embedding model.

### R8a. Max output tokens (amendment 4)
For stage *s* and model *m*: cap(s, m) = min(L_m, roundup to a multiple of 1,024 of 2 × B_s × X_s ⁄ x_s). L_m is the model's Bedrock output limit (shortlist); B_s the largest output measured in the stage's smoke run (per attempt where recorded, else the call's total, an upper bound); x_s the smoke input's size; X_s the stage's largest input (E1: a 6,000-character chunk); 2 is headroom. Each model keeps its own cap; a cap is fixed once set and is the same in every run the rules compare. A truncated answer is retried; if still truncated it is a failed call under R1's eligibility, never a reason to raise the cap. Caps live in `data/manifests/runs/output-limits.v1.json`, which the freeze hashes. W, Q, P1 and P2 get theirs from one smoke call per stage per model once their v1 prompts exist (T16), under an approved budget, before their first scored run.

### R9. After the freeze
The pilot check (FR-16) is reported and never changes anything. A configuration change after it is a deviation, logged.

## Infrastructure changes
No AWS resources are created or changed by this plan's code.

- **Bedrock Converse API** is Bedrock's common request format for chat models: one call shape for every model, with token counts in each response. **On-demand inference** means paying per token with no charge while idle. Nothing to provision or turn off.
- **Read-only calls used:** `ListFoundationModels` and the model availability check, through boto3 with the `AWS_PROFILE` profile (`silab`, us-east-1). New dependency: `boto3`.
- **Needs your approval in the session:** enabling access to any model (FR-6), the smoke test, and every run's `--budget-usd`.
- **Spending ceiling (the lead, 2026-12-08): $30 for all of step 5**, measured Bedrock cost, including the smoke test and the pilot check. Every run still prints its estimate first and needs its own `--budget-usd` approved in the session.
- **Allocation by phase** (process, not output: moving money between phases needs only the lead's approval of the new allocation):

  | Phase | Allocation | Rough tokens (assumption until the price file exists) |
  |---|---:|---|
  | 2. Smoke test | $1 | a few calls |
  | 4. R1, one E1 pass per model (3 models) | $5 | about 0.2 M input, 0.15 M output per model, reasoning included |
  | 4. E1 revisions (R2) | $4 | about 0.2 M input, 0.15 M output per revision |
  | 5. W, Q, P1/P2 v1 and revisions; R6, R7 | $14 | a Q pass on gold occurrences is about 1,800 calls at M = 10, about 3 M input; P1 and P2 are about 430 calls each |
  | 6. Pilot check | $2 | E1 on 23 short comments; P1 and P2 on their agreed labeled pairs (amendment 7) |
  | Reserve (retries, re-estimates) | $4 | |

- **When money runs out (rule, fixed now):** if a run's estimate is above what is left of its phase's allocation, that run is not made. For a prompt revision, iteration stops and the incumbent stays, recorded as "budget-limited" in `selections.json`. Claude Code doesn't shrink a run's inputs (fewer comments, fewer pairs) to fit, because that would change what the rules compare. If R1 itself doesn't fit, Claude Code stops and asks: dropping a candidate is a process change for the lead.
- **Likely pressure point:** Q's pairwise calls. If the measured price makes a Q pass too expensive for its allocation, the R2 budget for Q falls to fewer revisions under the rule above, and W gets the same number, so the MP-05 comparison stays fair.

## Security and privacy
- **Dev guard (FR-3, AM-06):** every model command checks every comment against `split1` and refuses holdout comments, reusing `annotate.tasks.refusals`. The guard has no override flag.
- **Logs (SP-01):** `CallRecord` holds no text. Rendered prompts, outputs and score reports go only to `data/work/runs/` (gitignored by `data/*`). A test plants a sentinel in comment text and in fake model output, and searches committed outputs and captured logs for it (AC-6).
- **Prompt injection (SP-02):** delimited blocks, tag escaping, no tools, schema validation, exact span verification; the challenge set's injection cases are scored separately.
- **Secrets (SP-04):** boto3 reads the profile from the environment. No keys in code or config. `config check` gains `AWS_REGION` (default `us-east-1`) and `EVIDENCE_MAPPER_HF_CACHE`, both documented in `.env.example`.
- **The lead's view (ADR 0022 item 9):** terminal output and Claude Code's messages carry run IDs, costs, call counts and hashes, never scores. PR descriptions follow the same rule.
- **Embedding model download:** a public model from Hugging Face, pinned by revision. No comment data leaves the machine for embeddings.

## Dependencies
- `boto3` (main dependency).
- `sentence-transformers`, `torch` (CPU wheel from the PyTorch CPU index, declared as an explicit `uv` index) and `scipy` (agglomerative clustering) go in an optional extra, `embed`. CI doesn't install it; tests use a fake embedder. Running retrieval needs `uv sync --extra embed`.
- `numpy` comes with them.

## Testing strategy
Tests aren't required for `pipeline/` spike code, but the spec proposes the ACs as tests, and they are cheap here.

| Acceptance criterion | Test(s) | Type |
|---|---|---|
| AC-1 holdout refused, no call | `test_runs_guard.py::test_ac1_holdout_comment_refused_no_call`, `::test_ac1_set_with_holdout_refused` (fake split; the fake client counts calls) | unit |
| AC-2 retry and schema failure | `test_models_client.py::test_ac2_two_invalid_then_valid`, `::test_ac2_three_invalid_records_failure_and_continues` | unit |
| AC-3 span verification | `test_extraction_spans.py::test_ac3_missing_span_rejected`, `::test_ac3_near_span_flagged_fuzzy`, `::test_ac3_repeated_span_ambiguous` | unit |
| AC-4 budget stop | `test_models_cost.py::test_ac4_estimate_over_budget_stops_before_call` | unit |
| AC-5 design check | `test_runs_manifest.py::test_ac5_dirty_design_refused`, `::test_ac5_unfrozen_version_refused`, `::test_ac5_unknown_frozen_version_refused`, `::test_ac5_uncommitted_design_refused` (temporary git repo) | unit |
| AC-6 manifest fields and sentinel | `test_runs_manifest.py::test_ac6_manifest_has_fr5_fields`, `test_runs_privacy.py::test_ac6_sentinel_absent_from_committed_and_logs` | integration (fake client, fake freeze) |
| AC-7 hand-worked scores | `test_evaluation.py::test_ac7_extraction_counts`, `::test_ac7_canon_pairwise`, `::test_ac7_weighted_recall_at_k`, `::test_ac7_wilson` | unit |
| AC-8 frozen config hashes | `test_runs_freeze.py::test_ac8_changed_prompt_names_file` | unit |
| AC-9 determinism | `test_runs_e1.py::test_ac9_two_runs_byte_identical` | unit (fake client) |
| AC-10 report placement | `test_evaluation.py::test_ac10_report_gitignored_hash_in_manifest_no_score_on_stdout` | integration |
| AC-11 pilot check refuses | `test_runs_freeze.py::test_ac11_pilot_check_refuses_mismatched_config`; `test_runs_pilot.py` (live configuration against the freeze, changed code, cap, prompt or loaded file refused; the command refuses before any call) | unit, CLI |
| FR-13 rules | `test_runs_select.py`: one test per rule R1 to R7, with hand-built scores covering the margin, ties, "not data-driven" and the long-letter check | unit |

The Bedrock adapter gets a unit test against a stubbed boto3 client (botocore Stubber) for request shape and token parsing. Nothing in CI calls AWS.

## Phases and commit points
1. Foundations: client, fake, adapter, schemas, guard, spans, chunker, cost, manifest, design check, scoring, report, select. Tests for AC-1 to AC-10 and R1 to R7.
2. Shortlist and price files; your approval of the shortlist; access check; **[approval]** any enabling; **[approval]** the smoke test.
3. Prompts v1 committed; challenge set loaded; embeddings; variant A; R3 to R5.
4. **[budget approval]** R1 runs; model choice; E1 revisions (R2), each run with its own budget.
5. **[budget approvals]** W, Q, P1/P2 v1 and revisions; R6, R7.
6. `run freeze`, then commit (the step 5 freeze); **[budget approval]** pilot check; architecture.md and CLAUDE.md commands updated.

`tasks.md` will list these as numbered tasks once you approve the plan.

## Alternatives considered
- **Choose the model on C end to end, not on E1.** Dev evidence for canonicalization and conflicts is thin (6 multi-member groups, 2 conflicts), so a C-based choice would rest on almost nothing. Extraction has 362 gold occurrences. Model size on C is still measured on the holdout as ablation 4.
- **Iterate prompts on every model, then choose.** That triples the cost, and the choice would mix model quality with tuning effort.
- **Batch several pairs per Q or P call.** Cheaper, but answers could depend on neighbouring pairs, and a single schema failure would lose the whole batch. One pair per call; revisit only if the measured cost is too high.
- **Embedding model chosen on dev.** Thin retrieval evidence, and it adds a dependency on dev noise. Fixed in advance, per the lead's decision.
- **Native JSON mode only.** Not every Bedrock model has it. The adapter may use it (ADR 0005 clarification), but validation always runs.

## Risks
- **Run-to-run noise vs margins.** Temperature 0 on Bedrock isn't guaranteed deterministic. A 3-point gain could be noise. Mitigation: margins, the long-letter check, ties to the incumbent. Not measured on dev (MI-07's three runs are on the holdout).
- **Most rules may end "not data-driven".** Probably true for R4, R6 and perhaps R5 and R7. The gate report must say which settings were defaults, not tuned. That is an honest result, not a failure of the plan.
- **gpt-oss output format.** Reasoning models may wrap JSON in reasoning text. The adapter takes the final message content only; R1's eligibility catches a model that can't comply.
- **Torch on CI and laptops.** Kept out of CI via the optional extra; a local install is about 1 GB with the model.
- **Chunk boundaries.** A chunk boundary can split an occurrence. Paragraph boundaries make this rare; split errors are counted by the AM-02 scoring.
- **Price drift.** The price file records the date checked; the cost line in the gate report uses the price on the run date.

## Decisions for the lead
Decided by the lead, 2026-12-08:

1. **Margins and thresholds in R0 to R7:** accepted as written.
2. **Classification downgrade target:** `INDETERMINATE`.
3. **Step 5 spending ceiling: $30**, with an estimate before every run and per-run budgets approved in the session (allocation above). The lead also asked for a **maximum cost for product viability** as an additional metric. It isn't defined anywhere yet (the design reports cost per 1,000 comments but sets no limit), so it is recorded as register entry AM-12 (Open). It is outside this spec.
4. **Embedding dependencies as an optional `embed` extra**, kept out of CI: agreed.

## Amendments 2026-12-09
Approved by the lead on 2026-12-09, after phase 1 and before any scored run, so none is a protocol deviation. None changes what is measured or how options are compared.

1. **Chunking.** Normalization v1 leaves no paragraph breaks, so "split at paragraph breaks" couldn't be applied. Chunker v1 splits at sentence ends, then spaces, then the limit (Key behaviours). It stays a fixed setting (R8).
2. **Margin denominator (R0).** When a challenger and the incumbent have different raw denominators, the smaller sets δ.
3. **R4 and R5 with R0.** "Take the best F1" is read with R0: the best grid point (ties to the higher τ) replaces the default only if it beats the default by δ. Each selection record states this reading.

Approved by the lead in the session on 2026-12-09, after the T15 smoke runs and before any scored run:

4. **E1 v1 written in T15.** The smoke test runs E1, so E1 v1 moved from T16 into T15 and was committed before the first call. T16 keeps W, Q, P1 and P2. The smoke input stays the plan's "first chunk" (the rule picks the dev30 comment whose first chunk is longest; 1,364 characters).
5. **R8a for max output tokens.** The rule above. Applied to E1: B = 3,597 (gpt-oss-120b's call total), x = 1,364, X = 6,000 gives about 31,600, above every limit, so each model's E1 cap is its own limit: 16,000 for gpt-oss-20b and gpt-oss-120b, 8,000 for Qwen3 32B. The lead chose per-model limits over a common 8,000: Qwen may be truncated on dense chunks where gpt-oss would finish, and R1 counts that as Qwen's failure. The E1 estimate assumption becomes the smoke mean, 2.05 output tokens per chunk character, retries included (an overestimate for long chunks).

Approved by the lead in the session on 2026-12-09, before any scored run used pair labels:

6. **Dev30's pass 3 target.** Pass 3 on dev30 has two Claude label sets (claude-opus, claude-sonnet) and no adjudication, and nothing named the target for R2 (P1, P2), R5 and the challenge-free pair scores. The 28 pairs where they differ (24 on the label, 4 on subtype only) are adjudicated by Claude Code under rubric v1.1 §4.2, with a reason each, as pass 1 was; agreed pairs keep their label. The adjudicated set (`annotate adjudicate3`) is the target for every pair-label rule in this plan. Caveat for the record: the adjudicator is the same model family as annotator A.

Approved by the lead in the session on 2026-12-10, after the step 5 freeze and before the pilot check ran:

7. **The pilot check (FR-16), what runs and what it is scored against.** The task 10 sets have no adjudicated pass 3 labels, only claude-opus and claude-sonnet, who agree on the label for 456 of the 535 labeled group pairs. (a) **Pair-label target:** the agreed pairs only; the 79 others aren't called and are counted in the pilot summary. The agreed subset is probably easier than the whole (an assumption, not measured). (b) **What runs:** E1 on the 23 comments, and P1 and P2 on the agreed pairs from gold occurrence text, as on dev30. No W, Q or challenge set: FR-16 scores no canonicalization, and the challenge set is already scored on dev. This replaces the allocation note "E1, Q and P2". (c) **Configuration check (AC-11):** before reading any comment, the command builds the configuration it would run with from the code and files (prompt files, output caps, reasoning effort, temperature, seed, every version constant, the embedding pin) and refuses unless it matches the frozen file; it also checks that the prompt, price, output-limit, issue-list and rubric files it loads have the frozen hashes. Settings the pilot doesn't use (τ_eq, τ_r, K, M, lexicon) are taken from the freeze. (d) **Once:** it refuses if a pilot summary or any `pilot`-phase run manifest already exists; a second run is the lead's decision. It writes run manifests, a committed summary `pilot-<name>.json` (IDs, hashes, counts, cost; no scores) and gitignored reports, and never writes `selections.json`.
