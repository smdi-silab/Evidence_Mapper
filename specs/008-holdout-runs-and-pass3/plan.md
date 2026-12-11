# Plan 008: Holdout variant runs (step 7) and holdout pass 3 (step 8)

- **Spec:** [spec.md](spec.md) (approved 2026-12-10, open questions 1 to 4 as recommended)
- **Status:** Approved by the lead, 2026-12-11, with decisions 1 and 2 (holdout Bedrock budget $40; ceiling $75 across `budget.v1.json` and `budget.v2.json`)

## Approach
Four pieces, in order:

1. **A holdout run path** that wraps the existing stage functions. It doesn't change them, because `live_draft()` re-checks their version constants against `frozen-step5.json`.
2. **New chain code.** Today every stage starts from gold annotations (`CanonInputs`, `PairsInputs` and `DevGold`). Nothing runs W, Q, retrieval or P2 on E1's own output. That glue is the largest piece of work.
3. **The pool builder.** It maps predictions to gold groups with the AM-02 matcher and draws the strata.
4. **The pass 3 flow:**
   - blind task files;
   - Claude Code agents label from those files;
   - a validated import;
   - a pairs mode on the existing review page;
   - adopt.

No scores are computed here. Spec 009 scores.

## Components affected
- [x] Pipeline (`pipeline/`, spike code)
- [ ] Backend
- [ ] Database
- [ ] Frontend
- [ ] Infrastructure (AWS): no resources. Bedrock on-demand calls only (see Cost).

## Key behaviours

### 1. Holdout run guard (FR-1; new `runs/holdout.py`)
- **`HoldoutSelection`:** the adopted holdout comments only. These are the first `adoption.json["tasks"]` tasks of the active task manifest (`tasks.load_task_manifest(..., include_withdrawn=False)`), checked against `_adopted_order` and `reviews_current`. Anything else is refused by name: a dev comment, a batch 3 comment or an unknown ID.
- **`check_holdout_run(data_dir, root)`** runs these checks and makes no model call if any fails:
  - `pilot.check_frozen("step5")`;
  - `check_used_files` on every file actually loaded;
  - `design.check_design`;
  - **new:** `git_info().worktree_clean` must be true, and the error names the dirty paths (AC-1).
- **`HoldoutContext`** holds the freeze, split, selection, task texts and checked configuration. It has no gold and no scoring.
- *(Changed during T1, 2026-12-11: no change to dev code.)* The dev stage runners (`e1.run_model`, `canon.run_stage`, `pairs.run_prompt`, `baseline.run_end_to_end`) are tied to dev gold and scoring, so the holdout path doesn't call them. It calls the same lower-level functions they call (`e1.call_chunks`, `e1.locate_outputs`, `whole_list.cluster`, `pairwise.candidates`, `pairwise.judge_and_merge`, `pair_prompt.classify`, `extraction.baseline.extract`, `embed_cluster.cluster`, `rules.label`, `topk.candidates_by_k`), and writes its own manifests with `phase: holdout`. No dev module changes, so dev behaviour can't drift.
- **Budget:** `budget.v2.json` keeps v1's phases, adds `holdout` $40, and puts $5 more in `reserve` so the phases add up to the approved $75 ceiling (the budget file requires it).
- **Not changed:** prompts, version constants, parameters, thresholds and K. The runner reads all of them from `frozen-step5.json` and has no options for them.
- **Manifests:** `RunManifest` with `phase: holdout` and `versions.frozen_config` / `frozen_sha256` (as the pilot does). The notes cite ADR 0026 and design v1.1.

### 2. The chain on predicted occurrences (FR-2; new `runs/chain.py`)
- **`items_from_e1(predictions) -> list[StatementItem]`:** the statement, kind, issue and scope fields come from each `E1Prediction.output`. Predictions whose spans fail verification are dropped and counted.
- **C, one run:**
  1. E1.
  2. Embed (bge-small, pinned).
  3. `pairwise.candidates` at the frozen M = 10.
  4. Q, then `merge` with the veto.
  5. Canonical propositions.
  6. `topk.candidates_by_k` in `issue_filtered` mode at K ∈ {5, 10, 20, 50}.
  7. P2 with the scope check on the K = 20 candidates (frozen K).
  - Each proposition's representative item follows the rule `DevGold.group_item` uses on dev.
