# Proposal

## Why

G0 stopped on the anchor gap (fallback 3). At U2 the lead agreed with the Claude readers (mean F1 0.672) less than they agreed with each other (0.861), against a target of 0.761 (`openspec/changes/archive/2026-12-17-g0-unit/results.md`). Two readers on two models already agree, and Qwen3 32B output is valid at 173/174. What is missing is evidence that a person accepts Claude's labels, and without it Claude-made references can't be G1's gold.

The explore session of 2026-12-17 found that G0's anchor mostly measured an unequal setup, not a disagreement about what counts. This diagnosis is exploratory and was made after seeing the scores, so it changes nothing in G0's verdict:
- **The setup was unequal.** The Claude readers worked from the full rubric sections, wrote a statement for each proposition and had no time limit. The lead worked from a 744-word summary, with statements optional, at about 6.7 seconds per sentence.
- **Where the rubric decides, it mostly sides with the readers.** By the session's own tagging, the unmatched units split into: splitting 24%, value statements and exhortations 24%, restatements 18%, claim vs recommendation 16%, short conclusions 13%, other 4%. The lead judged the misses to be their own mistakes.
- **Many disagreements are judgment calls.** Exact agreement with two Claude readers is the wrong bar there, because two Claude models may break ties the same way.

**The question (lead, 2026-12-17):**

> At memoryless U2, does a person working from the same instructions as the Claude readers accept the Claude readers' labels?

G0b is on the roadmap as the only Now item, and its one dependency, G0, is Done (STOP).

## What Changes

**U2 becomes memoryless (lead, 2026-12-17):**
- A proposition is listed under **every** sentence that states it.
- U2 no longer applies "once per comment" or the fuller-mention rule (rubric §2.3, restatements). Folding restatements together moves to canonicalization (G3), which exists to group equivalent statements.
- **Why:** it removes the restatement category of disagreement (18% of G0's unmatched units) without asking a person to remember earlier sentences. It also fits the pipeline: Qwen3 32B reads 6,000-character chunks, so it can't apply "once per comment" across chunks anyway.
- **Unchanged:** atomicity (AM-01), splitting, kinds (SiLab §4.4), and what isn't a proposition (§2.1).
- **Duplicate text stays out (proposed):** a pasted second copy of a page or letter (rubric §1.1) is still read once. It is an extraction artifact, not the commenter saying something again.

**Two-stage acceptability anchor (lead, 2026-12-17):**
- **Stage 1, blind labeling:** the lead labels a fresh anchor at memoryless U2, with the same instruction file and rubric sections as the Claude readers. There is a check on each proposition for two-in-one sentences, or a statement is required (the choice is made in `design.md`). The lead sees no Claude or model output for these comments before labeling.
- **Stage 2, tagging:** for each place where the lead's labels differ from a reader's, the lead sees the lead's label and the reader's label, without being told which reader wrote it. The lead tags each one:
  - **SLIP:** the lead's own mistake;
  - **BOTH OK:** a judgment call, where the reader's reading is defensible;
  - **CLAUDE WRONG.**
- **The bar is on the CLAUDE WRONG rate.** The lead sets the threshold in `gate.md` before any scored run. Raw lead-against-Claude agreement, as in G0, is reported alongside but isn't a bar.

**The anchor:**
- It comes from the roughly 91 never-annotated dev clusters, selected by a rule from metadata only and fixed before any read.
- It holds about 250 to 300 grid sentences (assumption), stratified across short letters and technical text, so that it resembles the text A is measured on. G0's anchor held only the shortest comments.
- **Excluded:** G0's 8 anchor comments, because the lead has since seen Claude's labels on them (explore session, 2026-12-17). Dev30 and the 23 pilot comments are excluded too.

**A and V are measured again at memoryless U2 (proposed):**
- **Why:** memoryless U2 is a different unit from G0's U2, with new reader instructions and a new Qwen3 32B prompt (G0's `g0-u2/v1` says "once per block"). G0's A and V don't carry over.
- **A:** the two Claude readers (ADR 0020) read dev30 at memoryless U2, with the same scoring as G0.
- **V:** three Qwen3 32B runs over dev30 with prompt `g0-u2/v2`.
- **Bars:** the same as G0's, unless the lead sets others in `gate.md`.

**Only U2 is measured.** U2 is the finest unit that cleared A and V in G0. U1 failed V (157/174). U3 and U4 aren't measured again.

