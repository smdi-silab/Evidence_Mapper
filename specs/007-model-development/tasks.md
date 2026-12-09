# Tasks 007: Model shortlist and choice, prompts, thresholds and K on dev

- **Spec:** [spec.md](spec.md) · **Plan:** [plan.md](plan.md)
- **Status:** In progress (plan approved 2026-12-08)

Work top to bottom, one task at a time. Check off each task when its code and tests are done.
Each task names the requirements (FR) or acceptance criteria (AC) it covers.
**[approval]** marks a step that needs the lead's approval in the session. **[budget]** marks one that calls Bedrock: it prints its estimate first and needs an approved `--budget-usd`, within the plan's $30 step 5 ceiling and phase allocation.
Once the lead has read a holdout comment, no task's output to the lead contains dev scores or dev model output.

## Tasks

### Phase 1: foundations (offline)
- [x] **T1:** `models/client.py` (interface, `CallRecord`, validation and bounded retry), `models/fake.py`; settings `AWS_REGION` and `EVIDENCE_MAPPER_HF_CACHE` in `config.py` and `.env.example` (covers FR-1, FR-2 retry, AC-2)
- [x] **T2:** `models/bedrock.py` Converse adapter (temperature, max tokens, reasoning effort, seed recorded as unsupported; final message content only), tested with botocore's Stubber; add `boto3` (covers FR-1)
- [x] **T3:** Output schemas (`E1Output`, `EquivalenceJudgment`, `WholeListGroups`, `PairLabelOutput`) reusing `annotate/models.py` enums; JSON Schema export to `pipeline/schemas/`; deterministic occurrence IDs (covers FR-2, ADR 0009)
- [x] **T4:** `runs/guard.py` dev-only guard on sets and comment IDs (covers FR-3, AC-1)
- [x] **T5:** `extraction/chunk.py` and `extraction/spans.py` (exact, ambiguous, fuzzy, rejected; page locators) (covers FR-2, FR-8, AC-3)
- [x] **T6:** `models/prices.py`, `models/cost.py`, `run estimate`; budget stop before any call; phase allocation ledger from committed run manifests (covers FR-4, AC-4)
- [x] **T7:** `runs/design.py` and `runs/manifest.py` (design version, commit, SHA-256, dirty refusal; every FR-5 field; report hashes) (covers FR-5, AC-5, AC-6 fields)
- [x] **T8:** `evaluation/` dev scoring (AM-02 via `annotate.match`, canonical pairwise, weighted Recall@K, conditional pair scores, Wilson) and `runs/report.py` (gitignored report, hash in manifest, no scores on stdout) (covers FR-12, AC-7, AC-10)
- [x] **T9:** `runs/select.py` rules R0 to R7 and the budget-limited rule; `selections.json` and the gitignored selection report; `run select` (covers FR-13)
- [x] **T10:** `runs/freeze.py`, `run freeze`, frozen-config loading that names a changed file (covers FR-15, AC-8, AC-11 groundwork)
- [x] **T11:** Privacy test: sentinel in fake comment text and fake model output, absent from committed outputs and logs (covers AC-6, SP-01)

### Phase 2: shortlist and access
- [x] **T12:** `models list` and `models access-check` (read-only); committed shortlist and price files, prices checked against AWS's Bedrock pricing page with the date (covers FR-6)
  - Done 2026-12-09. All three candidates are offered on demand in us-east-1 (Apache 2.0, weights published), so nothing comes back to the lead under T13. **Price source, for the lead to note:** the Bedrock pricing page lists these three models only under Asia Pacific (Sydney), with no US East row. `prices.v1.json` takes the US East standard prices from the AWS Price List API, which match the page's Sydney figures ÷ 1.03. Both sources are recorded in the file's notes. Qwen3 32B is served with a 32K context and an 8K output limit (gpt-oss: 128K and 16K). T15 has to set E1's max output tokens within 8K.
- [x] **T13 [approval]:** the lead approves the shortlist file. **Approved in advance, 2026-12-08:** gpt-oss-20b, Qwen3 32B (kept; origin question settled) and gpt-oss-120b. If T12's checks change a candidate (not offered on demand, license or weights differ), it comes back to the lead
- [x] **T14 [approval]:** enable access for any candidate that needs it, only if the check says so
  - Done 2026-12-09: no enabling needed. `models access-check --write` reports all three as authorized and available (`data/manifests/runs/access-check.2026-12-09.json`). This user can't check IAM permission to invoke (`iam:SimulatePrincipalPolicy` is denied), so the T15 smoke test will be the first to show it.
