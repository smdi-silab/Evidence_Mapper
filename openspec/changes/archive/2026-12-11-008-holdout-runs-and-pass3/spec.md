# Spec 008: Holdout variant runs (step 7) and holdout pass 3 (step 8)

- **Status:** Approved (lead, 2026-12-10, open questions 1 to 4 as recommended)
- **Owner:** the lead
- **Created:** 2026-12-10
- **Branch:** feat/008-holdout-pass3

## Problem
The step 5 configuration is frozen (`frozen-step5.json`, ADR 0023). Holdout passes 1 and 2 are adopted: 20 comments (ADR 0025), 348 occurrences, with 6 multi-member groups. Two things stand between this and a gate report:

1. **Step 7:** the frozen variants have never run on the holdout. Every model command refuses holdout comments, and spec 007 FR-3 allows no override.
2. **Step 8:** there is no holdout pass 3 reference. The pool is drawn mostly from step 7's predictions (experiment design v1 §5.3.2), so it can't be built before step 7. Under ADR 0026, a Claude Code agent now labels it and the lead reviews the positive labels. No tooling for this exists, and `annotate pairs` refuses holdout sets (spec 006 FR-17).

Spec 006 and spec 007 both left these to "their own spec". This is that spec.

## Users and context
- **Claude Code** runs the variants, builds the pool and the pair tasks, starts the labeling agents, and imports their labels.
- **The labeling agent** is a fresh Claude Code agent. It sees only the shuffled pair tasks, rubric v1.1 and issue list v1. It never sees variants, strata, ranks, predictions or scores (ADR 0026 item 2).
- **The lead** approves this spec, the plan and each Bedrock budget, and reviews every positive label on a local page. The lead's time is scarce, so every step that needs the lead should be as short as possible. Under ADR 0022 item 9, the lead still sees no dev scores or model output.
- **Claude (chat)** gets no holdout text (ADR 0024 item 7). It receives committed counts after step 8, for step 9.

## Goals
- Run variants A, B and C, the ablations, and C three times on the 20 adopted holdout comments, with the frozen configuration and nothing tuned.
- Build the stratified pass 3 pool from those runs and the pass 2 groups, with recorded seeds, pools and draws.
- Have a blind Claude Code agent label every pair, and a second one relabel the 50 seeded pairs.
- Have the lead review every positive label in one short sitting, and adopt the reviewed labels as the pass 3 reference.

## Non-goals
- **Gate scoring:** metrics, weighted rates, dependence-adjusted intervals and the gate table (design §6, §8). These come in a later spec (009), together with the step 9 report inputs. This spec writes predictions and labels, not scores.
- **The parity run (ablation 5, MI-06).** It needs local hardware, and MI-05 is still open. The gate report lists it as not run.
- **Any change to the frozen configuration.** A run whose configuration hashes differ from `frozen-step5.json` is refused (spec 007 FR-15).
- **Comments beyond the 20 adopted** (ADR 0025). Batch 3 stays withdrawn.
- **Reviewing negative labels.** ADR 0026 declined it for now. It can be added later without relabeling.

## User stories
- As the lead, I want to approve one Bedrock budget for step 7 after seeing its estimate, and see only costs, call counts and hashes afterwards.
- As the lead, I want to review only the positive pair labels, each shown with both groups' passages, in one sitting with every click saved.
- As the gate report's reader, I want to know that the pass 3 labeler never saw which variant proposed a pair, and how many positive labels the lead agreed with.

## Functional requirements
- **FR-1: Holdout run guard.** A separate command family runs the variants on the holdout. The dev commands keep spec 007 FR-3's guard unchanged. A holdout run:
  - takes only the adopted holdout comments of `EPA-HQ-OW-2023-0222.v1.holdout`;
  - refuses unless every file and hash in `frozen-step5.json` matches the working tree, and the tree is clean;
  - uses the frozen model, prompts, parameters, thresholds, K, lexicon and embedding model, and has no option to override any of them;
  - prints its estimate first and refuses to go over `--budget-usd` (spec 007 FR-4);
  - writes a run manifest like spec 007 FR-5, with `phase: holdout` and the frozen file's SHA-256.
