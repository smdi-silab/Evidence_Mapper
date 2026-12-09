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
- [ ] **T8:** `evaluation/` dev scoring (AM-02 via `annotate.match`, canonical pairwise, weighted Recall@K, conditional pair scores, Wilson) and `runs/report.py` (gitignored report, hash in manifest, no scores on stdout) (covers FR-12, AC-7, AC-10)
- [ ] **T9:** `runs/select.py` rules R0 to R7 and the budget-limited rule; `selections.json` and the gitignored selection report; `run select` (covers FR-13)
- [ ] **T10:** `runs/freeze.py`, `run freeze`, frozen-config loading that names a changed file (covers FR-15, AC-8, AC-11 groundwork)
- [ ] **T11:** Privacy test: sentinel in fake comment text and fake model output, absent from committed outputs and logs (covers AC-6, SP-01)

### Phase 2: shortlist and access
- [ ] **T12:** `models list` and `models access-check` (read-only); committed shortlist and price files, prices checked against AWS's Bedrock pricing page with the date (covers FR-6)
- [x] **T13 [approval]:** the lead approves the shortlist file. **Approved in advance, 2026-12-08:** gpt-oss-20b, Qwen3 32B (kept; origin question settled) and gpt-oss-120b. If T12's checks change a candidate (not offered on demand, license or weights differ), it comes back to the lead
- [ ] **T14 [approval]:** enable access for any candidate that needs it, only if the check says so
- [ ] **T15 [approval] [budget]:** `models smoke` on one dev comment per candidate; set max output tokens per stage from the measured lengths (covers FR-1, R8)

### Phase 3: prompts v1 and variant A
- [ ] **T16:** E1, W, Q, P1 and P2 v1 under `pipeline/prompts/`, committed before any scored run (covers FR-8, FR-9, FR-11, R2)
- [ ] **T17:** Load the challenge set (gitignored, hashed) (covers FR-14). Waits on Claude (chat) and the lead, finished before the lead's first holdout read
- [ ] **T18:** `retrieval/embed.py` (bge-small-en-v1.5, pinned revision, `embed` extra with the CPU torch index) and `retrieval/topk.py` (covers FR-10)
- [ ] **T19:** Variant A (`extraction/baseline.py`, `canonicalization/embed_cluster.py`, `classification/rules.py`), `run baseline`; apply R3, R4, R5 (covers FR-7)

### Phase 4: E1 and model choice
- [ ] **T20 [budget]:** `run e1` with E1 v1 on dev30 for each candidate; score; apply R1 (covers FR-8, FR-12, FR-13, AC-9)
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
