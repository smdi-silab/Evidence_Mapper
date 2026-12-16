# Gate

<!-- Written before any scored run. Every threshold, stop criterion and fallback is fixed here first.
     After the first scored run, a change to any of them needs a new ADR.
     Mark every assumption with "(assumption)". The lead owns the thresholds. -->

Items marked **(proposed)** came from Claude Code, not from the lead's explore-session decisions. The lead approved all of them on 2026-12-16, before any scored run. Everything else repeats a decision the lead made in the explore session (2026-12-16).

## Question and hypothesis

**Question:** Which is the finest unit, in the order U1 atomic, U2 sentence-anchored atomic, U3 sentence, U4 passage, that readers agree on, that a person agrees with, and that the pipeline model (Qwen3 32B on Bedrock, ADR 0023) can output validly?

**Hypothesis (assumption, falsifiable):** U2 is the finest unit to clear all three bars.
- U1 is expected to miss the validity bar: on dev30 the E1 run produced 51 schema-valid calls out of 58 (`run-20261209T202431Z-e1-qwen3-32b-v1-0-e1-v1`), and on the holdout 53 out of 64. It may also miss the agreement bar because of the long letters.
- U2 removes span drawing (the main source of disagreement, rubric §2.4) and gives the model a fixed grid to label.

The hypothesis is false if U1 clears every bar, or if U2 misses any bar.

## Stage and inputs

**Stage:** extraction (the unit it counts in). No pipeline stage's behavior changes.

**Inputs:**
- **Text:** freeze `EPA-HQ-OW-2023-0222.v1`, split `EPA-HQ-OW-2023-0222.v1.split1`, dev30 comment set as listed in `data/manifests/annotation/EPA-HQ-OW-2023-0222.v1.dev30/agreement.md`.
- **Grids:** U2 and U3 use the sentences from `sentences()` in `pipeline/src/evidence_mapper/extraction/baseline.py`, run over each task's segments as `candidate_sentences()` does, but without the boilerplate and length filters, so every sentence is on the grid. U4 uses paragraphs, by a rule fixed in `design.md`. Both grids are frozen before any reading.
- **Readers (new reads, not gold):** two Claude agents, Opus and Sonnet (ADR 0020), read every unit on all 30 comments. The lead reads 8 comments at U2.
- **Gold, reused:** dev30's 362 adjudicated occurrences (adjudication SHA-256 `bd56d663…cfdf`), only for the resolution-lost measure.
- **Predicted:** Qwen3 32B outputs for each unit, only for validity. They are never scored for content.

## Metrics

| Metric | Numerator | Denominator | Unit |
|---|---|---|---|
| **A. Agreement F1** (per unit, Opus against Sonnet) | 2 × matched positive units | Opus's positive units + Sonnet's positive units | U1: occurrences. U2: (sentence, kind) counts. U3: (sentence, kind). U4: (paragraph, kind). |
| **V. Validity** (per unit, all runs pooled) | Qwen3 32B calls whose final output is valid | all calls made, excluding infrastructure errors | model calls |
| **G. Anchor gap** (per unit, U2 to U4, on the 8 anchor comments) | lead-against-Claude F1, the mean of lead–Opus and lead–Sonnet | compared against Opus–Sonnet F1 on the same 8 comments | same units as A |
| R1. Resolution lost: crowded units (reported only) | positive units holding 2 or more adjudicated occurrences | positive units holding 1 or more adjudicated occurrences | grid units, U2 to U4 |
| R2. Resolution lost: mixed kinds (reported only) | positive units holding both a claim and a recommendation | positive units | grid units, U2 to U4 |
| R3. Resolution lost: crossing (reported only) | adjudicated occurrences whose span crosses a grid boundary | all 362 adjudicated occurrences | occurrences, U2 to U4 |

**Definitions:**
- **Kinds must match** in every unit. "Positive" means "has that kind".
- **U1 matching:** AM-02 (design §6.1): token Jaccard ≥ 0.5 or containment ≥ 30%, one-to-one assignment within each comment, matched within kind. A matched pair counts once as a matched unit.
- **U2 matching (proposed):** for each (sentence, kind), each reader has a count of listed propositions. Matched = Σ min(count_Opus, count_Sonnet). Normalized statements are not compared: their wording belongs to G3.
- **U3 and U4:** each unit's label is none, claim, recommendation or both. Both counts as one positive unit of each kind. Matched = the (unit, kind) positives that both readers have. **(Proposed:** U4 also allows both, like U3; the proposal listed only claim, recommendation or neither.)
- **Valid call:** the final output after the pipeline's existing retry policy parses against the unit's Pydantic schema and fits its grid:
  - no unknown or duplicate unit IDs;
  - for U3 and U4, exactly one label for every unit in the call;
  - not truncated.

  U1 uses E1's existing validity check. Retries and infrastructure errors (throttling, timeouts) are counted and reported separately.

