# Proposal

## Why

G0 stopped on the anchor gap (fallback 3). At U2 the lead agreed with the Claude readers (mean F1 0.672) less than they agreed with each other (0.861), against a target of 0.761 (`openspec/changes/archive/2026-12-17-g0-unit/results.md`). Two readers on two models already agree, and Qwen3 32B output is valid at 173/174. What is missing is evidence that a person accepts Claude's labels. Without it, Claude-made references can't be G1's gold.

The explore session of 2026-12-17 found that G0's anchor mostly measured an unequal setup, not a disagreement about what counts. This diagnosis is exploratory and was made after the scores were seen, so it changes nothing in G0's verdict:
- **The setup was unequal.** The Claude readers worked from the full rubric sections, wrote a statement for each proposition and had no time limit. The lead worked from a 744-word summary, with statements optional, at about 6.7 seconds per sentence.
- **Where the rubric decides, it mostly sides with the readers.** By the session's own tagging, the unmatched units split into: splitting 24%, value statements and exhortations 24%, restatements 18%, claim vs recommendation 16%, short conclusions 13%, other 4%. The lead judged the misses to be their own mistakes.
- **Many disagreements are judgment calls.** Exact agreement with two Claude readers is the wrong bar there.

**Why the lead reviews rather than labels (lead, 2026-12-18):**
- The lead isn't necessarily a better judge of the rubric's criteria than Claude, so an independent labeling by the lead isn't ground truth either.
- What G1's gold needs is evidence that a person accepts Claude's labels on review. That is also the workflow G1 would use: one Claude draft, reviewed by the lead, as for the holdout drafts (ADR 0024).

**The question (lead, 2026-12-18):**

> At memoryless U2, when the lead reviews a Claude reader's labels, how often does the lead disagree with a proposition or find one missing?

G0b is on the roadmap as the only Now item, and its one dependency, G0, is Done (STOP).

## What Changes