- [x] **T15 [approval] [budget]:** `models smoke` on one dev comment per candidate; set max output tokens per stage from the measured lengths (covers FR-1, R8)
  - 2026-12-09: the lead approved the smoke test with a $1 budget, moving E1 v1 into this task (committed before any call) and keeping the plan's first-chunk input. First run: estimate $0.0209, **measured $0.0068**. Qwen3 32B and gpt-oss-120b returned schema-valid output (120b after one retry). gpt-oss-20b failed schema validation on all 3 attempts. Re-run of gpt-oss-20b alone with per-attempt notes (no text): valid on the 3rd attempt, **measured $0.0021**; smoke total **$0.0089**. Adapter ruled out (clean JSON every time); the failures were scope-field shape (a modality outside the allowed values, then scope fields as strings, not objects). E1's max output tokens set by R8a (plan amendment 5; the lead approved per-model limits): 16,000 for gpt-oss-20b and gpt-oss-120b, 8,000 for Qwen3 32B, in `output-limits.v1.json`. W, Q, P1 and P2's caps move to T16.

### Phase 3: prompts v1 and variant A
- [x] **T16:** E1, W, Q, P1 and P2 v1 under `pipeline/prompts/`, committed before any scored run (covers FR-8, FR-9, FR-11, R2)
  - E1 v1 was written and committed in T15 (plan amendment 4). Still to do: W, Q, P1 and P2 v1, then **[approval] [budget]** one smoke call per stage per model and their R8a caps, before their first scored run.
  - 2026-12-09: W, Q, P1 and P2 v1 written from rubric v1.1 §3 and §4 and committed (SHA-256 prefixes: w 6ddb644b5a58, q 2b7283cc5d30, p1 0e6841ffc4df, p2 0bcf774094b4). Their input format is `models/items.py`: W and Q see quotes, the normalized statement, the six scope fields and (recommendations) action, target and actor, the same for both so MP-05 compares only the method; P1 sees quotes only; P2 is P1 plus the scope fields (a test checks P2 only adds lines to P1). A group is shown as its members' quotes, as pass 3 showed it. **Not done:** the per-stage smoke calls and R8a caps, which call Bedrock. They need stage inputs (T22's renderers and an input rule per stage, like E1's "longest first chunk") and the lead's approved budget.
  - 2026-12-09: `models smoke-stages` built and tested offline (commit 3340631). Input rule, fixed before any call: each stage's largest dev input in its own view (W: the largest (kind, primary issue) bucket of dev30 gold occurrences, 73 items; Q: the largest same-kind gold pair sharing an issue; P1, P2: the largest dev30 labeled pair or challenge case). So x_s = X_s and R8a gives min(L_m, roundup_1024(2 × B_s)), B_s the largest single attempt across the models. Caps are written to `output-limits.v1.json` and refused once set. Estimate: 12 calls, **$0.0844** worst case (every output at the model's limit; retries not included). **Waiting on the lead's `--budget-usd` (phase smoke: $1 allocated, $0.0089 spent).**
  - Done 2026-12-09: the lead approved $0.30. 12 calls, all schema-valid on the first attempt; estimate $0.0844, **measured $0.0082** (smoke phase total $0.0171 of $1). R8a caps for every model: **W 2,048** (largest attempt 718 tokens), **Q, P1, P2 1,024** (largest 129, 179, 148). Written to `output-limits.v1.json`; 12 run manifests committed.
- [x] **T17:** Load the challenge set (gitignored, hashed) (covers FR-14). Waits on Claude (chat) and the lead, finished before the lead's first holdout read
  - 2026-12-09: the challenge set v1 from Claude (chat) arrived and is at `data/annotations/dev/challenge/challenge.v1.jsonl` (gitignored; SHA-256 starts 6b9c60cc046db91a). Not yet read or loaded.
  - Done 2026-12-09: `evaluation/challenge.py` and `run challenge <split-id> --set dev30`. All 29 cases pass: each case's label fields follow the pair-label rules; the 42 dev sides pass the dev guard (16 dev comments) and match a dev30 adjudicated occurrence's comment, kind and spans; their quotes resolve from the frozen pages; the 16 written sides carry their own text; 4 injection cases. Committed summary `data/manifests/runs/challenge.v1.json` (hash and counts only, no text or per-case labels). The file's hash is unchanged from arrival.
