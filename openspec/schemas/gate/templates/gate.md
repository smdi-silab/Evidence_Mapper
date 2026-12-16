# Gate

<!-- Written before any scored run. Every threshold, stop criterion and fallback is fixed here first.
     After the first scored run, a change to any of them needs a new ADR.
     Mark every assumption with "(assumption)". The lead owns the thresholds. -->

## Question and hypothesis

<!-- The one question this gate answers, and the expected answer as a testable hypothesis. -->

## Stage and inputs

<!-- The pipeline stage under test. Inputs: gold (reference annotations) or predicted (an earlier stage's output)?
     Name the files, manifests or run IDs. -->

## Metrics

<!-- One row per metric. Numerator and denominator in words; the unit they are counted in. -->

| Metric | Numerator | Denominator | Unit |
|---|---|---|---|
| | | | |

## Pass threshold

<!-- The target for each metric, and which metrics must pass for the gate to pass. -->

| Metric | Target | Must pass? |
|---|---|---|
| | | |

## Stop criteria

<!-- What ends the gate early: budget or timebox reached, a floor that cannot be met, invalid-output rate, etc. -->

## Fallback if the gate fails

<!-- Decided now, not after the results. -->

## Minimum counts and distinct-unit floors

<!-- Per metric: minimum n for the rate to count, and the fewest distinct units (comments, clusters) it must span
     (experiment design §8.1). Below either, the metric is DIRECTIONAL. -->

| Metric | Minimum n | Distinct-unit floor |
|---|---|---|
| | | |

## Data

<!-- Which development sets (split ID, set IDs). When the holdout is touched: once, after the freeze.
     Holdout text and labels are never used for development (AM-06). -->

## Budget and timebox

<!-- Ceiling in USD and model calls (with the estimate command), and the lead's time. -->

## Frozen before the holdout check

<!-- Every prompt, model, threshold, lexicon and setting fixed and hashed before the holdout run, and where the freeze is recorded. -->

## Decision fed

<!-- Which GO / NARROW / STOP decision this gate feeds, and how a pass, fail or fallback moves it. -->
