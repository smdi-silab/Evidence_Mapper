# ADR 0021: Rubric v1.1 (cited findings in submitted reports) and a pass 3 pair cap

- **Status:** Accepted
- **Date:** 2026-12-08
- **Register:** AM-01, AM-03, AM-04, TX-03, task 11; spec 006 FR-7 and AC-10; related to ADR 0019, ADR 0020

## Context
The first Claude annotation of the 30 dev clusters (set `EPA-HQ-OW-2023-0222.v1.dev30`, ADR 0020) raised two problems that the frozen rubric v1 and spec 006 didn't settle. Both are Claude results, development only.

1. **Cited findings in a submitted report.** Dev comment -0313 is a link plus a 13-page scientific literature review. One annotator recorded each finding the review attributes to a cited study as a claim (203 records); the other recorded only the review's own conclusions (58). v1 supports both readings: attachment pages belong to the comment (§1.1), and an endorsed cited finding is an occurrence (§2.10), but reported results also resemble the neutral descriptions of the record that §2.1 excludes. 148 of the set's 208 single-annotator occurrences came from this one comment, and pass 1 span F1 fell to 0.748.
2. **Pass 3 size.** Spec 006 FR-7 pairs every within-issue pair and every recommendation pair across issues. On this set that gives about 5,800 to 24,000 pairs (depending on the -0313 reading), about 4,000 without same-comment pairs, and about 2,600 for cross-comment recommendation pairs alone. Experiment design §5.3 plans 400 to 600 pairs for a whole pass 3.

## Decision
The lead approved both proposals on 2026-12-08.

1. **Rubric v1.1** (§2.10, decision 28). In a submitted report or literature review, a finding attributed to a cited source is an evidence passage (`external_citation`) for the report's own conclusions, not an occurrence. The occurrences are what the report or the commenter asserts in its own voice: conclusions, syntheses, recommendations, and unattributed claims. A single cited finding used in the commenter's own argument stays an occurrence, as before. Issue list v1 is unchanged. Holdout annotation uses v1.1.
2. **FR-7 pair cap.** `annotate pairs --max-pairs N`: when the full pairing exceeds N, same-comment pairs are dropped, the cross-issue claim sample is drawn as before, and the rest of N is split evenly between recommendation pairs and within-issue claim pairs (an unfilled share goes to the other), with the recorded seed. Each stratum's pool and draw are recorded in `pairs.json`. Without a cap, or under it, pairing is unchanged, so earlier sets rebuild byte for byte.

## Consequences
- **The `dev30` set** was annotated under v1. Its -0313 adjudication applies the v1.1 rule; the set's records keep `rubric_version` v1, and its report says so. No other dev comment is a submitted literature review.
- **Pass 3 rates on a capped set are sample estimates.** Conflict and equivalence counts must be weighted by stratum (pool / drawn) before they're compared with an uncapped set. Same-comment pairs are never labeled on a capped set.
- **Fewer conflicts exercised per pair labeled** than exhaustive recommendation pairing gave in the pilot; half the budget still goes to recommendation pairs, where the conflicts were.
- **The holdout pool** is defined separately (experiment design §5.3, AM-04) and isn't changed here; its size estimate (about 150 occurrences in 100 clusters) looks several times too low against dev, which the experiment design revision (Claude in chat, D-04) should take up.

## Alternatives considered
- **Annotate every cited finding (the other reading):** literal under v1, but one report would dominate the set and its pairs, and the tool's job is linking a commenter's claims to the evidence they supplied, which this reading turns into claims.
- **Exclude long attachments from dev annotation:** loses the comments most like the holdout's long attachments.
- **Keep every cross-comment recommendation pair:** about 2,600 pairs on this set; too many to label.
- **Drop the within-issue claim pairs entirely:** loses the claim-equivalence signal pass 2 needs.