- [x] **T18:** `retrieval/embed.py` (bge-small-en-v1.5, pinned revision, `embed` extra with the CPU torch index) and `retrieval/topk.py` (covers FR-10)
  - Done 2026-12-09: `BAAI/bge-small-en-v1.5` pinned at revision `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a` (MIT, checked on Hugging Face 2026-12-09), 384 dimensions, normalized, no query instruction (statement-to-statement is symmetric). `models embed-download` fetches it once (safetensors and config only); every later load is offline and refuses if it's missing. The `embed` extra (sentence-transformers, torch from the PyTorch CPU index, scipy, huggingface-hub) isn't installed in CI; tests use `HashEmbedder`. `retrieval/topk.py`: per-item top K by cosine, same kind; `issue_filtered` requires a shared primary or secondary issue (`UNMAPPED` counts as an issue, as in pass 3's pairing), matching C's candidate rule; ties broken by item ID.
- [x] **T19:** Variant A (`extraction/baseline.py`, `canonicalization/embed_cluster.py`, `classification/rules.py`), `run baseline`; apply R3, R4, R5 (covers FR-7)
  - 2026-12-09: built (commit 1620ca1): `extraction/baseline.py` (segmenter v1, boilerplate patterns v1, 5-token minimum, cue matcher v1), `canonicalization/embed_cluster.py` (complete linkage within kind, on span text), `classification/rules.py` (v1), `runs/baseline.py`, `run baseline-tune {r3,r4,r5}` and `run baseline`. Readings fixed before any dev run, in the module docstrings: R3 cue precision over AM-02-matched sentences; the conflict rule before `EQUIVALENT` (plan R5 gives the conflict condition as cosine ≥ τ_r with no upper bound); R4 doesn't depend on the pass 3 target (checked: no `EQUIVALENT` in either label set); R5's evidence units are the comments each gold pair touches.
  - **R3 applied** (sel-001-r3, run run-20261209T175300Z-baseline-r3-lexicon): the rule wrote lexicon v2 (6 cues added, 1 removed; `pipeline/lexicons/cues.v2.json`); **v1 kept**, data-driven.
  - **R4 applied** (sel-002-r4, run run-20261209T175333Z-baseline-r4-tau-eq): **τ_eq = 0.85**, not data-driven (the default stands).
  - **Not done: R5 and the end-to-end run.** R5 scores on dev30's 400 pass 3 pairs, and which labels are the target isn't settled: two raw sets (claude-opus, claude-sonnet) agree on 376, with no adjudication. Waiting on the lead (process decision). Then `run baseline-tune r5 --tau-eq 0.85 --pair-target <set>`, `run select R5 --tau-eq 0.85`, and `run baseline` with the chosen settings (K = 20 until R7).
  - 2026-12-09: the lead chose to adjudicate (plan amendment 6). `annotate adjudicate3` built the target: 400 pairs, 28 decided by Claude Code under rubric v1.1 §4.2 (24 on the label, 4 on subtype only); on the 24 label disagreements the final label is claude-opus's in 19 and claude-sonnet's in 5. Final: 362 `UNRELATED`, 36 `RELATED_COMPATIBLE`, 2 `DIRECT_CONFLICT`. Summary (counts, hashes) in `data/manifests/annotation/EPA-HQ-OW-2023-0222.v1.dev30/pass3-adjudication.json`; labels and records gitignored.
  - **R5 applied** (sel-003-r5, run run-20261209T184103Z-baseline-r5-tau-r, target `adjudicated`): **τ_r = 0.70**, not data-driven (the default stands).
  - **End to end** (run run-20261209T184126Z-baseline-a-v1): lexicon v1, τ_eq 0.85, τ_r 0.70, K = 20 (R7's default until T24). Done 2026-12-09.

### Phase 4: E1 and model choice
- [x] **T20 [budget]:** `run e1` with E1 v1 on dev30 for each candidate; score; apply R1 (covers FR-8, FR-12, FR-13, AC-9)
  - 2026-12-09: `run e1` built and tested offline (`runs/e1.py`). Readings fixed before any scored run, in the module docstring: schema validity = valid calls ÷ calls (one per chunk, ≤ 2 retries); exact spans = occurrence quotes found exact or ambiguous ÷ all occurrence quotes in valid answers (evidence quotes counted, not in the rate); predictions are located quotes (fuzzy kept at fuzzy offsets, rejected dropped); recall units are comments; long letters -0313 and -0338; R1's cost order uses each model's measured cost. The models of one invocation run in parallel and share the approved budget: no call is made if measured spend plus one attempt at the full cap would pass it, and a run that skipped a chunk is marked incomplete and gives no rule options. Each report holds R1 and R2 options, so the chosen model's v1 run is R2's incumbent. Estimate for the three models on dev30 (58 chunks each): **$0.3969** (gpt-oss-20b $0.0784, Qwen3 32B $0.1590, gpt-oss-120b $0.1595); phase r1: $5 allocated, $0 spent. The lead approved **$1.50** for T20 and **$0.75 per T21 revision run** (up to 3).
  - 2026-12-09, first attempt: started without `--env-file .env`, so no AWS credentials resolved. All 174 calls failed before reaching AWS (`NoCredentialsError`, error class `transport`), **$0 spent**. The code had counted those as model failures in a complete run. Fixed before any scored run: a `transport` or `throttled` error stops that model's calls and makes its run incomplete (no rule options), and `run e1` refuses before any call when no credentials resolve. The three void runs (uncommitted, no model output) were deleted; no report was read.
  - Done 2026-12-09: rerun with `--env-file .env`. 174 calls (58 chunks × 3 models), no infrastructure errors, no chunk skipped; estimate $0.3969, **measured $0.3296** (gpt-oss-20b $0.0843, Qwen3 32B $0.0957, gpt-oss-120b $0.1496); phase r1 spent $0.3296 of $5. Runs run-20261209T202431Z-e1-{gpt-oss-20b-1-0,qwen3-32b-v1-0,gpt-oss-120b-1-0}-e1-v1. **R1 applied** (sel-004-r1): **no model met eligibility**, so by the plan's rule the model with the highest schema validity is chosen: **Qwen3 32B** (`qwen.qwen3-32b-v1:0`), not data-driven. R2's E1 revisions may fix format. Recording note: two of the three manifests say `worktree_clean: false` because each model's thread read git status after another had written its manifest; the tree was clean at commit 6a2c75c when the run started. Left as written; `run e1` now reads git once per invocation.
- [ ] **T21 [budget]:** E1 revisions on the chosen model under R2

### Phase 5: canonicalization, retrieval, classification
- [ ] **T22:** `canonicalization/whole_list.py`, `pairwise.py`, `merge.py` (cannot-link, scope veto); `classification/pair_prompt.py`, `scope_check.py` (downgrade to `INDETERMINATE`) (covers FR-9, FR-11)
- [ ] **T23 [budget]:** W and Q v1 and revisions on gold occurrences; apply R6 and R2 (covers FR-9, FR-13)
- [ ] **T24:** `run retrieve` at K ∈ {5, 10, 20, 50}; apply R7 (covers FR-10, FR-13)
- [ ] **T25 [budget]:** P1 and P2 v1 and revisions on dev30's 400 pairs and the challenge set; apply R2 (covers FR-11, FR-12, FR-14)

### Phase 6: freeze and pilot check
- [ ] **T26 [approval]:** `run freeze`; the lead approves and the commit is the step 5 freeze (covers FR-15)
- [ ] **T27 [budget]:** `run pilot-check` on the 23 task 10 comments; report without retuning (covers FR-16, AC-11)
- [ ] **T28:** Docs: CLAUDE.md commands, `docs/architecture.md`, register MI-01 Decided with the chosen model

## Definition of done
- [ ] Every acceptance criterion has a passing test
- [ ] Lint and format checks pass
- [ ] `docs/architecture.md` updated
- [ ] ADR written for any significant decision (MI-01 choice)
- [ ] Measured step 5 cost recorded, within $30
- [ ] Spec Status set to Implemented
