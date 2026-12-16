# Spec 009: Gate scoring and the go / narrow / stop report (step 9)

- **Status:** Implemented (2026-12-16); the lead's decision (T12, ADR 0028) pending. Approved by the lead 2026-12-11, open questions 1 to 7 as recommended.
- **Owner:** the lead
- **Created:** 2026-12-11
- **Branch:** feat/009-gate-scoring

## Problem
Step 7 is done: every frozen variant and ablation ran once on the 20 adopted holdout comments, and C ran three times (`holdout-step7.json`, about $7.00 in all). The holdout reference is complete: pass 1 (348 occurrences), pass 2 (groups; 6 multi-member) and pass 3 (258 labeled pairs, `pass3-adoption.json`). Nothing has been scored. Spec 008 left scoring to this spec.

The spike's deliverable is the gate report (SiLab §7.9) and a GO, NARROW or STOP recommendation (§7.10). The rules for both are fixed in advance by experiment design v1 §6 and §8 (frozen), as amended by ADR 0026 (v1.1). This spec turns those rules into code and a report. It doesn't change them.

**What the holdout size allows, from the rules alone (no score has been computed).** The holdout stopped at 20 comments (ADR 0025). Design §8.1 makes a row gate-counting only when it meets both its minimum count and its distinct-unit floor:

| Row (§8.1) | Floor | What the holdout holds | Can it be gate-counting? |
|---|---|---|---|
| Extraction recall, extraction precision, source attribution, output validity | ≥ 30 comments | 20 comments | **No.** DIRECTIONAL at best; can still FAIL |
| Canonical equivalence precision | ≥ 15 gold groups and ≥ 15 predicted clusters | 6 multi-member gold groups | **No** |
| Direct-conflict precision | ≥ 30 genuine conflicts | 3 conflict labels | **No** |
| Relevant candidate retrieval recall | ≥ 50 relevant pairs, endpoints in ≥ 20 comments | 75 positive pass 3 labels (72 `RELATED_COMPATIBLE`, 3 conflicts) plus pass 2 within-group pairs; 20 comments | **Possibly** |

So, under §8.3:
- **GO** needs every row to MEET, and **NARROW** needs extraction, canonicalization, attribution and retrieval to MEET. A DIRECTIONAL row can't MEET, so **neither can be reached automatically**.
- **STOP / REFRAME** can still follow automatically: a FAILS (adjusted upper bound below target) on source attribution, canonical equivalence precision or extraction recall triggers it, as does a review finding false merges that would materially mislead.
- Otherwise §8.3's "mixed or directional upstream" rule applies: **no automatic outcome; the team decides from the evidence and says why.** For this spike, the team is the lead.

The report must say this plainly, so that no reader takes a DIRECTIONAL row for a pass.

## Users and context
- **The lead** makes the GO, NARROW or STOP decision and approves this spec, the plan and any ADR. Their time is scarce: approvals and one short review at most.
- **Claude Code** writes the scoring code, runs it, drafts the judgments the design requires from a reviewer (below), and drafts the report.
- **A fresh Claude Code agent** drafts the reviewer judgments blind to variant and score, as in ADR 0026.
- **Claude (chat)** receives no holdout text (ADR 0024 item 7). It may receive the committed report, which holds counts and IDs only, for a second reading.
- **Readers of the gate report** (SiLab): they need the verdicts, the limits and the evidence behind the recommendation, without opening the repo.

## Goals
- Score every step 7 run on the holdout with the design §6 metrics:
  - extraction against pass 1;
  - grouping against pass 2 (and pass 3 `EQUIVALENT`, of which there are none);
  - relationships and retrieval against pass 3, with stratum weights;
  - C's run-to-run variation over its three runs (MI-07).
- Apply AM-05's minimum counts and AM-11's distinct-unit floors, dependence-adjusted intervals and three readings, and give each gate row its §8.2 verdict.
- Apply §8.3 mechanically, and draft the recommendation with the evidence for it.
- Produce the gate report with the §9 contents and the known limits stated near the top.
- Reuse the existing evaluation code (`evaluation/`, `annotate/match.py`, `annotate/pool.py`) wherever it fits.

