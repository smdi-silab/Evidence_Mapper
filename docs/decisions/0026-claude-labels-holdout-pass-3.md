# ADR 0026: Claude Code labels holdout pass 3; the lead reviews the positive labels

- **Status:** Accepted (lead, 2026-12-10)
- **Date:** 2026-12-10
- **Register:** AM-03, AM-04, AM-05; changes ADR 0022 items 10 and 12 and ADR 0024 item 6; amends experiment design v1 to v1.1 (§4 step 8, §5.3.2 "Who labels", §9); related to ADRs 0012, 0019, 0024, 0025, MI-04, D-04

## Context
ADR 0022 item 12 has the lead label every holdout pass 3 pair alone, blind to variant and stratum. ADR 0024 item 6 left that unchanged when Claude Code took over drafting passes 1 and 2. Experiment design v1 §5.3.2 says the same: "Claude doesn't label holdout pairs, not even as a second reader."

Pass 3 is the reference for relationships, the part of the tool this spike is named for. Without it, the gate can judge extraction and grouping but not relationships, so it can't end in GO (§8.3).

The pool is S1 (exhaustive) plus up to 600 sampled pairs (ADR 0022 item 12). At the assumed 0.5 to 1 minute per pair (item 16), that is about 5 to 10 hours or more for the lead. On 2026-12-10 the lead said this time isn't available: the spike is extra work on top of a regular job, and passes 1 and 2 were already reviewed quickly (about 90 seconds per batch, ADR 0025).

Three options were put to the lead: (a) Claude labels pass 3 and the rates are reported but not counted; (b) Claude labels and the lead reviews only the positive labels, so the reference counts as for passes 1 and 2; (c) Claude labels with no review, and MI-04 changes too. The lead chose (b).

## Decision
1. **Claude Code labels every holdout pass 3 pair** under rubric v1.1 and issue list v1. It fills in every pass 3 field: one of the six labels (ADR 0010), subtype, dimension, indeterminate reason, uncertain and notes. Labels are imported under annotator name `claude-draft`.
2. **Blind labeling.** A fresh Claude Code agent does the labeling. It receives only:
   - the shuffled pair tasks (each group's statements and source passages);
   - rubric v1.1 and issue list v1.

   It never sees the variant, stratum, retrieval rank, model prediction or any score. The agent that builds the pool doesn't label. The shuffle seed is recorded.
3. **The lead reviews every positive label:** every pair labeled `DIRECT_CONFLICT`, `PARTIAL_OR_QUALIFIED_CONFLICT` or `EQUIVALENT`. The review uses the same kind of local page as ADR 0024, showing both groups with their passages. It shows no variant or stratum.
   - **Agree:** the label stands.
   - **Disagree:** the lead picks the right label from the six. Claude Code fills in any field the new label needs, and the lead reviews it again if it is still positive.
   - **Not sure:** the label stands, with `uncertain` set and the note recorded.

   `RELATED_COMPATIBLE`, `UNRELATED` and `INDETERMINATE` labels are not reviewed. Their counts are reported.
4. **Self-checks (changes ADR 0022 item 10 for pass 3):**
   - The lead's review in item 3 is the positive re-read.
   - The 50 seeded pairs are labeled a second time by another fresh Claude Code agent, blind to the first labels. The result is reported as "Claude, two independent readings": a consistency check, never agreement between people.
5. **Unchanged:** the strata, budgets, weights and counting rules of ADR 0022 items 12 to 15. This includes the stop for a decision if S1 is larger than 400 pairs, and AM-05's minimums counted in raw labeled group pairs.
6. **What counts toward the gate.** A relationship rate scored against this reference counts toward the gate under the same AM-05 minimums and AM-11 floors as any other rate. This follows ADR 0024: the reference counts because the lead reviewed what it asserts. MI-04 is unchanged. Claude is the labeler of the reference, never the system being evaluated. The gate report describes the reference as: "Claude-labeled; the lead reviewed the N positive labels (Agree / Disagree / Not sure counts); negative labels unreviewed."
7. **Experiment design v1.1.** This ADR is the amendment the design's change rule requires. It replaces:
   - the "Who labels" paragraph of §5.3.2 with items 1 to 4;
   - the step 8 row of §4 with "Claude Code builds the pool; a separate Claude Code agent labels; the lead reviews positive labels";
   - the §9 description of the pass 3 reference with item 6's wording.

   `docs/experiment-design.md` is not edited, because `frozen-step5.json` hash-locks it and step 7 refuses a changed file. The gate report reads v1 together with this ADR. The change is logged under protocol deviations in the contamination log, because it is made after the lead's first holdout read.
8. **Measured and committed:** label counts, review counts (Agree, Disagree, Not sure), the lead's review time, IDs and hashes. Never text.
9. **Spec.** The holdout variant runs (step 7), the stratified pool, the pair tasks for the labeling agent, the import of its labels and the pair review page go into spec 008. It replaces the holdout refusal of `annotate pairs` in spec 006 FR-17 and AC-20 for this flow.

## Consequences
- **The lead's time:** approving spec 008, its plan and the Bedrock budget, then reviewing the positive labels.
  - **Assumption:** a few dozen positives, about 15 to 30 minutes. `dev30` had 2 conflicts in 400 pairs, but S1 holds the model's predicted conflicts and merges, so the holdout pool should be richer in positives. The count is measured after labeling.
- **Errors in unreviewed negatives stay in the reference.** If Claude labels a real conflict `RELATED_COMPATIBLE`, nobody sees it:
  - The reference then holds fewer conflicts than it should.
  - The model's recall can read too high.
  - Its precision on S1 can read too low, because a correct model prediction counts as wrong.

  This is the main cost of option (b), and the report states it as unmeasured.
- **Shared blind spots.** The evaluated model is Qwen3 32B and the labeler is Claude, a different model family. Both are language models, though, and may read the same pairs the same way. Agreement with this reference may read higher than agreement with a person would. The report says so as an assumption (as in ADR 0024).
- **Rates are likely directional anyway.** With 20 holdout comments (ADR 0025), the AM-05 minimum of 30 genuine conflicts is unlikely to be met.
- **Anchoring** applies to the positive review as in ADR 0024. With few items it should matter less than in pass 1.
- **Claude (chat) still receives no holdout text** (ADR 0024 item 7). Claude Code reads holdout pairs only to label them, and changes no file `frozen-step5.json` lists.

## Alternatives considered
- **The lead labels every pair** (ADR 0022 item 12): a fully human reference, but about 5 to 10 hours the lead doesn't have.
- **(a) Claude labels, not counted:** no review time, but relationships are never measured for the gate, so the outcome can be NARROW at best.
- **(c) Claude labels, counted with no review:** needs MI-04 changed. Leaves no human judgment in the relationship reference, and a reader of the gate report would rightly discount it.
- **Skip pass 3:** the gate is decided on extraction and grouping alone, and points to NARROW.
- **The lead also reviews a seeded sample of negative labels:** would measure item 3's blind spot (missed conflicts), at about 10 to 20 more minutes for 50 pairs. Declined for now to keep the lead's time to the minimum. It can be added later without relabeling.
