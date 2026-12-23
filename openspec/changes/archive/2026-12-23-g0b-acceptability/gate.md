# Gate

<!-- Written before any scored run. Every threshold, stop criterion and fallback is fixed here first.
     After the first scored run, a change to any of them needs a new ADR.
     Mark every assumption with "(assumption)". The lead owns the thresholds. -->

**History:**
- **2026-12-18, first approval.** The lead approved the first version (a two-stage design: blind labeling, then tagging each disagreement) on 2026-12-18.
- **2026-12-18, revision.** The lead replaced it the same day, before any scored run, with the review design below, so no ADR is needed.

**Who decided what:** items marked **(proposed)** came from Claude Code with this revision. The lead approved them on 2026-12-18, before any scored run. Everything else repeats a decision the lead made on 2026-12-17 or 2026-12-18 (see `proposal.md`).

## Question and hypothesis

**Question:** At memoryless U2, when the lead reviews a Claude reader's labels, how often does the lead disagree with a proposition or find one missing? Can the two readers agree, and can Qwen3 32B output the unit validly?

**Hypothesis (assumption, falsifiable):** memoryless U2 clears all three bars:
- **A**, Claude-against-Claude agreement, as in G0;
- **V**, Qwen3 32B validity, as in G0;
- **D**, the lead's disagree rate on reader A's labels, the new bar.

Basis:
- G0's U2 cleared A (lower bound 0.832) and V (173/174). Memoryless U2 drops a rule rather than adding one (assumption: A and V don't fall).
- In the 2026-12-17 explore session's tagging of G0's anchor, rubric v1.1 sided with the readers in most of the disagreements (exploratory, made after the scores).

The hypothesis is false if memoryless U2 misses any bar.

## Stage and inputs

**Stage:** extraction (the unit it counts in). No pipeline stage's behavior changes.

**The unit, memoryless U2:**
- G0's U2: for each grid sentence, 0 to n propositions, each with a kind (SiLab §4.4) and a normalized statement.
- **Changed:** a proposition is listed under every sentence that states it, and within one sentence only once. "Once per comment" and the fuller-mention rule (rubric §2.3, restatements) don't apply.
- **Unchanged:** a pasted second copy of a page or letter (rubric §1.1, duplicate text) is still read once.

**Inputs:**
- **Text:** freeze `EPA-HQ-OW-2023-0222.v1`, split `EPA-HQ-OW-2023-0222.v1.split1`.
  - **For A and V:** dev30 (`EPA-HQ-OW-2023-0222.v1.dev30`), on G0's committed grids (`data/manifests/g0/EPA-HQ-OW-2023-0222.v1.dev30.grids.json`, SHA-256 `a34775eb…77b0`).
  - **For D:** a new anchor (see Data), with its grid built by G0's grid code.
- **Readers (new reads, not gold):**
  - Reader A on Opus and reader B on Sonnet (ADR 0020) read memoryless U2 on dev30.
  - Reader A alone reads the anchor.
  - The lead reviews reader A's anchor labels.
- **Predicted:** Qwen3 32B outputs with prompt `g0-u2/v2`, for validity only. They are never scored for content.
- **No adjudicated gold is used.**

## Metrics