## Non-goals
- **No model calls on Bedrock except one approved run** *(amended 2026-12-11, plan decision 4)*: C's P2 on the 258 drawn pool pairs, about $0.16 with a $1 budget, under the step 7 guard. Everything else is computed from committed manifests and the gitignored run outputs. The reviewer judgments are drafted by Claude Code agents, which call no paid API.
- **No change to the frozen design, the gate targets, minimums, floors, unit labels, DEFF rule, B or the strata** (design §6.3 "Fixed in advance"). Nothing here is tuned after scoring.
- **No change to the AM-02 matching rule.** If the semantic check comes in under 90% (design §6.1), the report says so; revisiting the rule is dev work for a later spec.
- **The parity run (ablation 5, MI-06)** is not run. MI-05 is still open; the report lists it as not run.
- **No relabeling of the holdout**, including the negative-label review ADR 0026 declined.
- **A cost ceiling (AM-12).** Cost is reported, not judged (Open question 7).
- **The web application.** It comes only after a GO.

## User stories
- As the lead, I want one report that tells me what the holdout showed, what it can't show, and which outcome the pre-registered rules point to, so I can decide in one sitting.
- As the lead, I want to spend my time only on approvals and on the few judgments that could decide a FAILS, so that scoring doesn't cost me hours.
- As a reader of the gate report, I want every rate with its numerator, denominator, interval and count status, and every limit of the reference labels stated next to the rates that depend on them.

## Functional requirements
- **FR-1: Inputs and guard.** Scoring reads:
  - the adopted references: pass 1, pass 2 and pass 3 (`adoption.json`, `pass3-adoption.json`);
  - the pool (`pool.json`) and its strata;
  - the step 7 chain outputs listed in `holdout-step7.json`, and their run manifests;
  - the split manifest (bootstrap strata, design §3.2).

  It checks every input against its committed hash, and refuses to score if any differs, naming the file. It makes no network or model call.
- **FR-2: Variants scored.** Every entry in `holdout-step7.json`:
  - C (runs 1 to 3), B (W and P1), A;
  - ablation 1 (C without scope), ablation 2 (embeddings alone vs issue-filtered at K ∈ {5, 10, 20, 50}), ablation 3 (C's pairwise vs B's whole-list on the same E1);
  - ablation 4 (C with gpt-oss-20b and gpt-oss-120b).

  Only the gate run of C on Qwen3 32B fills the gate table (Open question 1). Every other result goes in a comparison table, never counted.
- **FR-3: Extraction (design §6.1, §6.2; AM-02).** Recall, precision (duplicates excluded), kind accuracy and the error counts (missed, invented, merged, split, bad span, wrong kind, duplicate), per variant, separately for claims and recommendations. It uses the existing matcher and `evaluation/extraction.py`. Long-attachment comments are also reported separately (contamination log, 2026-12-03 DS-03 deviation).
- **FR-4: Canonicalization (§6.2; AM-07).**
  - Precision over predicted same-cluster occurrence pairs with both ends matched. A pair within one gold group is `EQUIVALENT`; a pair across gold groups takes its pass 3 label (S1 for C, exact).
  - False-merge rate, cluster-level precision and recall.
  - Inspection list: every predicted cluster of size ≥ 2, up to the 20 largest.
- **FR-5: Retrieval (§6.2, §5.3.2).**
  - Pooled Recall@K for K ∈ {5, 10, 20, 50}, per occurrence pair and per group pair, with the conflict subset separately.
  - Weighted by pool ÷ drawn per stratum and sub-stratum, with pass 2 within-group pairs at weight 1.
  - Candidate efficiency.
  - The S5 cross-issue sample is reported as raw counts only, as a sensitivity bound.
- **FR-6: Relationships (§6.2).**
  - Direct-conflict precision for C, exact from S1.
  - The conflict coverage floor (≥ 0.5) and relationship recall, weighted.
  - Per-label P, R and F1 with a confusion matrix, and the abstention rate. These are conditional on labeled pairs and weighted. They include B's P1 on the drawn pool.
  - The rarity finding (§6.2, §8.1): conflicts per labeled pair, and the weighted estimate of conflicts in the eligible pool, with intervals.
- **FR-7: Engineering, stability and cost.**
  - Structured-output validity (valid after ≤ 2 retries ÷ calls) per model and stage, from the run manifests.
  - Stability over C's three runs (MI-07): occurrence-set Jaccard (AM-02 matching between runs), cluster pairwise F1 between runs, and pair-label κ on shared pairs.
  - Cost: measured tokens and dollars per stage and per variant, and a projection per 1,000 comments labeled **projection** (scaled by text volume and by candidate pairs, as in design §6.2).
- **FR-8: Other §6.2 rows, reported but not gate rows** (Open question 4):
  - scope field agreement;
  - evidence link P and R, status accuracy and explicit vs inferred;
  - premise links (`JUSTIFIED_BY`);
  - issue coverage.
