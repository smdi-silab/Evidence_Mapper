# ADR 0024: Claude Code drafts holdout passes 1 and 2; the lead reviews every item

- **Status:** Accepted (lead, 2026-12-10)
- **Date:** 2026-12-10
- **Register:** AM-03, AM-06, A-05; spec 006 FR-14 to FR-18; changes ADR 0019 (single human annotator) and ADR 0022 items 9 to 11; revisits ADR 0019's "Claude as a second holdout reader" alternative; related to ADRs 0012, 0018, 0020, MI-04, D-04

## Context
Under ADRs 0019 and 0022, the lead labels the holdout alone in Label Studio. That is the reference the step 7 evaluation scores against.

The first batch (2026-12-10) showed this doesn't work for the lead:
- The lead drew spans in batch 1 but found the fields, relations and the rubric too complicated to complete.
- At the lead's instruction, Claude Code filled in every field. The contamination log records this, and those 10 comments are currently excluded from the gate.
- Doing the same for every batch would leave no human judgment in the reference, so the gate couldn't be decided from measured results.

The step 5 configuration was frozen on 2026-12-10 (`frozen-step5.json`, ADR 0023). No prompt, threshold, rubric or issue list can change any more, so Claude Code reading holdout text can no longer shape what is being evaluated. This is the main reason ADR 0019 declined Claude as a holdout reader (AM-06, MI-04), and it no longer applies.

## Decision
1. **Claude Code drafts holdout pass 1.** For each batch, Claude Code reads the comments and writes every occurrence: span, kind, normalized statement, issue, scope, recommendation structure, evidence links and status. It follows rubric v1.1 and issue list v1 (both still hash-locked, FR-13). Drafts are imported under annotator name `claude-draft`.
2. **The lead reviews every drafted item** on a local review page (no Label Studio). Each item is shown with its passage highlighted in the comment. The lead answers **Agree**, **Disagree** or **Not sure**, with an optional note. Under each comment the lead can write what was **missed**.
   - **Agree:** kept in the reference.
   - **Disagree:** dropped from the reference. If the note says what's wrong, Claude Code redrafts the item and it is reviewed again.
   - **Not sure:** kept, with `uncertain` set and the note recorded.
   - **Missed:** Claude Code drafts the missing item, and the lead reviews it like any other.
   - Evidence links are reviewed with the item they support.
3. **The reference is the reviewed draft.** `adopt` takes only items the lead has reviewed and not rejected. It refuses while any item in an adopted batch is unreviewed.
4. **Pass 2 the same way.** Claude Code proposes the equivalence groups (`annotate groups --proposer claude-draft`). The lead reviews each multi-member group and each flagged pair on the same kind of page. That review is the existing `groups-review` file (FR-17).
5. **Batch 1 goes through the same review.** Once the lead has reviewed it, it counts like any other batch, and the contamination log gets a follow-up entry.
6. **Pass 3 is not covered.** ADR 0022 item 12 stands: the lead labels holdout pairs alone, and Claude never labels them. Pass 3 gets its own spec, which can revisit this.
7. **Who may read holdout text:** the lead, and Claude Code for drafting and redrafting only. Claude Code must not change any file `frozen-step5.json` lists. Claude (chat) still doesn't receive holdout text, only committed counts. FR-18 and CLAUDE.md change to match.
8. **What gets measured and committed:**
   - Per batch: the lead's review time, the number of items drafted, and the Agree, Disagree, Not sure and Missed counts.
   - Committed: counts, IDs and hashes only, never text.
   - Stopping points (ADR 0022 item 11) are still chosen from time alone. The time is now review time.

## Consequences
- **The lead's job becomes judging, not labeling:** a few seconds to a minute per item, with no tool to learn. The holdout can reach the target of 75 clusters.
- **The gate report must say how the reference was made:** "Claude-drafted, lead-reviewed". It reports the Agree, Disagree and Missed rates as the only measure of the draft's quality, and drops "labeled by one person" from §9.
- **Anchoring bias.** A reviewer shown a draft tends to accept it. Errors the lead doesn't catch stay in the reference, and missed occurrences are only found if the lead notices them. Recall is the more exposed figure.
- **Shared blind spots.** The evaluated model is Qwen3 32B and the drafter is Claude, a different model family. Still, both are language models and may miss or over-split the same things. The pipeline's scores may therefore read higher against this reference than against a fully human one. The gate report says this as an assumption, not a measurement.
- **Claude Code reading the holdout** is safe only because step 5 is frozen. Any later reopening of development (a new freeze) would need its own decision about this.
- **New code is needed:** a draft import, a review page and a review-apply step, plus changes to `adopt` and `batch-log`. This is a spec 006 amendment (FR-19 onward), drafted next for approval.

## Alternatives considered
- **The lead keeps labeling in Label Studio** (ADR 0019): this keeps a fully human reference, but the lead has said it is too complicated, so the holdout wouldn't get done.
- **Claude Code labels the holdout outright:** fastest, but there is no human judgment in the reference, and by MI-04 and ADR 0012 the results couldn't count toward the gate.
- **Blind spot-check:** the lead labels a small sample without seeing the draft, to measure anchoring. That is more informative, but it brings back the labeling the lead can't do. It can be added later.
- **Claude (chat) drafts instead of Claude Code:** keeps D-04's split of roles, but it needs holdout text pasted into chat and the results carried back by hand. That is slower and makes more room for mistakes.