**Reported with A (no bar):**
- A minus a shuffle baseline: Sonnet's labels permuted across units within each comment, 1,000 permutations, mean F1. Shown for U2 to U4. U1 has no fixed grid, so it has no shuffle baseline.
- Cohen's κ over unit labels for U3 and U4.
- A for -0313 and -0338 (the two longest dev30 comments, 15.35 and 9.34 page-equivalents, experiment design §4) against the other 28. The bar uses all 30.

**Interval for A:**
- Comment-clustered bootstrap: resample the 30 comments with replacement, recompute pooled F1, and take the 2.5th and 97.5th percentiles.
- B = 10,000, with the seed recorded, the same method as spec 009.

**Anchor at U3 and U4 (proposed):** the lead's U2 labels are projected onto U3 and U4. A sentence or paragraph has a kind if the lead listed at least one proposition of that kind in it. That projection is compared with each Claude reader's own U3 and U4 labels. U1 has no anchor. If U1 is chosen, the U2 anchor stands in for it (assumption: people don't agree more on spans than on sentence-anchored propositions).

## Pass threshold

| Metric | Target | Must pass? |
|---|---|---|
| A. Agreement | lower bound of the comment-clustered 95% interval ≥ **0.70**, on all 30 comments | yes, for the unit to be eligible |
| V. Validity | ≥ **99%** observed, all runs pooled | yes, for the unit to be eligible |
| G. Anchor gap | lead-against-Claude F1 ≥ Opus–Sonnet F1 − **0.10**, both point estimates on the same 8 comments, reported with their counts | yes; for U1, the U2 gap is used |
| R1 to R3 | none | no; they inform the unit ADR |

**Decision rule:** choose the finest unit, in the order U1, U2, U3, U4, that clears A, V and G. The gate passes if any unit does.

Before the results, note what the bars imply:
- **A at the lower bound** may fail U1 because of the long letters. The lead accepted this knowingly.
- **V at 99%** allows at most 1 invalid call in fewer than 200, and at most 3 in 300 to 399.
- **Coarse units score high A by chance** (assumption: most paragraphs hold a claim). The shuffle baseline is reported for this reason. It is not a bar.

## Stop criteria

The gate stops early, and reports what it has, when any of these happens:
1. **Bedrock spend reaches $5**, or calls reach the ceiling below. Each run prints its estimate first and refuses to go over budget. Units not yet measured are reported as "not measured" and can't be chosen.
2. **A Claude reader's output fails grid validation** for more than 2 of the 30 comments in a unit, after one re-read each. That unit's A is "not measured" and the unit can't be chosen. This is a tooling failure, not a finding about the unit.
3. **Anchor contamination:** the lead sees Claude or model output for an anchor comment before labeling it. That comment is replaced by the next one in the anchor order (see Data), and the replacement is logged. If more than 2 are replaced, the anchor stops and G is "not measured" (fallback 3 applies).
   - **Time cap on replacements (lead, 2026-12-16, after the anchor order was computed and before any scored run):** a replacement that would bring the anchor above **360 grid sentences** (60 minutes at 10 seconds per sentence, the top of the lead-time budget) is not made. The anchor stops instead, and fallback 3 applies. With the committed anchor order (8 comments, 97 sentences; spares of 38, 180 and 255 sentences), two replacements reach at most 300 sentences, so the cap is a safeguard only.
4. **Holdout touched:** any holdout text or label read during G0 stops the gate. The event goes into `docs/contamination-log.md`, and the lead decides how to go on.
5. **Timebox (proposed):** if the scored runs aren't finished by 2027-01-15, the gate reports what it has and the lead decides whether to extend.

## Fallback if the gate fails

Decided by the lead (2026-12-16). Each fallback is used at most once.

1. **Validity fails but agreement passes, for some unit:** make one build fix to that unit's output (smaller calls, constrained output, or new output limits), then re-measure validity once, with the same runs and the same bar. If it fails again, the unit is out. The fix is recorded in `results.md`. It doesn't count as a deviation, because it is pre-registered here.
2. **Agreement fails for U1, U2 and U3:**
   - Make one rubric revision, based on the dev30 disagreements.
   - Re-measure A for U1 to U3 on 10 fresh dev clusters, from the roughly 91 never-annotated dev clusters, taken in split order. The bar stays the same.
   - If U1 to U3 still fail, choose U4 and narrow the product to an issue-tagged passage map with no propositions. That needs an ADR amending AM-01, and G3 and G5 are rewritten.
3. **Anchor gap fails (or isn't measured):** STOP. Claude-made references can't be G1's gold. The way forward is for the lead to label G1's reference, priced first, as a new proposal outside G0.
4. **No unit clears A and V even after fallbacks 1 and 2:** STOP. The lead decides whether iteration 2 goes on.

## Minimum counts and distinct-unit floors

| Metric | Minimum n | Distinct-unit floor |
|---|---|---|
| A. Agreement | ≥ 100 positive units, Opus + Sonnet (proposed) | all 30 dev30 comments read by both readers. Comments with no positives still count. |
| V. Validity | ≥ 150 calls pooled over the runs (proposed; experiment design §8.1 asks for 300) | calls covering all 30 comments |
| G. Anchor gap | ≥ 30 positive units in the lead's labels (proposed) | 8 comments |
| R1 to R3 | none | none |

- **Below a minimum, a metric is DIRECTIONAL** and can't qualify a unit.
- **The validity minimum is lower than §8.1's 300 calls** because G0 compares units on dev, while §8.1 sets the holdout gate. Three runs of E1's 58 chunks give 174 calls. Temperature-0 repeats are not independent (assumption: the effective n is closer to the number of distinct calls), which is why V is a bar on the observed rate, not on an interval.
- **Fallback 2's 10-comment re-measure** has a floor of 10 comments and the same minimum n.

## Data

- **Scored:** dev30, `EPA-HQ-OW-2023-0222.v1.dev30`, all 30 comments. U1 is rerun under rubric v1.1 with the same two readers as U2 to U4. Dev30's earlier 0.833 is context only.
- **Anchor (proposed selection rule, metadata only):**
  - Rank the dev30 comments by grid sentence count, fewest first. Skip those with fewer than 5 sentences.
  - Take the first 8. If those 8 together hold fewer than 60 sentences, keep adding comments in rank order until they do, up to 12.
  - The list (the anchor order) is computed from counts only, committed with its hash before any reader runs, and is never changed after any Claude or model output exists.
- **Prompt smoke tests (proposed):** the U2 to U4 Qwen3 prompts are checked for well-formedness on the 23 pilot comments (task10 a to d), which are excluded from scoring. No prompt is changed after seeing any dev30 validity result.
- **Reserved:** the roughly 91 never-annotated dev clusters are kept for fallback 2 and for G1.
- **Holdout:** G0 never touches the holdout. Orders 1 to 20 are retired as holdout and become a regression set, always reported separately and never counted toward a gate. Orders 21 to 30 are retired. Orders 31 to 100 and the 117 unmarked clusters, 187 in all, remain a valid holdout. A `docs/contamination-log.md` entry records the retirement and its reason.

## Budget and timebox

- **Bedrock:** $5 ceiling (lead, 2026-12-16).
  - Estimate first with `--estimate-only` and show it to the lead before each unit's runs.
  - Basis: E1 over dev30 cost $0.0957 measured. Assumption: U2 and U3 resend 2 to 3 times that context.
  - 4 units × 3 runs.
  - Call ceiling (proposed): 1,200 attempts in total, retries included.
- **Claude readers:** run in Claude Code sessions, no API spend.
  - About 4 to 5 million input tokens for 2 readers × 4 units (an estimate).
  - The exact model IDs of both readers are recorded for every read.
- **Lead time:** about 2 to 2.5 h:
  - the anchor, 45 to 60 min (assumption: 5 to 10 seconds per sentence);
  - reviewing the artifacts, about 1 h;
  - reading the results, about 15 min.
- **Calendar (proposed):** scored runs finished by 2027-01-15.

## Frozen before the holdout check

G0 has no holdout check. Instead, everything below is fixed and hashed before the first scored read or run. It is recorded in a G0 freeze manifest under `data/manifests/` (path set in `design.md`), and committing that manifest is the freeze:
- **Grid code:** the U2 and U3 sentence grid and the U4 paragraph rule (code commit and file hashes), and the grid for each dev30 comment (unit IDs and offsets, no text).
- **Reader instructions:** one file per unit for the Claude readers, and the lead's U2 instructions. Rubric v1.1 (SHA-256 recorded) and issue list v1.
- **Qwen3 32B prompts and output schemas** for U2 to U4. U1 uses E1 as frozen in `frozen-step5.json`. Also fixed: chunk size, output token limits, temperature and the retry policy.
- **Models:** Bedrock `qwen.qwen3-32b-v1:0`, and the Claude reader model IDs.
- **Scoring:** AM-02 parameters, the U2 matching rule, the bootstrap B and seed, and the shuffle permutations and seed.
- **Anchor order:** the list of anchor comments.

No file listed in `data/manifests/runs/frozen-step5.json`, and no frozen raw data, is changed.

## Decision fed

G0 feeds iteration 2's unit choice (ADR 0029, roadmap Next: "Unit implementation", G1, G3).

| Result | Gate decision (proposed mapping) | What follows |
|---|---|---|
| U1 chosen | **GO** | G1 counts in AM-01 occurrences, as in spike 1. The unit-implementation item is not needed. |
| U2 chosen | **GO** | An ADR amends AM-02 and rubric §2.4. G1 and G3 count in sentence-anchored propositions. |
| U3 chosen | **NARROW** | An ADR amends AM-01. Equivalence and conflicts stay possible, at sentence grain. |
| U4 chosen, directly or through fallback 2 | **NARROW** | An ADR amends AM-01. The product becomes an issue-tagged passage map, and G3 and G5 are rewritten. |
| Anchor gap fails, or no unit clears A and V | **STOP** | Claude-made references can't serve as G1's gold. A new proposal prices a lead-labeled reference. |

Claude-reader results never count toward a gate (MI-04). Here they only choose the unit, and G1 will measure the pipeline in that unit on the holdout.