- **FR-9: Uncertainty (§6.3; AM-11).** For every metric:
  - x, n and J;
  - p̂ (or R̂, weighted);
  - the plain and the adjusted Wilson 95% interval, DEFF or the fallback used (p̂ at 0 or 1; J < 10);
  - a cluster-bootstrap interval with B = 10,000 and a recorded seed, or "degenerate";
  - concentration: distinct units, the largest single-unit share of errors and of the denominator, the leave-one-out range, and the **concentrated** and **few units** flags.

  Unit labels follow the §6.3 table. Weighted rates use the §6.3 weighted form.
- **FR-10: Verdicts (§8.1, §8.2).** For each of the seven gate rows:
  - the count reading, from raw labeled items and distinct units only;
  - the observed and statistical readings;
  - one verdict: FAILS, MEETS (confirmed or compatible), BELOW TARGET or DIRECTIONAL (with its observed reading).

  Every MEETS (compatible) gets the "data also consistent with a true rate as low as L" sentence.
- **FR-11: Reviewer judgments (§6.1 semantic check, §6.2 source attribution, §8.3 reviews; Open question 2).**
  - **Semantic check:** 50 random matched (gold, prediction) pairs from the gate run, seed recorded. Does the prediction mean the same as the gold occurrence?
  - **Source attribution:** every gate-run prediction (199 in C run 1; the design allows all or a random 200). Does its span verify exactly at its locator, and does it express the normalized statement? Fuzzy matches are counted and are never correct for the gate.
  - **§8.3 review list:** every false merge, false conflict, wrongly attributed evidence link and missed issue in the gate run, plus the comment unit behind every concentrated metric. Each gets a one-line reason, by ID.

  A fresh Claude Code agent drafts these, blind to variant and to any score. The lead's part is set by Open question 2.
- **FR-12: Recommendation (§8.3).**
  - The report applies the §8.3 rules in order and states which one fires and why: STOP/REFRAME, NARROW, GO, or "no automatic outcome".
  - If no rule fires automatically, Claude Code drafts a recommendation with the evidence for and against each outcome. It marks the draft as its own and leaves the decision to the lead.
  - The lead's decision and reason are recorded in the report and in a new ADR.
- **FR-13: The gate report.** A committed Markdown report holding:
  - every SiLab §7.9 item, or a pointer to where it already lives;
  - the design §9 contents;
  - the known limits (FR-14), near the top.

  It holds counts, IDs and hashes, and never comment text, model output or label text (SP-01). Representative failures in the error taxonomy are cited by occurrence or pair ID. A committed JSON scorecard holds the same figures for re-checking, and records its inputs' hashes, the code commit and the bootstrap seed.
- **FR-14: Known limits, stated near the top and repeated next to every rate that depends on them.**
  1. **Pass 1 and 2 reference:** "Claude-drafted, lead-reviewed (quick pass, about 90 seconds per batch)". 348 of 348 items were answered Agree, and an Agree rate from a quick pass says little about draft quality (ADRs 0024, 0025).
  2. **Pass 3 reference:** "Claude-labeled; the lead reviewed the 4 positive labels (2 Agree, 1 Disagree, 1 Not sure); 254 negative labels unreviewed" (ADR 0026). Unreviewed negatives can make recall read too high and S1 precision too low. Blindness of the labeling agents rested on instructions only. The second reading agreed on 48 of 50 pairs, Claude against Claude.
  3. **Shared blind spots (assumption):** both the reference and the evaluated system come from language models, so agreement may read higher than it would against people. No agreement between people was measured anywhere in the spike (ADR 0019).
  4. **Conflicts:** 3 conflict labels against AM-05's 30, so relationship rates are directional. The rarity finding is reported as a finding, not as evidence that conflict detection works or doesn't.
  5. **Parity (ablation 5, MI-06):** not run. Local hosting is untested.
  6. **Holdout size:** stopped at 20 comments, below the pre-registered floor of 30 (ADR 0025), so the rows in the Problem table can't be gate-counting.
  7. **Deviations:** the contamination and deviation log in full, including the DS-03 section choice and the batch 1 history.
  8. **Development figures:** dev annotations are Claude's (ADR 0020) and are never gate results.
- **FR-15: Separate streams (§9; MI-04; Open question 5).** Dev and challenge-set results already measured in spec 007, in their own tables, labeled as not counting. No Claude-run or interim results exist; the report says so.
- **FR-16: Privacy and logging (SP-01).** Terminal output holds file paths, hashes and counts. The committed report and scorecard hold counts, rates and IDs. Holdout text appears only in gitignored `data/work/` (the judgment tasks and the review page).