**No pipeline behavior changes.** G0b only measures. It extends G0's measurement tooling (`evaluation/g0/`) for memoryless U2 and for stage 2.

## Capabilities

### New Capabilities
None. G0b is a measurement gate, so `.openspec.yaml` sets `skip_specs: true`, as in G0.

### Modified Capabilities
None.

## Impact

**Depends on:**
- **Register:** AM-01 (unchanged), AM-02 and AM-03 (U2 is matched and scored by sentence identity, as in G0), AM-05 (minimum counts), AM-06 (holdout), D-04, DS-03, MI-04, SP-01, SP-02.
- **ADRs:** 0012 (Claude permitted), 0019 (Claude annotators and their limits), 0020 (two Claude readers on different models), 0021 (rubric v1.1), 0023 (Qwen3 32B), 0024 and 0027 (precedent for the lead reviewing Claude's labels), 0028 (NARROW), 0029 (per-stage gates).
- **Baseline:** SiLab §4.4.
- **Prior gate:** g0-unit (archived 2026-12-17): its grid code, scoring, freeze pattern and anchor page.

**Semantics:**
- Memoryless U2 departs from rubric §2.3 (restatements) and AM-02 (span matching) for G0b's readers. The instruction files state this.
- If G0b passes, the unit-implementation item needs an ADR for memoryless U2. It amends rubric §2.3, AM-02 and SiLab §4.4's occurrence counting, and makes duplicate merging part of G3's job. G0b doesn't write that ADR.

**Code:**
- Measurement tooling only, in `pipeline/src/evidence_mapper/evaluation/g0/`:
  - grids for the new anchor comments;
  - memoryless reader instructions;
  - prompt `g0-u2/v2`;
  - the stage-1 page with the two-in-one check;
  - the stage-2 tagging page;
  - scoring of the CLAUDE WRONG rate.
- No change to any file that `frozen-step5.json` or G0's `frozen.json` lists, and no change to frozen raw data.

**Data flows:**
- **Claude:** dev30 text and the anchor comments go to the Claude readers (ADR 0012).
- **Bedrock:** dev30 text goes to Qwen3 32B, for validity only.
- **Holdout:** none.

**Who decides:** A and V are Claude-reader and model results, so they never count toward a gate (MI-04). Here, as in G0, they only qualify the unit. The acceptability measure is the lead's own judgment of Claude's labels.

**Cost (estimates; priced before running):**
- **Bedrock (assumption):** about $0.15 for 3 runs plus a smoke run. G0's U2 runs cost $0.049 to $0.051 each. Proposed ceiling $1.
- **Claude readers:** they run in Claude Code sessions, with no API spend. Estimate: about 1.5 million input tokens, for 2 readers over dev30 and the anchor (assumption, scaled from G0's estimate of 4 to 5 million for 4 units).
- **Lead time:** about 2.5 to 3 h in total:
  - reading the instructions and rubric sections, about 20 min;
  - stage 1, 60 to 75 min, at 12 to 15 s per sentence (assumption);
  - stage 2, 15 to 20 min (assumption: 40 to 60 disagreements at about 20 s each);
  - reviewing the artifacts and the results, about 1 h.

**Known limits:**
- **One person:** the lead is the only person on the team, so acceptability rests on one person's judgment.
- **Stage 2 isn't blind to Claude:** seeing Claude's label may push the lead toward BOTH OK. The tag definitions and the bar are fixed before any run, and stage 2 hides which reader wrote which label. Stage 1's raw agreement is reported as a check.
- **Memoryless counts aren't G0's counts:** propositions per sentence rise where commenters repeat themselves, so A and the raw agreement aren't directly comparable with G0's numbers.
- **The anchor uses part of the reserved dev clusters,** which leaves fewer of them for G1's development.

**What follows:**
- **G0b passes:** memoryless U2 is the unit. Claude references, reviewed by the lead, can serve as G1's gold. The "Lead-labeled reference" item is dropped. Unit implementation, G1 and G3 are unblocked.
- **G0b fails:** the "Lead-labeled reference" proposal goes ahead, as G0's fallback 3 set out. The fallback is fixed in `gate.md`.

**Decided by the lead (2026-12-17):** the two-stage acceptability design; U2 is memoryless; the bar is on the CLAUDE WRONG rate, with the threshold set by the lead in `gate.md`; G0b goes on the roadmap as the next gate. Items marked (proposed) came from Claude Code. The lead approved all of them on 2026-12-18.