- **FR-2: What runs (design §5.1, §5.2; step 7).**
  - **Variant A:** rules over the frozen lexicon and thresholds, with retrieval at K ∈ {5, 10, 20, 50}.
  - **Variant B:** E1 extraction, then W whole-list canonicalization.
  - **Variant C:** E1 extraction, then pairwise canonicalization (Q, M and the veto), issue-filtered retrieval, and P2 with the deterministic check. C runs three times (MI-07).
  - **Ablations:** (1) C without scope, P1 with no deterministic check; (2) retrieval, embeddings alone against issue-filtered, at K ∈ {5, 10, 20, 50}; (3) canonicalization, pairwise against whole-list on the same E1 occurrences; (4) model size, C with gpt-oss-20b and gpt-oss-120b, fixed prompts.
  - **B's pair classification** runs after the pool is built: P1 on every drawn pair (S1 to S5), scored later as conditional classification on labeled pairs. B's pair predictions never enter S2; B's merges from W do (Open question 1, decided).
- **FR-3: Mapping predictions to the reference.** Predicted occurrences are matched to the adopted pass 1 occurrences with the AM-02 rule (spec 006's matcher). Predicted pairs are mapped to pairs of pass 2 groups. A predicted pair whose two ends fall in one gold group needs no label (design §5.3.2). Unmatched predictions are extraction errors, counted and never pair-labeled.
- **FR-4: The stratified pool (design §5.3.2, ADR 0022 item 12).**
  - Same-kind group pairs only. Same-comment pairs are dropped. Each pair goes in the first stratum that contains it, S1 to S5.
  - **Draws:** S1 all, S2 up to 100. S3 and S4 are scaled by N / 100 for a stop at N comments (design §5.3.1): at N = 20, S3 is up to 10 per rank band (40) and S4 up to 50. S5 is 50.
  - Seeds, each stratum's pool and draw, and each pair's stratum go in a committed pool manifest (IDs and counts only).
  - **S1 takes the union** of C's three runs' predicted merges and conflicts (Open question 2, decided).
  - **S1 stop:** if S1 holds more than 400 pairs, the command stops and writes nothing until the lead decides (ADR 0022 item 12).
- **FR-5: Pair tasks for the labeling agent.** One shuffled file (with a recorded seed) in the gitignored `data/work/`. Each task holds a pair ID with no meaning, the two groups' normalized statements, kinds, issues, scope fields and source passages. It holds no variant, stratum, rank, prediction or score.
  - The 50 seeded pairs for the second reading are drawn from the pool with a recorded seed, and go to a second task file in a different order.
- **FR-6: Labels.** The labeling agent writes a labels file with every pass 3 field (spec 006 FR-2 pass 3 fields).
  - The import validates every label against the pass 3 schema and refuses the file if any pair is missing or unknown.
  - It stores the labels under annotator `claude-draft`.
  - The second reading is imported as `claude-draft-2` and used only for the consistency figure.
- **FR-7: Review page for positives (ADR 0026 item 3).** A local page lists every pair labeled `DIRECT_CONFLICT`, `PARTIAL_OR_QUALIFIED_CONFLICT` or `EQUIVALENT`, with both groups' statements and highlighted passages. It shows no stratum, variant or the labeler's notes.
  - The lead answers **Agree**, **Disagree** (picking one of the six labels) or **Not sure**, with an optional note. Every click is saved.
  - A Disagree that leaves a positive label goes back for any fields that label needs, and is reviewed again.
- **FR-8: Adopt.** `adopt` writes the pass 3 reference: the reviewed labels for positives and the unreviewed labels for the rest. It refuses while any positive is unreviewed.
  - It records the label counts, the Agree, Disagree and Not sure counts, and the lead's review time (from `batch-log` or an equivalent).
- **FR-9: Logging and what is committed (SP-01).** Committed: run and pool manifests, label and review counts, IDs and hashes. Never committed: text, predictions, labels or scores. Terminal output holds run IDs, costs, call counts and hashes.

## Acceptance criteria
- **AC-1:** Given a working tree where any file listed in `frozen-step5.json` differs from its hash, or has uncommitted changes, when a holdout run starts, then it exits non-zero, names the file, and makes no model call.
- **AC-2:** Given a comment ID that isn't an adopted holdout comment (a dev comment, or a batch 3 comment), when a holdout run is given it, then it exits non-zero, names it, and makes no call.
- **AC-3:** Given an estimate above `--budget-usd`, when a holdout run starts, then it stops before any call.
- **AC-4:** Given hand-built predictions and gold groups, when the pool is built, then:
  - same-comment pairs are absent;
  - every pair is in exactly one stratum, the first that holds it;
  - S1 holds every C-predicted merge across gold groups, every C-predicted conflict and every flagged pair;
  - draws match the caps;
  - the same seed gives the same pool.
- **AC-5:** Given an S1 with more than 400 pairs, when the pool is built, then the command exits non-zero, gives the S1 size, and writes no pool.
- **AC-6:** Given a pool, when the pair tasks are written, then no task holds a stratum, variant, rank, prediction or score field, and pair IDs don't encode any of them.
- **AC-7:** Given a labels file missing a pair, holding an unknown pair, or holding an invalid label, when it is imported, then the import exits non-zero, names the problem, and writes nothing.
- **AC-8:** Given labeled pairs, when the review page is built, then it lists exactly the pairs labeled `DIRECT_CONFLICT`, `PARTIAL_OR_QUALIFIED_CONFLICT` or `EQUIVALENT`, and nothing else.
- **AC-9:** Given a positive pair that hasn't been reviewed, when `adopt` runs, then it exits non-zero and names the pair. Given every positive reviewed, it writes the reference with the lead's label wherever the lead disagreed.

## Non-functional requirements
- **Cost:**
  - **Assumption:** step 7 is a few dollars to a few tens of dollars on Bedrock. The full step 5 pilot check cost $0.56, and one Qwen3 32B chain on `dev30` (E1, W, Q, P1, P2) about $1.20. The holdout has about the same number of occurrences as `dev30` (348 against 362), but C classifies retrieval candidates instead of 400 labeled pairs, and C runs three times plus two other model sizes.
  - The plan gives a measured estimate (`run estimate`) before the lead approves a budget.
  - Labeling uses Claude Code itself and calls no paid API.
- **Privacy:** holdout text stays in gitignored `data/work/` and `data/annotations/`. It goes only to Bedrock (Qwen3 32B, gpt-oss) and to Claude Code agents (ADR 0012, ADR 0024 item 7), never to Claude (chat).
- **Prompt injection (SP-02):** the labeling agent gets comment text only inside delimited data blocks, and is told to treat it as data. Its output is validated (FR-6).
- **Tests:** not required for `pipeline/` spike code, but AC-1 to AC-9 are proposed as tests. A silent holdout leak, a wrong frozen hash or a stratum showing in a task would invalidate the gate.

## Data
- **Inputs:**
  - the 20 adopted holdout comments and their pass 1 occurrences and pass 2 groups;
  - flagged pairs from pass 2;
  - `frozen-step5.json` and every file it lists;
  - the split manifest.
- **Outputs (gitignored):** predictions per run in `data/work/runs/<run-id>/`; pair tasks, labels and review clicks in `data/work/annotation/<set-id>/`.
- **Outputs (committed):** run manifests, the pool manifest (strata, pools, draws, seeds, pair IDs), import and review records (counts, hashes) and the adoption record.

## Open questions
- [x] **1. What variant B classifies.** Design §5.1 says B "classifies the bounded labeled set directly", but the labeled set is the pool, and the pool is built partly from predictions (S2). *Recommendation:* B classifies every drawn pair after the pool is built (S1 to S5), and its predictions are scored as conditional classification on labeled pairs. B's pair predictions then never enter S2: S2 holds A's and the ablations' predictions, and B's merges from W.
- [x] **2. C's three runs and S1.** *Recommendation:* S1 takes the union of the three runs' predicted merges and conflicts, so every run's precision has a fully labeled denominator. The S1 stop at 400 applies to the union.
- [x] **3. Ablation 4 (model size).** It adds two full C chains on gpt-oss-20b and gpt-oss-120b (assumption: a few dollars). *Recommendation:* run it. It costs little, and it's the only evidence on whether a smaller model would do.
- [x] **4. Lead review time.** *Recommendation:* log it with the existing `batch-log` as one batch, so `timing` reports it with passes 1 and 2.

## Related
- ADRs 0022 (pool, strata, weights), 0023 (model), 0024 (reviewed drafts, who reads the holdout), 0025 (stop at 20), 0026 (Claude labels pass 3).
- Experiment design v1 §4 steps 7 and 8, §5, as amended by ADR 0026 (v1.1).
- Spec 006 (pass 3 fields, matcher, review page, `batch-log`), spec 007 (model client, runs, manifests, freeze).
- Register: AM-02, AM-03, AM-04, AM-05, AM-06, MI-04, MI-06, MI-07, SP-01, SP-02.
