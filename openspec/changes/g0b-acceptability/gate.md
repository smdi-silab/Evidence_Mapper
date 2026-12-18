# Gate

<!-- Written before any scored run. Every threshold, stop criterion and fallback is fixed here first.
     After the first scored run, a change to any of them needs a new ADR.
     Mark every assumption with "(assumption)". The lead owns the thresholds. -->

Items marked **(proposed)** came from Claude Code, not from the lead's decisions of 2026-12-17. The lead approved all of them on 2026-12-18, before any scored run, including the W threshold of 0.10 on the point estimate. Everything else repeats a decision the lead made on 2026-12-17 (see `proposal.md`).

## Question and hypothesis

**Question:** At memoryless U2, does a person working from the same instructions as the Claude readers accept the Claude readers' labels? Can the two readers agree, and can Qwen3 32B output the unit validly?

**Hypothesis (assumption, falsifiable):** memoryless U2 clears all three bars:
- **A**, Claude-against-Claude agreement, as in G0;
- **V**, Qwen3 32B validity, as in G0;
- **W**, the CLAUDE WRONG rate, the new bar.

Basis:
- G0's U2 cleared A (lower bound 0.832) and V (173/174). Memoryless U2 drops a rule rather than adding one, so A and V shouldn't fall (assumption).
- In the 2026-12-17 explore session's tagging of G0's anchor, rubric v1.1 sided with the readers in most of the disagreements (exploratory, made after the scores).

The hypothesis is false if memoryless U2 misses any bar.

## Stage and inputs

**Stage:** extraction (the unit it counts in). No pipeline stage's behavior changes.

**The unit, memoryless U2:**
- G0's U2: for each grid sentence, 0 to n propositions, each with a kind (SiLab §4.4) and a normalized statement.
- **Changed:** a proposition is listed under every sentence that states it. "Once per comment" and the fuller-mention rule (rubric §2.3, restatements) don't apply.
- **Unchanged (proposed):** a pasted second copy of a page or letter (rubric §1.1, duplicate text) is still read once.

**Inputs:**
- **Text:** freeze `EPA-HQ-OW-2023-0222.v1`, split `EPA-HQ-OW-2023-0222.v1.split1`.
  - **For A and V:** dev30 (`EPA-HQ-OW-2023-0222.v1.dev30`), on G0's committed grids (`data/manifests/g0/EPA-HQ-OW-2023-0222.v1.dev30.grids.json`, SHA-256 `a34775eb…77b0`).
  - **For W:** a new anchor set (see Data), with its grid built by G0's grid code (`sentences()` over each segment, no filters).
- **Readers (new reads, not gold):**
  - Two Claude agents, reader A on Opus and reader B on Sonnet (ADR 0020), read memoryless U2 on dev30 and on the anchor.
  - The lead reads the anchor (stage 1) and tags the disagreements (stage 2).
- **Predicted:** Qwen3 32B outputs with prompt `g0-u2/v2`, for validity only. They are never scored for content.
- **No adjudicated gold is used.** G0's R1 to R3 aren't measured again.

## Metrics

| Metric | Numerator | Denominator | Unit |
|---|---|---|---|
| **A. Agreement F1** (reader A against reader B, dev30) | 2 × Σ min(count_A, count_B) | reader A's positives + reader B's positives | (sentence, kind) counts |
| **V. Validity** (all scored runs pooled) | Qwen3 32B calls whose final output is valid | all calls made, excluding infrastructure errors | model calls |
| **W. CLAUDE WRONG rate** (per reader, on the anchor; the gate value is the mean of A and B) | units in the differences the lead tagged CLAUDE WRONG | units compared: Σ max(count_lead, count_reader) | (sentence, kind) counts |
| Raw agreement, lead against Claude (reported only) | 2 × Σ min(count_lead, count_reader), mean of A and B | lead's positives + the reader's positives | (sentence, kind) counts |
| Raw gap (reported only) | A–B F1 on the anchor minus the raw agreement | | |
| SLIP share and BOTH OK share (reported only) | units in differences tagged SLIP (or BOTH OK) | all units in differences | (sentence, kind) counts |
| W split (reported only) | CLAUDE WRONG units where the reader listed more than the lead (extra) / where it listed fewer (missed) | all CLAUDE WRONG units | (sentence, kind) counts |

