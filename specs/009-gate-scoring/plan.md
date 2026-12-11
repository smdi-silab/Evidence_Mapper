# Plan 009: Gate scoring and the go / narrow / stop report (step 9)

- **Spec:** [spec.md](spec.md) (approved 2026-12-11, open questions 1 to 7 as recommended)
- **Status:** Approved by the lead, 2026-12-11, with decisions 1 to 4 as recommended (ADR 0027 accepted; both duplicate rules; C's P2 on the pool, budget $1)

## Approach
Five pieces, in order:

1. **Inputs.** Load every committed input and gitignored output with its hash checked, into one read-only `GateInputs` object (FR-1).
2. **Scoring.** Compute raw scores per variant, reusing `evaluation/` and the pool's own mapping (FR-2 to FR-8).
3. **Uncertainty and verdicts.** One module computes DEFF, n_eff, adjusted Wilson intervals, the bootstrap and concentration for any metric. A second turns the rows into the §8.2 verdicts and the §8.3 outcome (FR-9, FR-10, FR-12).
4. **Reviewer judgments.** These follow the pass 3 flow: blind tasks, an agent, a validated import, a review page for the "no" judgments, and adopt (FR-11; ADR 0027).
5. **The scorecard and report.** A committed JSON scorecard, and `docs/gate-report.md`. The report's tables are regenerated between markers, and its prose is written by Claude Code around them (FR-13 to FR-16).

Every step is offline. A run of C's P2 on the drawn pool is the only exception, and only if decision 4 approves it.

## Components affected
- [x] Pipeline (`pipeline/`, spike code): new modules under `evaluation/`, and a `gate` command group
- [ ] Backend, Database, Frontend
- [ ] Infrastructure (AWS): none. Bedrock only if decision 4 is approved.

## Key behaviours

### 1. Inputs and guard (FR-1, AC-1; new `evaluation/gate_inputs.py`)
- **Committed:** `holdout-step7.json` (and `frozen_sha256` against `frozen-step5.json`), each step 7 run manifest, `pool.json`, `adoption.json`, `pass3-adoption.json`, `holdout-log.json`, the split manifest and `docs/contamination-log.md`.
- **Gitignored, each checked against the hash a committed file records:**
  - chain outputs against `chain_sha256` in `holdout-step7.json`;
  - pass 1 references against `adoption.json`'s `reference_sha256`;
  - pass 2 `groups.json` against `holdout-log.json`;
  - the pass 3 reference against `pass3-adoption.json`;
  - the frozen page text.
- **On a mismatch:** exit non-zero, name the file, and write nothing.
- **The pool's `step7_sha256` and `groups_sha256`** must match too, so the scoring sees the pool exactly as it was drawn.
  - *(Changed during T1, 2026-12-11.)* `holdout-step7.json` grew after the pool was drawn: B's P1 was added, and C's P2 will be. So the check is that some committed version of the file has the pool's hash (it is `a929b5f`), and that today's file keeps every entry of that version unchanged.
  - The re-mapping must reproduce `pool.json`'s per-variant counts (merges and conflicts over eligible pairs, as `build_pool` counts them). `gate check` runs this check on the real data.
  - `runs.holdout.prepare` gains `require_clean=False` for scoring, which makes no call. Holdout runs keep the clean-tree check.

### 2. Scoring (FR-2 to FR-8; new `evaluation/gate_scores.py`)
**Mapping is the pool's.** Predictions are mapped to gold with `annotate.pool.map_variant`, the same call that built the pool. Every pair the scorer meets is then one the pool knew about, and S1 stays exhaustive for C by construction. A test checks that re-mapping reproduces `pool.json`'s per-variant counts.

**Extraction (FR-3).** This uses `score_extraction` and `aggregate`, per comment, by kind, and with the long-attachment comments (-0332, -0446, -0334) shown separately.
- *The duplicate rule differs from the design:* see decision 3.

**Canonicalization (FR-4).** This extends `evaluation/canon.py`:
- Predicted same-proposition occurrence pairs with both ends matched form the denominator.
- A pair within one gold group counts as `EQUIVALENT`.
- A pair across gold groups takes its pass 3 label (all are in S1 for C).
- Pairs with an unmatched end are counted, reported, and left out of the denominator (AC-3).
- Cluster-level precision, recall over gold equivalent pairs, and the inspection list (up to the 20 largest clusters, by ID).

**Retrieval (FR-5).** *(Fixed during T4, before scoring: the gate row counts labeled **group pairs** with both groups extracted, the design's denominator; per-occurrence-pair figures are reported beside it.)* This extends `evaluation/recall_k.py` from dev's FR-7 strata to the pool's strata and sub-strata.
- Weight: N_h ÷ n_h from `pool.json`. Pass 2 within-group pairs have weight 1. S5 is kept out.
- A relevant pair is found when its ends share a predicted cluster or have rank ≤ K in the variant's `ranks`.
- **The gate row is C run 1 at the frozen K = 20, `issue_filtered` mode.** Other K values and the `embeddings` mode (ablation 2) are reported beside it.
- Reported per group pair, per occurrence pair (a group pair expands to its member pairs), and for the conflict subset.

**Relationships (FR-6).**
- **Direct-conflict precision (gate row):** C run 1's predicted `DIRECT_CONFLICT` group pairs (S1, weight 1) labeled `DIRECT_CONFLICT`.
  - The design's numerator is `DIRECT_CONFLICT` only. Partial conflicts count toward AM-05's minimum, not the numerator (§6.2, §8.1, as written).
  - Predicted conflicts with an unmatched end are counted and reported.
- **Coverage floor and relationship recall:** weighted, over gold conflicts.
- **Conditional classification:** `evaluation/pairs.py` on labeled pool pairs, weighted:
  - B's P1 is already run;
  - C's P2 only if decision 4 is approved.
- **Rarity:** conflicts per labeled pair, and Σw over conflict-labeled pairs. Each stratum's Wilson interval scaled to its pool, summed as a crude range (as §6.2 did on dev).

**Engineering, stability, cost (FR-7).**
- **Validity, from `calls.jsonl`:** `schema_valid` ÷ calls.
  - Each call's comments come from its `data_block_ids` (items map to their comments).
  - **Gate row:** C run 1 pooled over E1, Q and P2, with each stage shown. This choice is set here, before scoring.
  - *(Added during T5, 2026-12-11.)* The call records of Q and P2 hold only the block IDs "A" and "B". Each call's comments are recovered by rebuilding its request from the stored E1 outputs (Q's candidates with the pinned embedding model) and matching the record's `data_sha256`. A record nothing matches is refused, and nothing is guessed. All 2,286 of C run 1's calls matched. Runs that aren't C-type (A, B) get raw counts only.
- **Stability:**
  - occurrence-set Jaccard between runs, by AM-02 matching of run against run;
  - pairwise F1 of proposition co-membership over matched occurrences;
  - Cohen's κ on group pairs that two runs both labeled.
- **Cost:** tokens and dollars from the run manifests. The per 1,000 comments projection scales text-volume stages by the docket's character count ÷ the holdout's, and pair stages by n × K. It is labeled **projection**.

**Non-gate rows (FR-8).** These readings are set here, before scoring:
- **Scope:** per field, on matched occurrences. Same status, and the same value (case- and space-insensitive) where both are explicit.
- **Evidence links:**
  - E1 evidence quotes are located with the frozen span verifier. A locator link matches a gold link when they overlap on the same document and page.
  - Citation-only links are counted and not matched.
  - Status accuracy uses a four-way confusion matrix, plus explicit vs inferred accuracy.
- **Premise links:** E1 has no premise output, so this row is reported as **not produced by any variant**. It is not scored as zero.
- **Issue coverage:** the holdout's gold issues (primary and secondary, `UNMAPPED` excluded) that have at least one matched prediction tagged with that issue.

### 3. Uncertainty (FR-9, AC-4 to AC-6; new `evaluation/uncertainty.py`)
- **`Item(y, w, units: frozenset[str])`:** `units` holds the §6.3 labels (comment IDs, plus `cluster:` or `group:` labels where the table says so).
- **`adjusted(items)`:**
  - p̂ or R̂, J, V_dep (weighted form when any w ≠ 1), V_bin, DEFF (floored at 1) and n_eff;
  - the fallbacks: p̂ at 0 or 1 gives J, or min(J, n_Kish) when weighted; J < 10 caps n_eff at J and sets `few_units`;
  - weighted n_eff is capped at the raw n;
  - the plain and the adjusted Wilson intervals (`wilson.py`).
- **Sharing units:** two items share a unit when their label sets intersect. The double sum is computed by grouping items by label, so it isn't O(n²).
- **`bootstrap(items, unit_strata, B=10_000, seed)`:**
  - resamples comment units within their split stratum (`stratum_key` from the split manifest);
  - an item's weight is w × the product of its comments' draw counts (a single count for a pair inside one comment);
  - percentile interval;
  - `degenerate` when the metric has no errors.
  - *(Changed during T8, 2026-12-11.)* One set of B draws is shared by every metric (`draws` once, passed as `shared`), so the intervals of different metrics come from the same resampled holdouts.

  Pure Python, with `random.Random(seed)` and no new dependency. 10,000 replicates over 20 units runs in seconds.
- **`concentration(items)`:**
  - distinct units in the numerator and in the denominator;
  - the largest share of errors held by any one comment, and the largest share of the denominator. An error on a cross-comment pair counts toward both comments;
  - the leave-one-comment-out range of p̂;
  - the `concentrated` flag when one comment holds more than 25% of the errors.
- **Seed:** `20261213`, recorded in the scorecard.

### 4. Verdicts and the §8.3 outcome (FR-10, FR-12, AC-7, AC-8; new `evaluation/verdict.py`)
- **A table of the seven §8.1 rows:** target, minimum counts and floors, each a function of the row's raw counts and distinct units.
- **`reading_count`, `reading_observed`, `reading_statistical`, `verdict`:** exactly as §8.2. FAILS comes first: an adjusted upper bound below target is FAILS at any n.
- **`outcome(verdicts, review_flags)`:** STOP/REFRAME, then GO, then NARROW, then `NO_AUTOMATIC_OUTCOME`.
  - `review_flags` holds the one judgment §8.3 adds: "false merges that would materially mislead". Claude Code sets it from the §8.3 review list, in the report, with a reason. The lead can overturn it when deciding.

### 5. Reviewer judgments (FR-11, AC-11; new `evaluation/judgments.py`, `docs/gate-judging-agent.md`; ADR 0027)
- **`gate judge-tasks --seed N`** writes `data/work/gate/judge/tasks.json` (shuffled, random `j-` IDs) and a separate keymap. There are two task kinds, mixed together:
  - **semantic:** 50 matched gold-and-prediction pairs from C run 1, seeded. The task shows both spans and statements;
  - **attribution:** every C run 1 prediction whose quote verified exactly or ambiguously at its locator. The task shows the located span and the normalized statement.

  Fuzzy and rejected quotes are incorrect for the gate by rule and get no task (they are counted). No task shows a variant, run, stratum, score or predicted pair label.
- **Agent:** a fresh Claude Code agent, given only the task file, the instructions file, rubric v1.1 and the issue list. It writes `judgments.json`, `{task_id, verdict: yes|no, note}`. Comment text sits inside delimited data blocks (SP-02).
- **`gate judge-import`:** validates the file, and refuses missing, unknown or repeated tasks.
- **`gate review`:** a page on the existing `ReviewServer`, like `review-pairs`. It lists only the "no" judgments, with an answer for each: Agree (stays "no"), Disagree (becomes "yes") or Not sure (stays "no", flagged). Every click is saved, with the card's content hash.
- **`gate judge-adopt`:** refuses while a "no" is unreviewed. It writes the gitignored reference and the committed `data/manifests/gate/judgments.json`, which holds counts, the Agree, Disagree and Not sure counts, and hashes.
- **`gate review-log --hours H`:** the lead's time, recorded beside the holdout log's other entries.
- **Attribution correctness, for each prediction:** exact (or ambiguous) at its locator, **and** an adopted "yes". The denominator is every C run 1 prediction, rejected ones included.
  - *(Found during T1, 2026-12-11.)* The chain keeps located predictions only. The rejected quotes are counted in the E1 manifest (`spans_rejected`), but not by comment. Each one is still counted as incorrect. *(Changed during T8, 2026-12-11.)* Because no comment can be given to them, they share one unit, `unlocated`, which is its own bootstrap stratum. Treating them as one unit is the cautious choice: it counts them as correlated rather than independent. The report states this.
- **Semantic check:** confirmed ÷ 50. Below 90%, the report says so (spec non-goal: no rule change).

### 6. Scorecard and report (FR-13 to FR-16, AC-9, AC-10; new `evaluation/gate_report.py`)
- **`gate score`** writes:
  - `data/manifests/gate/scorecard.v1.json`, committed: every metric with its raw x, n and J, weighted figures, both intervals, DEFF or the fallback, the bootstrap, concentration, the three readings, the verdict, and its inputs' hashes, code commit, design hash, ADRs in force and seed;
  - a gitignored per-item file, `data/work/gate/detail.json`, with IDs per error type for the taxonomy.

  It refuses to overwrite a `scorecard.v1.json` that is already committed. A rerun writes v2, and the report says why.
  - *(Added during T8, 2026-12-11.)* `--draft` writes `data/work/gate/scorecard.draft.json` instead, marked `provisional`, and may use the judge's answers before the lead's review. Only a non-draft score needs adopted judgments.
- **`gate report`** regenerates the blocks between `<!-- gate:NAME -->` and `<!-- /gate:NAME -->` markers in `docs/gate-report.md` from the scorecard. The blocks are:
  - the gate table;
  - the uncertainty table;
  - the variant comparison;
  - stability;
  - cost;
  - rarity;
  - strata;
  - the reference-label limits, with FR-14's fixed wording;
  - the §8.3 outcome.

  Text outside the markers is kept. `--check` exits non-zero when a block is stale.
- **Prose:** Claude Code writes the summary, the error taxonomy and the draft recommendation by hand, around the blocks. The taxonomy shows up to 3 seeded examples per SiLab §7.9 category, cited by ID, with a one-line description that quotes nothing.
- **Leak check (AC-9):** `gate report --check` also scans the report and the scorecard for any run of 30 or more characters shared with the holdout comment text, E1 outputs or reference statements. Any hit fails the check.
- **Separate streams (FR-15):** dev and challenge figures are read from spec 007's gitignored reports. Each report's hash is checked against its run manifest. They are shown in their own tables, under "Development, not counting".
- **Decision record:** after the lead decides, ADR 0028 and a register entry record the decision. The report's status line gets the decision and the date.

### 7. Commands (`evidence-mapper gate ...`; new `evaluation/gate_cli.py`)
`check`, `judge-tasks`, `judge-import`, `review`, `judge-adopt`, `review-log`, `score`, `report [--check]`. The terminal shows paths, hashes and counts only. Holdout scores appear in the committed scorecard and report, which is allowed now that holdout annotation has ended (spec Open question 6).

## Security and privacy
- Holdout text goes only to gitignored `data/work/gate/` and to the judging agent (ADR 0024 item 7). It never goes to Claude (chat).
- The committed files hold counts, rates, IDs and hashes, and the leak check enforces it (AC-9).
- Logs hold IDs, hashes, counts and timings (SP-01).
- The judging agent gets comment text inside delimited data blocks, and its output is schema-validated and tied to task IDs (SP-02).

## Cost
- **$0 by default.**
- **Decision 4 adds one Bedrock run:** C's P2 (frozen prompt, Qwen3 32B, scope check) on the 258 drawn pool pairs.
  - Estimate, from B's P1 on the same 258 pairs ($0.138 measured) and dev's P2-to-P1 cost ratio ($0.26 ÷ $0.23): **about $0.16**. This is an assumption; `--estimate-only` prints the real figure first.
  - Proposed budget: $1 from the holdout phase, which has about $33 left of $40.
  - It would be a new `run holdout c-p2` entry in `holdout-step7.json`. It is guarded like every step 7 command: frozen configuration, clean tree, run once.
- Nothing costs money while idle.

## Testing strategy
Tests aren't required for `pipeline/` spike code. These are proposed because a wrong formula or a leak would invalidate the gate.

| Acceptance criterion | Test(s) | Type |
|---|---|---|
| AC-1 | `test_gate_inputs.py::test_ac1_changed_input_refused_writes_nothing` (one case per input kind) | unit |
| AC-2 | `test_gate_scores.py::test_ac2_extraction_hand_computed` | unit |
| AC-3 | `::test_ac3_canon_within_group_equivalent_cross_group_labeled_unmatched_excluded` | unit |
| AC-4 | `::test_ac4_weighted_rate_and_s5_excluded` | unit |
| AC-5 | `test_uncertainty.py::test_ac5_deff_matches_formula`, `::test_ac5_boundary_fallbacks`, `::test_ac5_few_units_cap`, `::test_ac5_weighted_neff_capped_at_raw_n` | unit |
| AC-6 | `::test_ac6_bootstrap_degenerate_and_seeded` | unit |
| AC-7 | `test_verdict.py::test_ac7_below_minimum_is_directional_or_fails` | unit |
| AC-8 | `::test_ac8_outcome_rules` (one case per §8.3 branch) | unit |
| AC-9 | `test_gate_report.py::test_ac9_leak_check_catches_shared_text` | unit |
| AC-10 | `::test_ac10_report_holds_fixed_limits_and_outcome` | unit |
| AC-11 | `test_gate_judgments.py::test_ac11_tasks_hold_no_source_fields` | unit |
| (mapping) | `test_gate_scores.py::test_mapping_reproduces_pool_counts` (fixture; on the real data, `gate check` compares with `pool.json`) | unit |

## Alternatives considered
- **Re-implement matching for scoring:** this risks scoring against a mapping unlike the one that built the pool, which would break S1's exhaustiveness. Reusing `map_variant` avoids that.
- **Fill the report entirely from a template:** prose about the evidence can't be generated well. Markers keep the numbers mechanical and the prose by hand.
- **Write the report in Claude (chat):** it can't see holdout text, so the error taxonomy would be impossible (spec Open question 3).

## Risks
- **Formula mistakes** in DEFF or the weighted variance: AC-5 checks them against hand-worked values.
- **The judging agent's blindness rests on instructions,** as in pass 3. The report says so.
- **Anchoring and the one-way review:** the lead sees only "no" judgments, so wrong "yes" judgments stay. Attribution correctness can read too high. This is stated in the report (ADR 0027).
- **Small n everywhere:** many metrics will carry **few units** (J < 10 per side is likely for some pair metrics), and the bootstrap over 20 units is rough. These are reported as such, not hidden.

## Decisions for the lead
1. **Approve this plan.**
2. **Approve [ADR 0027](../../docs/decisions/0027-step-9-judgments-and-report.md)** (design v1.2): Claude Code drafts the reviewer judgments, the lead reviews only the "no" judgments, and Claude Code writes the report. It also logs a protocol deviation.
3. **Duplicates in extraction precision. The code and the design disagree.** Design §6.1 says a duplicate is a prediction that matches a gold **restatement span**. Spec 007's scorer, which also built the pool, instead drops **exact repeat predictions** before matching, and has no restatement rule.
   - *Recommendation:* apply both, so the mapping stays the pool's, and report the precision with each rule alone as a sensitivity line.
   - This doesn't change recall.
4. **C's conditional classification:** run C's P2 on the 258 drawn pairs (about $0.16, budget $1)?
   - Without it, the conditional per-label P, R and F1 exist only for B's P1, and C's classifier is measured only end to end, mixed with its extraction errors.
   - *Recommendation:* run it. It is the only clean reading of the relationship classifier, which matters for telling NARROW from STOP. It uses the frozen configuration, so nothing is tuned.
   - It changes the spec's "no model calls" non-goal into "one approved run".

**Lead time for these:** about 10 to 15 minutes, as estimated in the spec.
