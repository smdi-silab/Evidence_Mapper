# Gate

<!-- Written before any scored run. Every threshold, stop criterion and fallback is fixed here first.
     After the first scored run, a change to any of them needs a new ADR.
     Mark every assumption with "(assumption)". The lead owns the thresholds. -->

**Who decided what:** items marked **(proposed)** come from Claude Code and were accepted by the lead unchanged on 2026-12-23, before the review. Everything else repeats a decision in `proposal.md`. G1r has no model run; the **scored run** is the lead's review, so these values are fixed when the lead starts it.

## Question and hypothesis

**Question:** when the lead reviews Qwen3 32B's memoryless U2 extractions on dev30's 28 shorter comments, the way they reviewed Opus's labels in G0b, how often does the lead disagree with a proposition or find one missing?

**Hypothesis (assumption, falsifiable):** Qwen's output is reasonable on review: D ≤ 0.10.

Basis:
- On G0b's anchor, the lead's D for Opus was 1/198 = 0.005.
- On these 28 comments, Qwen's run 1 lists 180 propositions (115 claims, 65 recommendations). That's close to G0b's two Claude readers on the same comments (198 and 185).
- Counts aren't content, so this basis is weak (assumption).

The hypothesis is false if D > 0.10.

## Stage and inputs

**Stage:** extraction, at memoryless U2 as G0b defines it. No pipeline stage's behavior changes.

**Inputs (predicted, not gold):**
- **Qwen's output:** run `run-20261219T030906Z-g0b-qwen3-32b-u2m-run1`, one of G0b's three complete scored runs.
  - Manifest `data/manifests/runs/run-20261219T030906Z-g0b-qwen3-32b-u2m-run1.json`, SHA-256 `079727f2…5d00`.
  - Outputs `data/work/runs/run-20261219T030906Z-g0b-qwen3-32b-u2m-run1/g0-outputs.json` (gitignored), SHA-256 `46899e12…d96b`.
  - Prompt `g0-u2/v2`, Bedrock `qwen.qwen3-32b-v1:0`, under G0b's freeze (`data/manifests/g0b/frozen.json`, SHA-256 `744ea94e…732b`).
- **Grids:** G0's committed dev30 grids (`data/manifests/g0/EPA-HQ-OW-2023-0222.v1.dev30.grids.json`, SHA-256 `a34775eb…77b0`).
- **Comments:** the 28 dev30 comments other than -0313 and -0338: 187 grid sentences in 33 calls, all valid in run 1. 26 of the 28 have at least one Qwen proposition.
- **Why run 1 (proposed):** it is G0b's first complete run, chosen before any content was seen. The runs aren't identical (see Known limits), so the choice is fixed here.
- **No gold, no Claude readers.** Opus's and Sonnet's G0b dev30 labels aren't shown to the lead and aren't used.

## Metrics

| Metric | Numerator | Denominator | Unit |
|---|---|---|---|
| **D. Disagree rate** | propositions the lead marked Disagree + Missing marks | Qwen's propositions on the 28 comments + Missing marks | propositions |
| D by kind (reported only) | D's numerator for claims (or recommendations) | D's denominator for that kind | propositions |
| D split (reported only) | Disagree marks (or Missing marks) | D's numerator | propositions |
| Missing rate (reported only) | Missing marks | Qwen's propositions + Missing marks | propositions |
| Disagree reasons (reported only) | Disagree marks with each reason, when given | Disagree marks | propositions |
| Run agreement (reported only, already measured) | 2 × Σ min of two runs' counts per (sentence, kind) | the two runs' propositions | (sentence, kind) counts |

