# Results

Every count here comes from the committed scorecard `data/manifests/g1r/scorecard.json` (SHA-256 `bedd2cf000591d392fb0635e0380e12397ab31f5d678d5f13b7c188642e1e187`), written 2026-12-23T21:32:20Z by `g1r score` from a clean tree at code commit `38807211e290`. It holds IDs, counts, ratios and hashes only. This file holds no comment text and no statements.

## Runs

G1r made no model calls. The scored run is the lead's review of an existing Qwen3 32B run.

| Run ID | Manifest (path, SHA-256) | Model calls | Cost (USD) |
|---|---|---|---|
| `run-20261219T030906Z-g0b-qwen3-32b-u2m-run1` (reviewed) | `data/manifests/runs/run-20261219T030906Z-g0b-qwen3-32b-u2m-run1.json`, `079727f2ddd6c3a4d8d0bd07d0ce458bfaf6472adbaf91f842009ae3213e5d00` | 0 in G1r (33 valid calls on these 28 comments, made in G0b) | 0 in G1r |
| `run-20261219T031242Z-g0b-qwen3-32b-u2m-run2` (run agreement only) | outputs `51443c6f2b5621d847b8afb36c3dd82c212b60e0c120593a30d083c614b8ee65` | 0 in G1r | 0 in G1r |
| `run-20261219T031633Z-g0b-qwen3-32b-u2m-run3` (run agreement only) | outputs `ceaaf093a9a204e0fb7aba2fbaf921c893b11ef90fc392a5a83c0b28c0dcf677` | 0 in G1r | 0 in G1r |
| The lead's review | `data/work/g1r/review.json` (gitignored), `7d41f71e…` in the scorecard | 0 | 0 |

**Inputs, as frozen and as scored** (`data/manifests/g1r/frozen.json`, SHA-256 `2c25934c280ecf57019db36175a891cb3fb585f68c8924bd4ba83ab361a146fb`, committed before the review):
- Run 1's outputs `46899e12…d96b` and manifest `079727f2…5d00`, G0's dev30 grids `a34775eb…77b0` and G0b's freeze `744ea94e…732b`. All four equal `gate.md`'s hashes, so stop criterion 1 was not triggered.
- The instructions `docs/g1r/lead-review.md` (`203549e1…`) and `docs/g0b/reader-u2m.md` (`5791223f…`), rubric v1.1 (`252d1db7…`), and `evaluation/g1r/constants.py` (`db07a577…`).
- The comments: dev30's 28 shorter comments (all but -0313 and -0338), with 187 grid sentences and 180 of the model's propositions (115 claims and 65 recommendations). 26 of the 28 comments have at least one proposition.

**The lead's review time:** 47.0 minutes open in all. This is the time each comment was on screen while the tab was visible, summed over the 28 comments. The median is 19.0 seconds per comment. It is only a rough measure of effort:
- One comment (-0632, 7 propositions) shows 19.2 minutes, likely including a break with the page left open.
- One (-0412, 2 propositions) shows 0.0 seconds.
- Without -0632, the total is about 27.8 minutes, close to `gate.md`'s estimate of 26 minutes (assumption).

## Measured metrics

The pre-registered interval for D is the comment-clustered bootstrap (`gate.md`, Definitions: B = 10,000, seed 20261224, 2.5th to 97.5th percentile, 28 comments). It isn't a Wilson interval. A plain Wilson 95% interval for 1/181 is given for context only.

| Metric | Numerator | Denominator | Rate | Interval | Distinct units |
|---|---|---|---|---|---|
| **D. Disagree rate** | 1 (0 Disagree + 1 Missing) | 181 (180 propositions + 1 Missing) | 0.0055 | bootstrap [0.000, 0.019] (not degenerate, 0 empty replicates); plain Wilson [0.001, 0.031], context only | 28 comments reviewed; 26 with a proposition or Missing mark |
| D by kind: claims (reported only) | 0 | 115 | 0.000 | none | |
| D by kind: recommendations (reported only) | 1 | 66 | 0.015 | none | |
| D split: Disagree (reported only) | 0 | 1 | 0.0 | none | |
| D split: Missing (reported only) | 1 | 1 | 1.0 | none | the 1 Missing mark: -0477, a recommendation |
| Missing rate (reported only) | 1 | 181 | 0.0055 | none | |
| Disagree reasons (reported only) | 0 for every reason | 0 Disagree marks | none | none | |
| Run agreement, run 1 against run 2 (reported only) | 284 (2 × 142 matched) | 340 | 0.835 | none | 28 comments |
| Run agreement, run 1 against run 3 (reported only) | 314 (2 × 157 matched) | 354 | 0.887 | none | 28 comments |

