# ADR 0030: Memoryless U2 is the unit, and extraction is judged by the lead's review

- **Status:** Accepted (lead, 2026-12-24)
- **Date:** 2026-12-24
- **Register:** AM-13 (new); amends AM-02 for iteration 2's extraction gates. AM-01 (atomicity) unchanged. Related: MI-04, AM-05, AM-06. ADRs 0023 (Qwen3 32B), 0024 and 0027 (the lead reviewing drafts and judgments), 0028 (NARROW), 0029 (per-stage gates).
- **Source:** the "Decision fed" table of G1r's `gate.md`, GO row (`openspec/changes/archive/2026-12-23-g1r-qwen-review/`).

## Context
Iteration 2 tests extraction one stage at a time (ADR 0028, ADR 0029). Three gates have asked what the extraction unit is and how to judge it.
- **G0 (STOP, 2026-12-17):** no unit cleared agreement, validity and the anchor gap. The lead agreed with the Claude readers less than they agreed with each other (U2: lead mean 0.672 against A–B 0.861).
- **G0b (STOP, 2026-12-23):** made U2 memoryless. A proposition is listed under every sentence that states it, and merging repeats moves to canonicalization. Reader agreement failed (A = 706/1022 = 0.691, bar 0.70). It failed only on the two long technical reports: the other 28 dev30 comments gave 0.919, and -0313 and -0338 gave 0.554. The lead's review of Opus's labels cleared easily: D = 1/198 = 0.005.
- **G1r (GO, 2026-12-23):** the lead reviewed Qwen3 32B's own memoryless U2 output on dev30's 28 shorter comments. D = 1/181 = 0.0055 (bar 0.10; 0 Disagree, 1 Missing; bootstrap [0.000, 0.019]; minimums met).

What counts as one claim or recommendation is partly a judgment call, so exact agreement between reasonable readers won't settle (G1r proposal). The tool never judges truth, every output links to its source passage, and a person checks what it proposes. For that use, the right test is whether the output is reasonable when a person reviews it (lead, 2026-12-23). G1r's GO row commits to recording that, with the unit and the scope, in one ADR.

## Decision
1. **The extraction unit is memoryless U2**, as G0b defines it (`docs/g0b/reader-u2m.md`, prompt `g0-u2/v2`):
   - The input is a comment split into numbered sentences. For each sentence, the output is 0 to n propositions, each with a kind (claim or recommendation, SiLab §4.4) and a normalized statement.
   - A proposition is listed under **every** sentence that states it. Within one sentence, it is listed once.
   - **Rubric §2.3's restatement rule and fuller-mention rule don't apply to extraction.** Merging repeats of one proposition within a comment is part of canonicalization, and is measured in G3.
   - **Unchanged:** atomicity (AM-01, rubric §2.3's splitting rules), the two kinds (SiLab §4.4), what isn't a proposition (rubric §2.1), and duplicate text (rubric §1.1: a pasted second copy of a page or letter is read once).
2. **The extraction standard is "reasonable on the lead's review"**, in place of agreement with gold:
   - The lead reviews the model's own output, sentence by sentence, with the reader rules at hand: **Agree** or **Disagree** on each proposition, and **Missing** once per proposition left out, as in G0b and G1r.
   - The measure is D = (Disagree + Missing) / (the model's propositions + Missing).
   - Each extraction gate sets its own bar, minimum counts, stop criteria and fallback in its `gate.md` (ADR 0029). G1r's bar was D ≤ 0.10, on the point estimate.
   - No gold reference and no Claude readers are needed to judge extraction. The roadmap item "Lead-labeled reference" is dropped.
3. **Long technical reports are out of scope for now.**
   - The known cases are dev30's -0313 and -0338. They're where reader agreement failed in G0 and G0b, and where the model's one deterministic invalid call sits (-0313 chunk 10).
   - Extraction gates measure the shorter comments only, and report long technical reports as a known limit.
   - The pipeline still ingests these comments and keeps them in its frozen data (SiLab §4.3: never discard occurrences). This ADR only takes them out of what extraction is judged on.
   - The rule that tells a long technical report from other comments is set in the unit implementation change's proposal, for the lead. G0b's "more than 40 sentences" isn't that rule: its two long-stratum comments (-0317 and -0611) reviewed well.
4. **What this amends:**
   - **Rubric §2.3 (restatements),** for iteration 2's extraction. Rubric v1.1 isn't edited: `data/manifests/runs/frozen-step5.json` lists it, so it stays as frozen. The memoryless rule lives in the reader instructions (`docs/g0b/reader-u2m.md`) and the prompt, and in any later rubric version.
   - **AM-02** no longer decides extraction quality in iteration 2. Gates that still match predictions to gold (G4's recall@K and G5's pairs, as the roadmap has them now) say in their proposals how memoryless repeats are matched. Experiment design §6.1's "a prediction matching a restatement is a duplicate" doesn't carry over by default.
   - **Occurrence counting (SiLab §4.3 and §4.4):** a repeated proposition is one occurrence per sentence until canonicalization merges the repeats. SiLab §4.3's warning not to treat occurrence counts as votes applies more strongly before that merge. The SiLab spec text is unchanged; this ADR records the amendment. (G1r's `gate.md` names "SiLab §4.4's occurrence counting". The counting rules are in §4.3; §4.4's kinds are unchanged.)

## Consequences
- **Unit implementation can start** once this ADR is accepted: the sentence splitter and the proposition grid in the pipeline, as the roadmap's Now item describes.
- **G3 is unblocked,** and it carries more: it merges repeats within a comment as well as equivalent propositions across comments. Its proposal says what it is measured against, since extraction no longer has gold.
- **G1 is the same review on fresh comments** (reserved dev clusters or holdout), because G1r ran on dev data that spike 1's prompts were tuned on.
- **Extraction gates get cheaper.** No Claude reader runs and no gold labeling, only the lead's review: about 28 minutes for G1r's 187 sentences, leaving out one comment left open over a break (G1r results, assumption).
- **The standard is weaker than blind agreement,** and every report says so:
  - The lead sees the model's output before judging it, so D measures acceptance on review.
  - Missing output is harder to notice than bad output.
  - One reviewer, who is the whole team.
- **D counts toward a gate.** It's the lead's judgment of the model's own output. Claude-reader results still never count (MI-04).
- **What to watch:**
  - Run-to-run variation: at temperature 0, Qwen's run 1 agrees with runs 2 and 3 at 284/340 and 314/354. A gate reviews one run.
  - Repeat volume: memoryless output repeats propositions within a comment. If G3 can't merge them reliably, counts and the issue matrix inflate.
  - Long technical reports: substantive comments often come as reports (D-02). Leaving them out narrows what the tool covers until a later item takes them on.

## Alternatives considered
- **Return to G0's U2 (once per comment, fuller mention) with a new gold source.** G0's U2 cleared agreement and validity but failed G0's anchor gap. It would still need gold, and the model can't apply "once per comment" across its 6,000-character chunks.
- **Keep agreement with gold as the standard, with a lead-labeled reference.** It is the stronger test, but it costs the most lead time, and G0 showed the lead's own labels differ from careful readers' on judgment calls that don't make either reading wrong.
- **Bring long technical reports in scope now,** with a rubric rule for a report's methods, cited findings and descriptions of the record (G0b's rule questions). Not chosen for now: it needs a rubric revision and its own measurement, and it would hold up the shorter comments, which pass.
- **Merge repeats inside extraction,** as a step after the per-sentence pass. Not chosen: merging is what canonicalization does, so it's measured once, in G3.