## Acceptance criteria
- **AC-1:** Given an input file whose hash differs from its committed record, when scoring runs, then it exits non-zero, names the file, and writes nothing.
- **AC-2:** Given hand-built occurrences with known matches, when extraction is scored, then recall, precision (duplicates excluded) and each error count equal the hand-computed values.
- **AC-3:** Given hand-built predicted clusters over gold groups and pass 3 labels, when canonicalization is scored, then within-group pairs count as `EQUIVALENT`, cross-group pairs take their pass 3 label, and pairs with an unmatched end are left out of the denominator.
- **AC-4:** Given hand-built strata (pool, drawn) and labels, when a weighted rate is computed, then R̂ = Σwᵢyᵢ ÷ Σwᵢ with wᵢ = N_h ÷ n_h, S5 pairs never enter it, and the raw x and n are reported beside it.
- **AC-5:** Given items with known unit labels, when the adjusted interval is computed, then:
  - DEFF matches the §6.3 formula, floored at 1;
  - p̂ = 0 or 1 gives n_eff = J (unweighted) or min(J, n_Kish) (weighted);
  - J < 10 caps n_eff at J and sets **few units**;
  - weighted n_eff never exceeds the raw n.
- **AC-6:** Given a metric with no errors, when the bootstrap runs, then it is reported as degenerate. Given the same seed twice, it gives the same interval.
- **AC-7:** Given a row whose raw count or distinct units are below its §8.1 minimum, when verdicts are assigned, then its count reading is directional, and it is DIRECTIONAL unless its adjusted upper bound is below target, in which case it is FAILS. This holds whatever its p̂.
- **AC-8:** Given verdict sets for each §8.3 case, when the recommendation rule runs, then:
  - any FAILS on attribution, canonical precision or extraction recall gives STOP/REFRAME;
  - all MEETS gives GO;
  - the NARROW pattern gives NARROW;
  - anything else gives "no automatic outcome".
- **AC-9:** Given the real inputs, when the report and scorecard are written, then neither holds any string of 30 or more characters that appears in the holdout comment text, model output or label text.
- **AC-10:** Given the report, then it contains each FR-14 limit by its fixed wording, and the §8.3 rule outcome.
- **AC-11:** Given judgment tasks for the drafting agent, then no task holds a variant, run ID, stratum, score or predicted label.