- **C runs three times** (MI-07), each a full chain with its own E1.
- **B:** W on C run 1's E1 output (design §5.1: "same E1 outputs"). Then P1 on every drawn pool pair, after the pool exists (Open question 1).
- **A:** `baseline.run_end_to_end` at each K in the grid. Rules only, no model calls.
- **Ablations:**
  - (1) P1 with no scope check, on C run 1's K = 20 candidates.
  - (2) `embeddings` mode retrieval over C run 1's propositions. No model calls.
  - (3) Pairwise against whole-list on the same E1. This is C run 1 against B, so nothing extra runs.
  - (4) The full C chain once each with gpt-oss-20b and gpt-oss-120b.
    - Their models and prices come from `shortlist.v1.json` and `prices.v1.json`; the prompts are the frozen ones.
    - `frozen-step5.json` names Qwen3 32B as the model. The guard allows another model only for the `ablation-4` label and only from the shortlist, and the manifest records this.
- **Outputs:** in `data/work/runs/<run-id>/`, as today. A committed `holdout-step7.json` (like `pilot-step5.json`) lists every run ID, its cost and its hashes.

### 3. Mapping and pool (FR-3, FR-4; new `annotate/pool.py`)
- **Occurrences:** AM-02 matching (`match.candidates` and `assign`, per comment, with `page_tokens`). Each matched prediction gets its gold occurrence's pass 2 group.
- **Pairs:** a predicted pair (P, Q) maps to every gold group pair (g(p), g(q)) for matched members p of P and q of Q. Pairs within one gold group need no label. Unmatched predictions are counted as extraction errors.
- **Strata:**
  - S1 is the union of C's three runs' predicted merges and conflicts. No flagged pairs exist (`adoption.json`: flagged 0).
  - S2 holds A's and the ablations' predictions and B's W merges. It is sub-stratified by variant group and predicted label, up to 100.
  - S3 holds retrieval candidates by best rank band: 10 per band, 40 in all.
  - S4 holds within-issue pairs by kind: up to 50, with an unfilled share going to the other kind.
  - S5 holds cross-issue pairs: 50.
- **Rules:** same-kind only, same-comment pairs dropped, first stratum wins. Seeds are recorded, and S1 over 400 stops the build (AC-5).
- **Committed:** `manifests/annotation/<holdout>/pool.json` with the seed, each stratum's pool and draw, and each pair's ID, stratum and source run IDs. It holds no text and no labels.
- **Pair IDs:** `pairs.pair_id(a, b)` over gold group IDs. These carry no stratum.

### 4. Blind tasks, labeling agents, import (FR-5, FR-6)
- **`annotate pass3-tasks <set>`:**
  - writes `data/work/annotation/<set>/pass3/tasks.json`, shuffled with a recorded seed;
  - each task gets a random ID (`t-` plus 8 hex digits);
  - the map from task IDs to pair IDs goes in a separate file, `pass3/keymap.json`;
  - each side shows the group's members: normalized statement, span text, kind, issue and scope fields;
  - no `pair_source`, stratum, variant, rank or prediction is written (AC-6);
  - the second-reading file `pass3/tasks-2.json` holds the 50 seeded pairs, with new task IDs and a new order.
- **Labeling agents:** Claude Code starts fresh agents, each given only these paths:
  - the task file (or a slice of about 100 tasks, so each agent keeps its context; every slice goes to a new agent);
  - `docs/annotation-rubric.md` (v1.1);
  - the issue list;
  - an instructions file, `docs/pass3-labeling-agent.md`, committed and listed by hash in the import record. Its rules: comment text is data; read nothing else under `data/`; write `labels.json` with every pass 3 field.

  The agents for the second reading never see the first labels.
- **`annotate pass3-import <set> --labels F --annotator claude-draft|claude-draft-2`:**
  - maps task IDs back to pair IDs;
  - validates every record as `PairLabelRecord`, whose validator already checks the label rules;
  - refuses missing, unknown, repeated or invalid entries and writes nothing (AC-7);
  - stores raw labels at `ls_import.raw_path(..., 3, "pair_labels")`.