**Definitions:**
- **The review** is G0b's, with "reader A" replaced by "the model". For each sentence the lead sees Qwen's propositions, each with its kind and statement, or "none". The lead judges by the readers' rules: G0b's memoryless instruction file (`docs/g0b/reader-u2m.md`) and the rubric v1.1 sections it names.
  - **Agree:** this is a proposition of this kind, stated in this sentence.
  - **Disagree:** it isn't a proposition (rubric §2.1), it's the wrong kind (§2.2), it isn't stated in this sentence, or it repeats another proposition listed on the same sentence.
  - **Missing:** a proposition stated in this sentence isn't listed. The lead marks it once per missing proposition, with a kind.
- **Splitting:** as in G0b. One listed proposition that should be two is **Agree** on it and **Missing** for the other. Two that should be one is **Agree** on one and **Disagree** on the extra.
- **Statements** are judged only as far as they identify the proposition. Their wording quality belongs to G3.
- **Disagree reasons:** G0b's optional list: not a proposition, wrong kind, wrong sentence, repeat on this sentence, other.
- **Complete:** every Qwen proposition on the 28 comments has a mark, and every comment, including the two with no propositions, has been opened and marked done. Sentences with no Missing mark count as having nothing missing.
- **Interval:** a comment-clustered bootstrap over the 28 comments, B = 10,000, seed 20261224 (proposed), 2.5th to 97.5th percentile. Reported, not the bar.
- **Run agreement** is G0's A formula applied to Qwen's run 1 against runs 2 and 3. It's computed from existing outputs and needs no review. It is context for D, not a quality measure.

## Pass threshold