**U2 becomes memoryless (lead, 2026-12-17):**
- A proposition is listed under **every** sentence that states it.
- U2 no longer applies "once per comment" or the fuller-mention rule (rubric §2.3, restatements). Folding restatements together moves to canonicalization (G3), which exists to group equivalent statements.
- **Why:** it removes a whole class of disagreement (restatements, 18% of G0's unmatched units). It also fits the pipeline: Qwen3 32B reads 6,000-character chunks, so it can't apply "once per comment" across chunks anyway.
- **Unchanged:** atomicity (AM-01), splitting, kinds (SiLab §4.4), and what isn't a proposition (§2.1).
- **Duplicate text stays out:** a pasted second copy of a page or letter (rubric §1.1) is still read once. It is an extraction artifact, not the commenter saying something again (lead, 2026-12-18).

**The lead reviews Claude's labels (lead, 2026-12-18):**
- **Whose:** reader A (Opus) labels a fresh anchor at memoryless U2. Reader B (Sonnet) doesn't read the anchor; it is used only for agreement on dev30.
- **What the lead does:** reviews reader A's labels on a local page, sentence by sentence, with the readers' rules at hand:
  - **Agree** or **Disagree** on each proposition reader A listed;
  - **Missing** on a sentence where reader A left a proposition out, once per proposition missing.
- **The bar** is on the disagree rate: (disagreed propositions + missing) divided by (reader A's propositions + missing). The value is set in `gate.md`.
- **No blind labeling:** the lead doesn't label the anchor first.

**The anchor:**
- It comes from the 91 never-annotated dev clusters, selected by a rule from metadata only and fixed before any read.
- It holds about 250 to 300 grid sentences (assumption), stratified across short letters and technical text.
- **Excluded:** G0's anchor comments, dev30, and the 23 pilot comments.

**A and V are measured again at memoryless U2 (lead, 2026-12-18):**
- **Why:** memoryless U2 is a different unit from G0's U2, with new reader instructions and a new Qwen3 32B prompt (G0's `g0-u2/v1` says "once per block").
- **A:** both Claude readers (ADR 0020) read dev30 at memoryless U2, scored as in G0.
- **V:** three Qwen3 32B runs over dev30 with prompt `g0-u2/v2`.
- **Bars:** the same as G0's.

**Only U2 is measured.** U2 is the finest unit that cleared A and V in G0. U1 failed V (157/174), and U3 and U4 aren't measured again.

**No pipeline behavior changes.** G0b only measures. It extends G0's measurement tooling (`evaluation/g0/`) for memoryless U2 and for the review.

## Capabilities

### New Capabilities
None. G0b is a measurement gate, so `.openspec.yaml` sets `skip_specs: true`, as in G0.

### Modified Capabilities
None.

## Impact

**Depends on:**
- **Register:** AM-01 (unchanged), AM-02 and AM-03 (U2 is matched by sentence identity, as in G0), AM-05 (minimum counts), AM-06 (holdout), D-04, DS-03, MI-04, SP-01, SP-02.
- **ADRs:** 0012 (Claude permitted), 0019 (Claude annotators and their limits), 0020 (two Claude readers on different models), 0021 (rubric v1.1), 0023 (Qwen3 32B), 0024 and 0027 (precedent for the lead reviewing Claude's labels), 0028 (NARROW), 0029 (per-stage gates).
- **Baseline:** SiLab §4.4.
- **Prior gate:** g0-unit (archived 2026-12-17): its grid code, scoring, freeze pattern and local page.

**Semantics:**
- Memoryless U2 departs from rubric §2.3 (restatements) and AM-02 (span matching) for G0b's readers. The instruction file states this.
- If G0b passes, the unit-implementation item needs an ADR for memoryless U2. It amends rubric §2.3, AM-02 and SiLab §4.4's occurrence counting, and makes duplicate merging part of G3's job. G0b doesn't write that ADR.

**Code:**
- Measurement tooling only, in `pipeline/src/evidence_mapper/evaluation/g0b/`, reusing `evaluation/g0/`:
  - the anchor and its grid;
  - memoryless reader instructions;
  - prompt `g0-u2/v2`;
  - the review page;
  - the scoring.
- No change to any file that `frozen-step5.json` or G0's `frozen.json` lists, and no change to frozen raw data.

**Data flows:**
- **Claude:** dev30 text and the anchor comments go to the Claude readers (ADR 0012).
- **Bedrock:** dev30 text goes to Qwen3 32B, for validity only.
- **Holdout:** none.

**Who decides:** A and V are Claude-reader and model results, so they never count toward a gate (MI-04). Here, as in G0, they only qualify the unit. The disagree rate is the lead's own judgment of Claude's labels.

**Cost (estimates; priced before running):**
- **Bedrock (assumption):** about $0.16 for 3 runs plus a smoke run (G0's U2 runs cost $0.049 to $0.051 each). Ceiling $1.
- **Claude readers:** they run in Claude Code sessions, with no API spend. Estimate: about 1.3 million input tokens, for 2 readers over dev30 and reader A over the anchor (assumption).
- **Lead time:** about 1.5 to 2 h in total:
  - reading the rules, about 20 min;
  - the review, 30 to 45 min (assumption: 7 to 10 s per sentence, about 270 sentences);
  - reviewing the artifacts and the results, about 1 h.

**Known limits:**
- **Review isn't independent.** Seeing Claude's labels first may push the lead toward agreeing. The lead accepts this: the lead isn't a better judge than Claude, and review is how G1's gold would be made. G0b measures acceptance on review, not independent correctness.
- **One person:** the lead is the only person on the team, so acceptance rests on one person's judgment.
- **One model reviewed:** only reader A's (Opus) labels are reviewed. Reader B's acceptance isn't measured.
- **Memoryless counts aren't G0's counts,** so A isn't directly comparable with G0's.
- **The anchor uses part of the reserved dev clusters,** which leaves fewer for G1's development.

**What follows:**
- **G0b passes:** memoryless U2 is the unit, and Claude reads (Opus) reviewed by the lead can serve as G1's gold. The "Lead-labeled reference" item is dropped. Unit implementation, G1 and G3 are unblocked.
- **G0b fails:** see the fallback in `gate.md`.

**Decided by the lead:**
- **2026-12-17:** U2 is memoryless; G0b goes on the roadmap as the next gate.
- **2026-12-18:** the review design (agree or disagree on each of reader A's propositions, plus Missing), replacing the earlier two-stage design (blind labeling, then tagging) before any scored run; reader A (Opus) is the reader reviewed; the bar is a disagree rate ≤ 0.10; duplicate text stays out; A and V are measured again.