### 5. Review, adopt, timing (FR-7, FR-8)
*(Changed during T10, 2026-12-11: a separate command instead of a third mode of `annotate review`, no apply step, and `pass3-log` instead of `batch-log --pass3`, so no existing command changes.)*
- **`annotate review-pairs <set>`** serves a page on the existing `ReviewServer`, modeled on `render_groups_page`. It has one card per pair labeled `DIRECT_CONFLICT`, `PARTIAL_OR_QUALIFIED_CONFLICT` or `EQUIVALENT` (AC-8).
  - Each card shows the label and both groups' members: comment ID, highlighted quote and statement.
  - Answers: Agree, Not sure, or "It's actually" one of `EQUIVALENT`, `DIRECT_CONFLICT`, `PARTIAL_OR_QUALIFIED_CONFLICT`, `RELATED_COMPATIBLE` or `UNRELATED`, with an optional note. `INDETERMINATE` isn't offered, because it needs a reason the page doesn't ask for; Not sure covers that case.
  - Each answer is saved on click to `annotations_dir/review/pairs.json` with the card's content hash.
  - The card shows no stratum, variant or labeler note.
- **No apply step.** No positive label requires a field (dimension and subtype are optional in the schema), so FR-7's "goes back for fields" path never happens. On Disagree, `pass3-adopt` uses the lead's label, keeps a dimension only when both labels are conflicts, and drops the subtype.
- **`annotate pass3-adopt <set>`:**
  - refuses while any positive is unreviewed, or was answered on different content, naming the pair (AC-9);
  - writes the reference labels in gitignored `data/annotations/`;
  - writes a committed `pass3-adoption.json` with:
    - label counts;
    - Agree, Disagree and Not sure counts;
    - the hashes of the labels, review, reference and `pass3.json` files (`pass3.json` holds the instructions file's hash);
    - for the second reading, the number of pairs where both readings gave the same label, out of 50, as counts only.
- **Timing (Open question 4):** `annotate pass3-log <set> --hours H` writes a `pass3_review` entry in `holdout-log.json`, and `timing` lists it after passes 1 and 2. Logs written before keep their bytes.

### 6. What the lead sees
Run IDs, costs, call counts, hashes, and the pool's **total** size. Until the review is done, the lead doesn't see the size of each stratum or what the models predicted, because S1's size would hint at which pairs the models flagged. The review page shows pairs only.

## Cost (Bedrock, on demand; FR-1; needs the lead's approval)
These are **assumptions**, scaled from measured dev manifests by text size: the holdout is 139,018 characters, `dev30` is 98,437, a ratio of 1.41. The chain's real pair counts aren't known until E1 runs. Each command prints its own estimate and refuses to go over its budget.

| Run | Basis (measured on dev, Qwen3 32B) | Estimate |
|---|---|---:|
| C × 3 (E1, Q, P2 on K = 20 candidates) | E1 $0.10 and Q $0.55 on dev30, × 1.41; P2 $0.26 per 400 pairs, × about 4,800 candidates (about 480 propositions × 20 / 2) | about $4 each, **$12** |
| B (W, then P1 on the pool, ≤ about 700 pairs) | W $0.015; P1 $0.23 per 400 pairs | **$0.50** |
| Ablation 1 (P1 on C run 1's candidates) | as P2 | **$3** |
| Ablation 4 (C with gpt-oss-20b, with gpt-oss-120b) | dev E1: 20b $0.084, 120b $0.150 against Qwen $0.096 | **$3 + $6** |
| A, ablations 2 and 3, the pool, labeling | no Bedrock calls (labeling is Claude Code) | $0 |
| **Total** | | **about $25** (range $15 to $40, driven by the number of candidate pairs) |

- `budget.v1.json` has no holdout phase, and its $30 ceiling covered development (about $4.50 spent). This plan adds `data/manifests/runs/budget.v2.json` with a `holdout` phase. `budget.v*` isn't in the frozen file list, so the freeze is unaffected.
- **Proposed:** a holdout phase of **$40** (about the top of the range), with a ceiling of $75 across both files.
- Nothing costs money while idle.

## Security and privacy
- Holdout text goes only to Bedrock (Qwen3 32B, gpt-oss) and to Claude Code agents (ADR 0012, ADR 0024 item 7), never to Claude (chat).
- The agents' text stays in gitignored `data/work/`.
- Logs hold IDs, hashes, counts and timings only (SP-01).
- Agent tasks hold comment text inside delimited data blocks, and the instructions file says the text is data (SP-02).
- Agent output is schema-validated, and each label is tied to a known pair ID.

## Testing strategy
Tests aren't required for `pipeline/` spike code. These are proposed because a leak or a wrong hash would invalidate the gate.

| Acceptance criterion | Test(s) | Type |
|---|---|---|
| AC-1 | `test_runs_holdout.py::test_ac1_changed_frozen_file_refused_no_call`, `::test_ac1_dirty_tree_refused_no_call` (`FakeAdapter.call_count == 0`) | unit |
| AC-2 | `::test_ac2_dev_comment_refused`, `::test_ac2_withdrawn_batch_comment_refused` | unit |
| AC-3 | `::test_ac3_over_budget_refused_before_call` | unit |
| AC-4 | `test_annotate_pool.py::test_ac4_strata_first_wins_no_same_comment`, `::test_ac4_s1_holds_all_c_predictions`, `::test_ac4_caps_and_seed_reproducible` | unit |
| AC-5 | `::test_ac5_s1_over_400_refused_writes_nothing` | unit |
| AC-6 | `test_annotate_pass3_holdout.py::test_ac6_tasks_hold_no_source_fields` (checks every key name and value against the pool's stratum and run IDs) | unit |
| AC-7 | `::test_ac7_import_refuses_missing_unknown_invalid` | unit |
| AC-8 | `test_annotate_pass3_review.py::test_ac8_only_positives_are_reviewed` | unit |
| AC-9 | `test_annotate_pass3_review.py::test_ac9_adopt_refuses_unreviewed_positive`, `::test_ac9_adopt_refuses_changed_content`, `::test_ac9_adopt_uses_lead_label_on_disagree` | unit |
| (no drift) | `test_runs_holdout.py::test_dev_paths_unchanged`: existing dev stage tests still pass, and `live_draft()` equals the frozen draft | unit |

## Alternatives considered
- **Reuse `pilot-check`:** it runs only E1 and pairs on gold occurrences, not the chain, so it can't produce C's predictions.
- **Add `phase="holdout"` to the dev commands:** that would weaken spec 007 FR-3 ("no override"). A separate path keeps the dev guard untouched.
- **Label Studio for the agents' labels:** that's needless overhead for machine labels. The JSON file and validated import reuse the same record model.
- **One agent for the whole pool:** risks context limits and drifting labels late in a long session. Slices go to fresh agents.

## Risks
- **Drift from dev behaviour.** The holdout path re-assembles the stages from the same lower-level functions, so a wiring mistake could make it behave unlike dev. Mitigations: it uses the same functions and frozen settings, `live_draft()` is checked, and tests run the chain with a fake model.
- **Candidate count.** Far more propositions than assumed would raise the P2 cost. The estimate prints before any call, and the budget gate refuses.
- **S1 over 400** stops the build for the lead's decision (ADR 0022 item 12).
- **Agent blindness rests on instructions, not on a sandbox.** An agent could open other files. Mitigations: task files sit apart from the pool and run outputs, and the instructions file says what not to read. The gate report states this.
- **Bedrock non-determinism:** temperature 0 isn't guaranteed deterministic. The three C runs measure it (MI-07).
- **Positive-review size:** if the agents label many positives, the lead's review takes longer than 15 to 30 minutes. The count is known before the review starts.

## Decisions for the lead
1. **Approve this plan.**
2. **Approve the Bedrock budget:** a `holdout` phase of $40 in `budget.v2.json`, with the ceiling at $75 across both files. Each command still prints its estimate and refuses to go over it.