## Non-functional requirements
- **Cost:** one Bedrock run (C's P2 on the pool, about $0.16, budget $1; plan decision 4), otherwise $0. The judgment agents run in Claude Code and call no paid API. If a model call turns out to be needed, Claude Code stops and gives an estimate first.
- **Reproducibility:** the same inputs and seed give the same scorecard, byte for byte. The scorecard records every input hash, the code commit, the design's version and hash, and ADR 0026 as the amendment in force.
- **Privacy:** as FR-16. Holdout text goes only to Claude Code agents (ADR 0024 item 7), never to Claude (chat).
- **Prompt injection (SP-02):** the judgment agent gets comment text inside delimited data blocks, its output is schema-validated, and each judgment is tied to a known task ID.
- **Tests:** not required for `pipeline/` spike code. AC-1 to AC-11 are proposed as tests, because a wrong formula or a leak would invalidate the gate.
- **Lead time:** about 1 to 1.5 hours in all, as estimated under Open questions.

## Data
- **Inputs (committed):**
  - `frozen-step5.json` and `holdout-step7.json`;
  - the step 7 run manifests;
  - `pool.json`, `adoption.json`, `pass3-adoption.json` and `holdout-log.json`;
  - the split manifest;
  - `docs/contamination-log.md`.
- **Inputs (gitignored):**
  - the chain outputs in `data/work/runs/`;
  - the adopted pass 1, 2 and 3 references in `data/annotations/`;
  - the frozen page text.
- **Outputs (gitignored):** judgment tasks, the agent's judgments, the lead's review clicks, and a per-item detail file for the error taxonomy, in `data/work/gate/`.
- **Outputs (committed):**
  - the scorecard JSON (proposed `data/manifests/gate/scorecard.v1.json`);
  - the gate report (proposed `docs/gate-report.md`);
  - the judgment adoption record (counts and hashes);
  - the decision ADR.

## Open questions
Each has a recommendation. Lead time is an estimate (assumption).

- [x] **1. Which C run fills the gate table?** The design runs C three times but doesn't say which one is gated.
  - *Recommendation:* **run 1 (`C`)**. Spec 008 already treats it as the main run (B's W and ablations 1 and 3 are built on its E1), and it was named before any score existed. Runs 2 and 3 get the same full table under stability, and the report gives the range of each gate metric across the three runs.
  - *Alternatives:* the worst of the three, which is conservative but chosen by score, or the mean, which no verdict rule is defined for.
- [x] **2. Who makes the reviewer judgments (FR-11)?** The design asks a reviewer to confirm the semantic check (50 pairs), source attribution (up to 199 predictions) and the §8.3 review list.
  - *Recommendation:* a fresh Claude Code agent drafts every judgment blind (as in ADR 0026). The lead reviews only the **"no" judgments**: a mismatch, or a span that doesn't express its statement. Those are the errors that could produce a FAILS and so a STOP. "Yes" judgments stand unreviewed, and the report describes them as "Claude-judged; the lead reviewed the N negative judgments".
  - **Lead time:** about 5 to 15 minutes on a review page like pass 3's. This assumes 10 to 40 "no" judgments; the count is known before the review starts.
  - This changes design §6.1 and §6.2's "an annotator / a reviewer confirms" to "Claude Code drafts, the lead reviews negatives". It needs **ADR 0027** (design v1.2) and a deviation-log entry, because it comes after the holdout read.
  - *Alternatives:* (a) the lead judges all of it: about 250 items, 45 to 90 minutes. (b) Claude only, with no lead review: zero minutes, but a FAILS on attribution would rest on Claude's judgment alone, and the report would have to say so.
- [x] **3. Who writes the report and the recommendation?** Design §4 step 9 and D-04 say "Claude (chat) + team" analyze results. But Claude (chat) may not see holdout text, and the error taxonomy needs it.
  - *Recommendation:* Claude Code computes the scorecard and drafts the whole report, including the error taxonomy by ID and the §8.3 outcome. Optionally, the lead pastes the committed report (counts and IDs only) into Claude (chat) for an independent second reading before deciding. Record this in ADR 0027 with item 2.
  - **Lead time:** about 30 minutes to read the report and record a decision, plus 10 minutes if the lead takes up the Claude (chat) reading.
- [x] **4. Non-gate §6.2 rows (FR-8): score them, or leave them out?**
  - *Recommendation:* score scope, evidence links, evidence status, premise links and issue coverage. They need only code, they're in §6.2, and they inform NARROW ("source linking works").
  - Skip the check against EPA's response to comments (-0839, A-06), which needs reading a long agency document and isn't a gate metric. The report lists it as not done.
- [x] **5. Include the dev and challenge-set results as separate streams (FR-15)?** ADR 0022 item 9 kept dev scores from the lead until holdout annotation ended. It ended with the pass 3 adoption on 2026-12-11.
  - *Recommendation:* yes, in their own tables labeled "development, not counting", as design §9 asks.
  - If the lead later adds the negative-label review ADR 0026 declined, that would be holdout annotation after seeing dev scores. Log it then.
- [x] **6. Where the report lives.**
  - *Recommendation:* commit `docs/gate-report.md` and `data/manifests/gate/scorecard.v1.json`. Both hold holdout scores, which is allowed now that annotation has ended, and counts and IDs only.
  - Record the lead's decision in ADR 0028 and a new register entry.
- [x] **7. Cost ceiling (AM-12, Open).**
  - *Recommendation:* report cost only (AM-12 option (a)) and close AM-12 that way for the spike. A ceiling chosen now, with holdout results in hand, would be post hoc. The report gives measured cost and the projection, and leaves the ceiling to the GO decision's follow-up.

## Lead time, in total (assumption)
| Step | Time |
|---|---|
| Read and approve this spec and its open questions | 15 to 20 min |
| Approve the plan and ADR 0027 (one sitting) | 10 to 15 min |
| Review the "no" judgments (Open question 2) | 5 to 15 min |
| Read the report and record the decision | 30 min (plus 10 with the optional Claude (chat) reading) |
| **Total** | **about 1 to 1.5 hours** |

## Related
- Experiment design v1 §6, §8 and §9, as amended by ADR 0026 (v1.1); SiLab §6.5, §7.9 and §7.10.
- ADRs 0019, 0020, 0022 (pool, weights, counting), 0024 (reviewed drafts), 0025 (stop at 20), 0026 (pass 3).
- Register: AM-01 to AM-12, MI-04, MI-06, MI-07, D-04, SP-01, SP-02.
- Spec 006 (matcher, references), spec 007 (evaluation code, dev scores, challenge set), spec 008 (step 7 runs, pool, pass 3).
- `docs/contamination-log.md`.
