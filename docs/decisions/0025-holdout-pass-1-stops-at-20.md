# ADR 0025: Holdout pass 1 stops at 20 comments, below the pre-registered floor

- **Status:** Accepted (lead, 2026-12-10)
- **Date:** 2026-12-10
- **Register:** A-05, AM-05, AM-06; spec 006 FR-15, FR-22; changes ADR 0022 item 11 (stopping points) for this holdout; related to ADR 0024 and experiment design v1 §4, §8.1

## Context
ADR 0022 item 11 pre-registers three stopping points for holdout pass 1, taken in split order: a floor of 30 clusters, a target of 75 and a ceiling of 100. Experiment design v1 §4 sets the same points, and the design is frozen.

Under ADR 0024, Claude Code drafts each batch and the lead reviews every item. By 2026-12-10:
- **Batches 1 and 2** (orders 1 to 20) were reviewed and adopted: 348 items, all answered Agree. The lead logged about 90 seconds of review per batch and described it as a quick pass, not a close read.
- **A stop at the ceiling** (100) was recorded.
- **Batch 3** (orders 21 to 30) was built and drafted (64 items), but not reviewed.

The lead then decided not to review any more pass 1 batches, and to stop pass 1 at the 20 comments already adopted. Two other options were declined: reviewing batch 3 to reach the floor of 30, and a sampled audit of each further batch.

The tooling can't record this. `annotate stop` takes only 30, 75 or 100, refuses a stop below the clusters already built (30), and pass 2 won't start until pass 1 reaches the recorded stop.

## Decision
1. **Holdout pass 1 stops at orders 1 to 20.** The reference set is batches 1 and 2 as adopted on 2026-12-10. This is below the pre-registered floor of 30, and the gate report lists it as a deviation from experiment design v1 §4. The design itself isn't edited.
2. **Batch 3 is withdrawn.** Its 64 drafted items come out of the draft file and the `claude-draft` import, so the raw records match the adoption again. Its 10 comments stay holdout comments, unannotated and not in the reference. The committed log records that the batch was built and drafted, and then withdrawn unreviewed.
3. **An early stop needs an ADR.** `annotate stop` gets a new option, `--at adopted --adr NNNN`. It records a stop at the last order the adopted reference set covers, here 20, and names the ADR that allows it. A stop can still only be lowered.
4. **Batches past the stop are withdrawn.** The same call marks each one `withdrawn` in the task manifest. Every command then leaves them out. Pass 2 still waits until the adoption matches the raw records, so pass 1 is re-imported without them first.
   - *Changed from the proposal:* the proposal refused the stop while a batch past it still had an import. That can't work, because the import refuses any draft that leaves out a built task. So the stop now withdraws the batch first, and the re-import follows.
5. **Passes 2 and 3 are unchanged.** Under ADR 0024 item 4, the lead still reviews each multi-member group and flagged pair in pass 2. Under ADR 0022 item 12, the lead still labels the pass 3 pairs alone. This decision doesn't touch either.

## Consequences
- **The holdout is small.** 20 comments and 348 reference occurrences, against the 30 to 100 comments the design planned for.
- **Several gate rates will probably be directional only.** AM-05 requires at least 30 genuine conflicts and at least 50 equivalent pairs in the holdout, plus distinct-unit floors (experiment design v1 §8.1). With 20 comments, most of them short, the conflict and equivalence minimums are unlikely to be met. Any rate below its minimum is reported as directional and can't support a "go" on its own. The ≥100 gold occurrences minimum is met (348). This is an expectation, not yet measured: it's measured after pass 3.
- **What the gate report says about the reference:** "Claude-drafted, lead-reviewed (quick pass, about 90 seconds per batch)", with the review counts (348 of 348 Agree). An Agree rate from a quick pass says little about the draft's quality, and the report says so.
- **The other caveats in ADR 0024** (anchoring, shared blind spots) still apply. With a quick review they carry more weight.
- **Small code change:** a new stop option, a withdrawn-batch record, and pass 2, adopt and timing limited to the stop. This is spec 006 FR-26 and AC-31.

## Alternatives considered
- **Review batch 3 and stop at the floor (30):** keeps the pre-registered design and needs no code, but takes one more review of 64 items. Declined by the lead.
- **Sampled audit of each further batch** (about 10 items, closely read): a larger holdout with a measured draft-quality figure. Declined by the lead.
- **Adopt batch 3 without review:** puts unreviewed Claude labels into the reference. Under ADR 0024, MI-04 and ADR 0012 they couldn't count toward the gate.