| Metric | Target | Must pass? |
|---|---|---|
| D. Disagree rate | ≤ **0.10**, point estimate (proposed: G0b's bar) | yes |
| Reported-only metrics | none | no; they inform the unit ADR, any prompt revision, and G3 |

**Decision rule:** the gate passes if D ≤ 0.10, with D's minimum counts met.

**What the bar implies:** at most 1 in 10 of the propositions in the reviewed set (Qwen's, plus the ones the lead finds missing) is one the lead disagrees with or had to add.

**Why the bar is on the point estimate (proposed):** that is G0b's choice, so Qwen and Opus are judged alike. With about 180 propositions in 28 comments, the interval will be wide (assumption). Putting the bar on its upper bound would need D near 0.03 or lower to pass (assumption), which is a stricter test than the one Opus passed.

## Stop criteria

The gate stops early, and reports what it has, when any of these happens:
1. **Inputs changed:** the outputs file, run manifest or grids don't match the hashes above. The tooling checks them before the review page opens. The gate stops, and nothing is re-run within G1r.
2. **Out of order:** the review starts before `data/manifests/g1r/frozen.json` is committed. The tooling refuses this; if it happens anyway, the gate stops.
3. **Shown what it shouldn't be:** the page shows any Claude reader's labels, or a model name. The gate stops, and the lead decides how to go on.
4. **Holdout touched:** any holdout text or label read during G1r stops the gate. The event goes into `docs/contamination-log.md`.
5. **Timebox:** if the review isn't complete by 2027-01-31, D is "not measured", and the lead decides whether to extend.

There's no budget criterion: G1r makes no model calls.

## Fallback if the gate fails

Used at most once.

1. **D > 0.10, or not measured (proposed):** STOP for Qwen3 32B at prompt `g0-u2/v2`.
   - `results.md` reports the D split, D by kind and the Disagree reasons.
   - The lead decides, in a new proposal, between:
     - **one prompt revision** aimed at the reasons, developed on dev30 and reviewed on comments from the reserved dev clusters (fresh text);
     - **another open-weight model** on Bedrock (ADR 0003, ADR 0023), reviewed the same way;
     - **pausing the extraction track** and recording why.
   - Nothing is re-measured within G1r.

## Minimum counts and distinct-unit floors

| Metric | Minimum n | Distinct-unit floor |
|---|---|---|
| D. Disagree rate | ≥ 150 propositions in D's denominator (proposed: G0b's) | all 28 comments reviewed; ≥ 20 comments with at least one proposition or Missing mark (proposed) |
| Reported-only metrics | none | none |

Below a minimum, D is DIRECTIONAL and can't clear its bar. Run 1 gives 180 propositions in 26 comments, so the minimums are met before any Missing mark.

## Data

- **Freeze and split:** `EPA-HQ-OW-2023-0222.v1`, split `EPA-HQ-OW-2023-0222.v1.split1`.
- **Set:** dev30 (`EPA-HQ-OW-2023-0222.v1.dev30`), its 28 shorter comments. -0313 and -0338 are left out (proposal: known limit).
- **Holdout:** never touched (AM-06).
- **Reserved dev clusters:** untouched, and kept for the fallback's fresh comments or a later check.
- **Dev data caveat:** dev30 is spike 1's development set (ADR 0020), and E1 prompts were tuned on it. `g0-u2/v2` wasn't changed after any dev30 result (G0b `gate.md`). D on dev30 may flatter Qwen a little (assumption).

## Budget and timebox

- **Bedrock:** $0 and 0 calls. G1r uses existing outputs only.
- **Claude readers:** none.
- **Lead time (assumption):** about 1 to 1.5 h in all:
  - rereading the rules, about 10 min (read for G0b five days earlier);
  - the review, about 26 min (187 sentences at G0b's 8.4 s per sentence);
  - reading this gate and the results, about 30 to 45 min.
- **Calendar:** the review complete by 2027-01-31.

## Frozen before the holdout check

G1r has no holdout check. Instead, everything below is fixed and hashed before the review starts. It's recorded in `data/manifests/g1r/frozen.json`, and committing that manifest is the freeze:
- **Inputs:** the run ID, the run manifest and outputs file hashes, the grids hash, and the list of 28 comment IDs.
- **Review:** the lead's review instructions for G1r (adapted from `docs/g0b/lead-review.md`), the page's wording of Agree, Disagree and Missing, and the reason list.
- **Rules the lead judges by:** `docs/g0b/reader-u2m.md` and rubric v1.1, by hash.
- **Scoring:** the D definition, the bootstrap B and seed, and the run-agreement formula.
- **Thresholds:** the values in this file.

No file listed in `data/manifests/runs/frozen-step5.json`, `data/manifests/g0/frozen.json` or `data/manifests/g0b/frozen.json` is changed, and no frozen raw data is changed.

## Decision fed

G1r feeds iteration 2's unit choice and its extraction standard (ADR 0029; roadmap: unit implementation, G1, G3).

| Result | Gate decision | What follows |
|---|---|---|
| D ≤ 0.10, minimums met | **GO** | One ADR: memoryless U2 is the unit (amending rubric §2.3, AM-02 and SiLab §4.4's occurrence counting, with merging repeats moving to G3); "reasonable on the lead's review" replaces agreement with gold as the extraction standard; long technical reports are out of scope for now. Unit implementation and G3 are unblocked. G1 is rewritten as the same review on fresh comments (reserved dev clusters or holdout), since G1r is on dev data. "Lead-labeled reference" is dropped. |
| D > 0.10 or not measured (fallback 1) | **STOP** for Qwen at `g0-u2/v2` | A new proposal: a prompt revision, another open-weight model, or pausing extraction, as the lead decides. |

Model results reviewed by the lead are the lead's judgment, so D counts toward the gate. The Claude-reader results G1r cites from G0b never do (MI-04).

## Known limits

- **Qwen isn't deterministic here.** At temperature 0, run 1 against runs 2 and 3 agrees at 284/340 = 0.835 and 314/354 = 0.887 by G0's A formula, on these 28 comments. D is measured on one run, so another run could give a somewhat different D (assumption).
- **The review isn't independent.** The lead sees Qwen's output before judging it. The standard is acceptance on review.
- **One reviewer**, who is the whole team.
- **Missing output is harder to see than bad output.** Missing marks depend on the lead noticing what isn't listed.