**Next to G0b (reported only):** the lead's D for Opus (G0b reader A) on G0b's anchor was 1/198 = 0.005. Qwen3 32B's D on these 28 comments is 1/181 = 0.0055. The sets and the reviewed model differ, so this is a side-by-side, not a comparison test.

## Verdict per metric

The vocabulary is from experiment design §8.2, with the bar as `gate.md` sets it. D's bar is an upper bar on the point estimate. As in G0b, the statistical reading uses D's pre-registered interval: "confirmed" means the interval's upper bound is at or below the bar.

| Metric | Target | Verdict | Clears the bar |
|---|---|---|---|
| D | ≤ 0.10, point estimate; ≥ 150 propositions in the denominator, all 28 comments reviewed, ≥ 20 with a proposition or Missing mark | **MEETS (confirmed)**: observed 0.0055, met. Upper bound 0.019, below 0.10. All three minimums met (181, 28, 26), so D counts toward the gate. | **yes** |
| Reported-only metrics | none | not judged | n/a |

**Decision rule** (D ≤ 0.10 with its minimums met): **passes**. The scorecard records `passes: true`.

**Hypothesis** ("Qwen's output is reasonable on review: D ≤ 0.10"): **not falsified**.

## Gate decision

**GO.** Recorded 2026-12-23, with the lead's agreement in session. By `gate.md`'s decision rule, the gate passes: D = 1/181 = 0.0055 ≤ 0.10, with the minimum counts met.
- **Stop criteria:**
  - none of the five triggered;
  - the inputs matched their hashes;
  - the freeze was committed before the review page opened;
  - the page showed no model or reader name;
  - no holdout text or label was read;
  - the review was complete on 2026-12-23, before the 2027-01-31 timebox.
- **The fallback doesn't apply.**
- **What follows, per `gate.md`'s "Decision fed" table (GO row):**
  - one ADR records memoryless U2 as the unit (amending rubric §2.3, AM-02 and SiLab §4.4's occurrence counting, with merging repeats moving to G3), "reasonable on the lead's review" as the extraction standard in place of agreement with gold, and long technical reports as out of scope for now;
  - unit implementation and G3 are unblocked;
  - G1 is rewritten as the same review on fresh comments;
  - "Lead-labeled reference" is dropped.

This result counts toward the gate: it is the lead's judgment of the model's own output. The Claude-reader results cited from G0b don't count (MI-04).

## Deviations from gate.md

None. No threshold, stop criterion or fallback changed, so no ADR is needed. Notes on the build, none of which changes what `gate.md` measures:
1. **Shared review page changed.** G0b's review page (`g0b/review.py`) got the generalization and navigation fix planned in design Decision 3. The review file's path, the page's title, help line and definitions became parameters. The header's → now marks a comment done and is disabled until every proposition on the screen is marked. The header links the comments not yet done. G0b's tests pass unchanged, and G0b's results don't depend on the page.
2. **Small additions to the planned checks.**
   - The freeze also hashes G0b's `frozen.json`, which `gate.md` lists as an input.
   - The label adapter also refuses a sentence listed twice and a proposition that doesn't parse.
   - `g1r review` checks each comment's rebuilt text and grid against the grids file before the page opens.
   - None of these fired.
3. **Unlike G0b's deviation 3,** the review was completed on the page by the lead. Claude Code made no mark and changed nothing in the review file.

## Known limits

- **One run reviewed.** At temperature 0, run 1 agrees with runs 2 and 3 at 0.835 and 0.887. A review of another run could give a somewhat different D (assumption). D's bootstrap interval covers comment sampling, not run-to-run variation.
- **The review isn't independent.** The lead saw the model's propositions before judging them. D measures acceptance on review, which is the standard `proposal.md` sets, not agreement with a blind reference.
- **Missing output is harder to see than bad output.** D's numerator is a single Missing mark. Missing marks depend on the lead noticing what isn't listed, so the Missing rate (1/181) may be low (assumption).
- **One reviewer,** who is the whole team.
- **Dev data.** dev30 is spike 1's development set. `g0-u2/v2` wasn't changed after any dev30 result, but D here may flatter the model a little (assumption). The rewritten G1 is the check on fresh comments.
- **Short comments only.** Nothing here says how the model does on long technical reports (-0313 and -0338).

## Next change

The lead agreed to GO on 2026-12-23. Next:
1. **Verify and archive** this change. In the same commit, move G1r to Done in `docs/roadmap.md` ("GO: D = 1/181 = 0.0055") and update the items that depended on it (unit implementation, G3, G1).
2. **Draft the ADR** named in "Decision fed" (memoryless U2 as the unit, the review standard, long technical reports out of scope), and update the decision register.
3. **Rewrite G1** as the same review on fresh comments (reserved dev clusters or holdout), since G1r ran on dev data.