| Metric | Numerator | Denominator | Unit |
|---|---|---|---|
| **A. Agreement F1** (reader A against reader B, dev30) | 2 × Σ min(count_A, count_B) | reader A's positives + reader B's positives | (sentence, kind) counts |
| **V. Validity** (all scored runs pooled) | Qwen3 32B calls whose final output is valid | all calls made, excluding infrastructure errors | model calls |
| **D. Disagree rate** (the lead's review of reader A, anchor) | propositions the lead marked Disagree + Missing marks | reader A's propositions on the anchor + Missing marks | propositions |
| D by kind (reported only) | D's numerator for claims (or recommendations) | D's denominator for that kind | propositions |
| D split (reported only) | Disagree marks (or Missing marks) | D's numerator | propositions |
| Disagree reasons (reported only) | Disagree marks with each reason, when given | Disagree marks | propositions |
| D by stratum (reported only) | D's numerator in the short (or long) stratum | D's denominator in that stratum | propositions |

**Definitions:**
- **A** uses G0's U2 rule: kinds must match, and matched = Σ min of the two readers' counts per (sentence, kind). Statements aren't compared.
- **The review.** For each anchor sentence the lead sees reader A's propositions, each with its kind and statement, or "none". The lead judges by the readers' own rules, the memoryless instruction file and the rubric sections it names.
  - **Agree:** this is a proposition of this kind, stated in this sentence.
  - **Disagree:** it isn't a proposition (rubric §2.1), it's the wrong kind (§2.2), it isn't stated in this sentence, or it repeats another proposition listed on the same sentence.
  - **Missing:** a proposition stated in this sentence isn't listed. The lead marks once per missing proposition, with a kind.
- **Splitting.** One listed proposition that should be two (§2.3) is **Agree** on the listed one and **Missing** for the other. Two listed propositions that should be one is **Agree** on one and **Disagree** on the extra.
- **Statements** are judged only as far as they identify the proposition. Their wording quality belongs to G3.
- **Disagree reasons (proposed):** optional, one click from a fixed list: not a proposition, wrong kind, wrong sentence, repeat on this sentence, other. They are reported, not scored.
- **Every proposition gets a mark.** The review isn't complete until every one of reader A's anchor propositions is marked Agree or Disagree. Sentences with no Missing mark count as having nothing missing.
- **Valid call:** as in G0. The final output, after the existing retry policy (at most 2 retries), parses against the U2 list schema (`evaluation/g0/schemas.py`) and fits its call's grid:
  - no unknown or repeated unit IDs;
  - not truncated.

  Retries and infrastructure errors are counted and reported separately.

**Intervals:**
- **A:** a comment-clustered bootstrap over the 30 dev30 comments, one stratum, B = 10,000, seed recorded, 2.5th and 97.5th percentiles (as in G0).
- **D:** the same bootstrap over the anchor comments, reported but not the bar.
- **V:** plain Wilson, and adjusted Wilson with n_eff equal to the number of distinct calls, as in G0. Reported only.

**Reported with A (no bar):** A minus the shuffle baseline (reader B's per-unit counts permuted within each comment, 1,000 permutations, seed recorded), and A for -0313 and -0338 against the other 28, as in G0.

## Pass threshold

| Metric | Target | Must pass? |
|---|---|---|
| A. Agreement | lower bound of the comment-clustered 95% interval ≥ **0.70**, on all 30 dev30 comments (as G0) | yes |
| V. Validity | ≥ **99%** observed, all scored runs pooled (as G0) | yes |
| D. Disagree rate | ≤ **0.10**, point estimate (lead, 2026-12-18) | yes |
| Reported-only metrics | none | no; they inform the unit ADR, G1 and any rubric revision |

**Decision rule:** the gate passes if memoryless U2 clears A, V and D.

**What the D bar implies:** at most 1 in 10 of the propositions in the reviewed reference (reader A's, plus the ones the lead finds missing) is one the lead disagrees with or had to add.

## Stop criteria

The gate stops early, and reports what it has, when any of these happens:
1. **Bedrock spend reaches $1, or calls reach 300 attempts.** Each run prints its estimate first and refuses to go over budget. V is "not measured" for runs that didn't finish.
2. **A Claude reader's output fails grid validation, after one re-read each:**
   - for more than 2 of the 30 dev30 comments (either reader): A is "not measured";
   - for more than 1 anchor comment (reader A): D is "not measured".

   This is a tooling failure, not a finding.
3. **Out of order:** the review can't start until reader A's anchor reads are imported. The tooling refuses this; if it happens anyway, the gate stops.
4. **Holdout touched:** any holdout text or label read during G0b stops the gate. The event goes into `docs/contamination-log.md`, and the lead decides how to go on.
5. **Timebox:** if the scored runs and the review aren't finished by 2027-01-31, the gate reports what it has, and the lead decides whether to extend.

## Fallback if the gate fails

Each fallback is used at most once.

1. **V fails and A passes:** make one build fix to the U2 output (smaller calls, constrained output or new output limits), then re-measure V once, with the same runs and bar. The fix is recorded in `results.md`. If V fails again, the gate fails.
2. **D fails (or isn't measured)** **(proposed; this replaces "go ahead with the lead-labeled reference")**:
   - STOP for Claude-made gold.
   - The D split, D by kind and the Disagree reasons are reported.
   - The lead decides, in a new proposal, between:
     - a rubric revision aimed at the reasons, re-measured on a fresh anchor;
     - the lead-labeled reference.
   - Nothing is re-measured within G0b.
3. **A fails:** STOP. Memoryless U2 can't be the unit. The lead decides whether to return to G0's U2 under a new proposal.
4. **More than one bar fails:** the first matching fallback above, in the order D, A, V, applies. The others are reported.

## Minimum counts and distinct-unit floors

| Metric | Minimum n | Distinct-unit floor |
|---|---|---|
| A. Agreement | ≥ 100 positives, reader A + reader B | all 30 dev30 comments read validly by both readers |
| V. Validity | ≥ 150 calls pooled | calls covering all 30 dev30 comments |
| D. Disagree rate | ≥ 150 propositions in D's denominator | ≥ 10 anchor comments, with both strata present |
| Reported-only metrics | none | none |

Below a minimum, a metric is DIRECTIONAL and can't clear its bar.

Why D's minimum is 150: at G0's density, reader A listed 74 propositions on 97 sentences. So an anchor of about 270 sentences should give 200 or more (assumption). Memoryless U2 adds to that.

## Data

**A and V:** dev30, all 30 comments, on G0's committed grids.

**The anchor (selection rule; metadata only):**
- **Pool:** the 91 never-annotated dev clusters of split1. Exclude:
  - dev30;
  - the 23 pilot comments (task10 a to d);
  - G0's anchor order (all within dev30);
  - any comment with fewer than 5 grid sentences.
- **Short stratum:** comments with 5 to 40 grid sentences, taken in split order until the stratum holds at least 150 sentences.
- **Long stratum:** comments with more than 40 grid sentences, taken in split order, at most 2.
  - Each is cut to its first 60 grid sentences (assumption: memoryless U2 makes a cut valid).
  - The cut is fixed in the grid. Reader A and the lead see only the cut.
- **Order:** computed from counts only, then committed with its hash before any reader runs.
- **Expected size:** about 270 sentences (assumption), and no more than 330.

**Prompt smoke test:** prompt `g0-u2/v2` runs once on the 23 pilot comments, unscored. Only format problems may be fixed. No prompt is changed after any dev30 validity result.

**Holdout:** G0b never touches the holdout (AM-06).

**Reserved:** the dev clusters the anchor doesn't use stay reserved for G1.

## Budget and timebox

- **Bedrock:**
  - Ceiling: $1 and 300 attempts, smoke runs included.
  - Estimate (assumption): about $0.16. G0's U2 runs cost $0.049 to $0.051 each, so 3 runs plus a smoke run at about $0.013 come to that.
  - Use `--estimate-only` first, and show the estimate to the lead before the runs.
- **Claude readers:** Claude Code sessions, no API spend.
  - About 1.3 million input tokens (assumption).
  - The exact model IDs are recorded for every read.
- **Lead time** (assumption): about 1.5 to 2 h:
  - reading the rules, about 20 min;
  - the review, 30 to 45 min, at 7 to 10 s per sentence;
  - reviewing the artifacts and the results, about 1 h.
- **Calendar:** everything finished by 2027-01-31.

## Frozen before the holdout check

G0b has no holdout check. Instead, everything below is fixed and hashed before the first scored read or run. It is recorded in `data/manifests/g0b/frozen.json`, and committing that manifest is the freeze:
- **Grids:** the grid code (G0's, reused unchanged), the anchor grid (unit IDs and offsets, no text), the anchor order and the long-stratum cuts. The dev30 grids file is referenced by its hash.
- **Instructions:**
  - the memoryless reader instruction file;
  - the lead's review instructions;
  - the review page's wording of Agree, Disagree and Missing, and the reason list.
  - Also: rubric v1.1 (SHA-256 recorded) and issue list v1.
- **Model:** prompt `g0-u2/v2`, the output schema, chunk size, output token limit, temperature, reasoning effort, the retry policy, and Bedrock `qwen.qwen3-32b-v1:0`.
- **Readers:** the Claude reader model IDs.
- **Scoring:** the U2 matching rule, the D definition, the bootstrap B and seeds, and the shuffle permutations and seed.
- **Thresholds:** the values in this file.

No file listed in `data/manifests/runs/frozen-step5.json` or `data/manifests/g0/frozen.json` is changed, and no frozen raw data is changed.

## Decision fed

G0b feeds iteration 2's unit choice and the source of G1's gold (ADR 0029; roadmap Next: "Lead-labeled reference", "Unit implementation", G1, G3).

| Result | Gate decision | What follows |
|---|---|---|
| A, V and D clear | **GO** | Memoryless U2 is the unit. An ADR amends rubric §2.3 (restatements), AM-02 and occurrence counting, and makes merging repeats part of G3. G1's gold is Claude reads (Opus) reviewed by the lead, as here. "Lead-labeled reference" is dropped, and unit implementation, G1 and G3 are unblocked. |
| D fails or isn't measured (fallback 2) | **STOP** for Claude-made gold | A new proposal: a rubric revision or the lead-labeled reference, as the lead decides. |
| A fails, or V fails after fallback 1 (fallback 3) | **STOP** | The lead decides whether to return to G0's U2 under a new proposal. |

Claude-reader and model results never count toward a gate (MI-04). Here A and V only qualify the unit. D is the lead's own judgment of Claude's labels.