**Definitions:**
- **Kinds must match.** Counts are per (sentence, kind), and "positive" means "has that kind". A and the raw agreement use G0's U2 rule: matched = Σ min of the two counts. Statements aren't compared for matching.
- **A difference** is a (sentence, kind) where the lead's count differs from a reader's. Its size is |count_lead − count_reader| units.
- **Stage 2 items:**
  - Each distinct reading of a (sentence, kind) that differs from the lead's is one item.
  - When both readers have the same count there, one item stands for both readers, and its tag applies to both.
  - The lead sees their own count and statements and the other reading's count and statements. The lead isn't told which reader wrote it, or whether both did.
  - Items are shown in an order shuffled with a recorded seed.
- **Tags.** The question for every item: "Under the instructions, is the other reading defensible, and was yours?"
  - **CLAUDE WRONG:** the other reading isn't defensible, whether or not the lead's is.
  - **SLIP:** the other reading is defensible, and the lead's isn't.
  - **BOTH OK:** both are defensible; a careful reviewer could choose either.
  - One tag covers every unit of the item's difference **(proposed)**.
- **W per reader** = Σ over that reader's differences tagged CLAUDE WRONG of |count_lead − count_reader|, divided by Σ max(count_lead, count_reader) over every (sentence, kind) on the anchor where either has a positive.
- **The gate value is the mean of W_A and W_B** (as G0's G took the mean of lead–A and lead–B).
- **Valid call:** as in G0. The final output, after the existing retry policy (at most 2 retries), parses against the U2 list schema (`evaluation/g0/schemas.py`) and fits its call's grid:
  - no unknown or repeated unit IDs;
  - not truncated.

  Retries and infrastructure errors are counted and reported separately.

**Intervals:**
- **A:** a comment-clustered bootstrap over the 30 dev30 comments, one stratum, B = 10,000, seed recorded, 2.5th and 97.5th percentiles (as in G0).
- **W:** the same bootstrap over the anchor comments. The interval is reported but isn't the bar **(proposed)**.
- **V:** plain Wilson, and adjusted Wilson with n_eff equal to the number of distinct calls, as in G0. Reported only.

**Reported with A (no bar):** A minus the shuffle baseline (reader B's per-unit counts permuted within each comment, 1,000 permutations, seed recorded), and A for -0313 and -0338 against the other 28, as in G0.

**G0 comparison (reported only, not like for like):**
- G0's anchor: 94 units compared for lead against reader A, of which 49 differed (52%); 88 for lead against reader B, of which 41 differed (47%).
- G0 had no stage 2, so its W is unknown. If 20% of those differences had been CLAUDE WRONG, W would have been about 0.10 (assumption, for scale only).

## Pass threshold

| Metric | Target | Must pass? |
|---|---|---|
| A. Agreement | lower bound of the comment-clustered 95% interval ≥ **0.70**, on all 30 dev30 comments (as G0) | yes |
| V. Validity | ≥ **99%** observed, all scored runs pooled (as G0) | yes |
| W. CLAUDE WRONG rate | mean of W_A and W_B ≤ **0.10**, point estimate (lead, 2026-12-18) | yes |
| Raw agreement, gap, shares, W split | none | no; they inform the unit ADR and G1 |

**Decision rule:** the gate passes if memoryless U2 clears A, V and W.

**What the W bar implies (proposed value):** at most 1 in 10 of the units where the lead or a reader has a positive may be one the lead judges indefensible.
- A threshold of 0.05 would demand near-perfect labels.
- A threshold of 0.15 would accept, for G1's gold, about one indefensible unit in seven.
- **Alternative, for the lead to choose instead:** a bar on the interval's upper bound (for example ≤ 0.15), which would also require enough data to confirm W.

## Stop criteria

The gate stops early, and reports what it has, when any of these happens:
1. **Bedrock spend reaches $1, or calls reach 300 attempts** (proposed). Each run prints its estimate first and refuses to go over budget. V is "not measured" for runs that didn't finish.
2. **A Claude reader's output fails grid validation, after one re-read each,** for more than 2 of the 30 dev30 comments, or for more than 1 anchor comment. The metric that depends on it (A or W) is "not measured". This is a tooling failure, not a finding.
3. **Anchor contamination:**
   - **Trigger:** the lead sees Claude or model output for an anchor comment before labeling it in stage 1.
   - **Response:** that comment is replaced by the next one in the anchor order, and the replacement is logged.
   - **Stop:** a third replacement, or one that would take the anchor above **330 grid sentences** (assumption: 80 minutes at 15 seconds per sentence), stops the anchor. W is then "not measured", and the fallback applies.
4. **Out of order:** stage 2 can't start until stage 1 is complete and both readers' anchor reads are imported. The tooling refuses this; if it happens anyway, the gate stops.
5. **Holdout touched:** any holdout text or label read during G0b stops the gate. The event goes into `docs/contamination-log.md`, and the lead decides how to go on.
6. **Timebox (proposed):** if the scored runs and both stages aren't finished by 2027-01-31, the gate reports what it has, and the lead decides whether to extend.

## Fallback if the gate fails

Decided now **(proposed)**. Each fallback is used at most once.

1. **V fails and A passes:** make one build fix to the U2 output (smaller calls, constrained output or new output limits), then re-measure V once, with the same runs and bar. The fix is recorded in `results.md`. If V fails again, the gate fails.
2. **W fails (or isn't measured):** STOP for Claude-made gold. The "Lead-labeled reference" item on the roadmap goes ahead as a priced proposal, as G0's fallback 3 set out. The W split and the stage 2 tags are reported as input for any rubric revision. They don't make up a pass.
3. **A fails:** STOP. Memoryless U2 can't be the unit. The lead decides whether to return to G0's U2 under a new proposal, or to go on with the lead-labeled reference.
4. **More than one bar fails:** the first matching fallback above, in the order W, A, V, applies. The others are reported.

## Minimum counts and distinct-unit floors

| Metric | Minimum n | Distinct-unit floor |
|---|---|---|
| A. Agreement | ≥ 100 positives, reader A + reader B | all 30 dev30 comments read validly by both readers |
| V. Validity | ≥ 150 calls pooled | calls covering all 30 dev30 comments |
| W. CLAUDE WRONG rate | ≥ 150 units compared per reader **(proposed)** | ≥ 10 anchor comments, with both strata present (see Data) **(proposed)** |
| Reported-only metrics | none | none |

Below a minimum, a metric is DIRECTIONAL and can't clear its bar.

Why W's minimum is 150: G0's anchor gave 88 to 94 units compared. The new anchor is about three times larger (Data), so it should give 200 or more (assumption). It still sits above AM-05's floor of 30 if positives are sparser than expected.

## Data

**A and V:** dev30, all 30 comments, on G0's committed grids.

**The anchor** **(proposed selection rule; metadata only)**:
- **Pool:** the never-annotated dev clusters of split1. Exclude:
  - dev30;
  - the 23 pilot comments (task10 a to d);
  - G0's anchor order (all 11 comments in `data/manifests/g0/anchor.json`, since the lead has seen Claude's labels on its first 8);
  - any comment with fewer than 5 grid sentences.
- **Short stratum:** comments with 5 to 40 grid sentences, taken in split order until the stratum holds at least 150 sentences.
- **Long stratum:** comments with more than 40 grid sentences, taken in split order, at most 2.
  - Each is cut to its first 60 grid sentences (assumption: memoryless U2 makes a cut valid, since no restatement rule reaches outside the cut).
  - The cut is fixed in the grid. Readers and the lead see only the cut.
- **Order:** a computed anchor order, with spare comments for replacements (stop criterion 3).
  - It's computed from counts only, then committed with its hash before any reader runs.
  - It's never changed after any Claude or model output exists for it.
- **Expected size:** about 270 sentences (assumption), within the 330-sentence cap.

**Prompt smoke test (proposed):** prompt `g0-u2/v2` runs once on the 23 pilot comments, unscored. Only format problems may be fixed. No prompt is changed after any dev30 validity result.

**Holdout:** G0b never touches the holdout (AM-06). The 187 remaining holdout clusters stay as G0's contamination-log entry left them.

**Reserved:** the dev clusters the anchor doesn't use stay reserved for G1.

## Budget and timebox

- **Bedrock (proposed):**
  - Ceiling: $1 and 300 attempts, smoke runs included.
  - Estimate (assumption): about $0.16. G0's U2 runs cost $0.049 to $0.051 each, so 3 runs plus a smoke run at about $0.013 come to that. Memoryless output may run a little longer.
  - Use `--estimate-only` first, and show the estimate to the lead before the runs.
- **Claude readers:** Claude Code sessions, no API spend.
  - About 1.5 million input tokens, for 2 readers over dev30 and the anchor (assumption).
  - The exact model IDs of both readers are recorded for every read.
- **Lead time** (assumption): about 2.5 to 3 h:
  - reading the instruction file and rubric sections, about 20 min;
  - stage 1, 60 to 75 min, at 12 to 15 s per sentence;
  - stage 2, 15 to 20 min, at about 20 s per item for 40 to 60 items;
  - reviewing the artifacts and results, about 1 h.
- **Calendar (proposed):** everything finished by 2027-01-31.

## Frozen before the holdout check

G0b has no holdout check. Instead, everything below is fixed and hashed before the first scored read or run. It is recorded in a G0b freeze manifest under `data/manifests/g0b/` (path set in `design.md`), and committing that manifest is the freeze:
- **Grids:** the grid code (commit and file hashes, G0's code reused), the anchor grid (unit IDs and offsets, no text), the anchor order, and the long-stratum cuts. The dev30 grids file is referenced by its hash.
- **Instructions:**
  - the memoryless reader instruction file;
  - the lead's stage 1 instructions (the same rules as the readers', plus how to use the page);
  - the stage 2 tag definitions as worded on the page.
  - Also: rubric v1.1 (SHA-256 recorded) and issue list v1.
- **Model:** prompt `g0-u2/v2`, the output schema, chunk size, output token limit, temperature, reasoning effort, the retry policy, and Bedrock `qwen.qwen3-32b-v1:0`.
- **Readers:** the Claude reader model IDs.
- **Scoring:** the U2 matching rule, the W definition, the bootstrap B and seeds, the shuffle permutations and seed, and the stage 2 shuffle seed.
- **Thresholds:** the values in this file.

No file listed in `data/manifests/runs/frozen-step5.json` or `data/manifests/g0/frozen.json` is changed, and no frozen raw data is changed.

## Decision fed

G0b feeds iteration 2's unit choice and the source of G1's gold (ADR 0029; roadmap Next: "Lead-labeled reference", "Unit implementation", G1, G3).

| Result | Gate decision (proposed mapping) | What follows |
|---|---|---|
| A, V and W clear | **GO** | Memoryless U2 is the unit. An ADR amends rubric §2.3 (restatements), AM-02 and occurrence counting, and makes merging repeats part of G3. G1's gold is Claude reads reviewed by the lead, as in stage 2. "Lead-labeled reference" is dropped, and unit implementation, G1 and G3 are unblocked. |
| W fails or isn't measured (fallback 2) | **STOP** for Claude-made gold | The lead-labeled reference proposal goes ahead. The unit stays open, and it's reopened on that reference. |
| A fails, or V fails after fallback 1 (fallback 3) | **STOP** | The lead decides between G0's U2, under a new proposal, and the lead-labeled reference. |

Claude-reader and model results never count toward a gate (MI-04). Here A and V only qualify the unit. W is the lead's own judgment of Claude's labels.
