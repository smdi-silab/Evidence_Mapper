# Proposal

## Why

G0 and G0b both stopped on agreement bars: Claude with Claude, and the lead with Claude (`openspec/changes/archive/2026-12-17-g0-unit/results.md`, `openspec/changes/archive/2026-12-23-g0b-acceptability/results.md`). What counts as one claim or recommendation is partly a judgment call, so exact agreement between reasonable readers won't settle. For this tool, the standard is whether its output is **reasonable on review** (lead, 2026-12-23). The tool never judges truth, every output links to its source passage, and a person checks what it proposes.

G0b already measured that standard for Opus: the lead reviewed reader A's labels and disagreed with or added 1 of 198 (D = 0.005). The model the pipeline runs, Qwen3 32B (ADR 0023), has never had its content reviewed. G0 and G0b checked only that its output was valid. This gate closes that gap.

**The question (lead, 2026-12-23):**

> When the lead reviews Qwen3 32B's extractions the way they reviewed Opus's in G0b, how often does the lead disagree with a proposition or find one missing?

This item isn't on the roadmap yet. With this change it goes into Now, replacing "Unit and gold after G0b", which G0b's fallback 3 left for the lead to decide.

## What Changes

**The standard moves from agreement to review (lead, 2026-12-23):**
- Extraction is judged by the lead's review of the model's own output: Agree, Disagree or Missing, as in G0b.
- No gold reference and no Claude readers are needed for this gate.
- If the gate passes, this replaces "agreement with gold" as the extraction standard for iteration 2. An ADR records that (see Impact).

**What is reviewed:**
- **Output:** Qwen3 32B's existing memoryless U2 extractions from one of G0b's complete scored runs (prompt `g0-u2/v2`, Bedrock `qwen.qwen3-32b-v1:0`). No new model calls. Which run is fixed before the review (proposed: `run-20261219T030906Z-g0b-qwen3-32b-u2m-run1`; the three runs are at temperature 0).
- **Comments:** dev30's 28 shorter comments, on G0's committed grids: 187 grid sentences. Qwen's run 1 lists 180 propositions on them, with no invalid call.
- **Left out:** the two long technical reports (-0313 and -0338, 435 sentences). They are where both gates' readers disagreed and where Qwen's one failing call sits. They stay a known limit for a later item (see Impact).
- **The unit:** memoryless U2, as in G0b: for each grid sentence, 0 to n propositions, each with a kind (SiLab §4.4) and a statement. A proposition is listed under every sentence that states it.

**How the lead reviews:**
- On G0b's review page, reused, showing Qwen's propositions instead of reader A's.
- The same marks and judging rules as G0b: **Agree** and **Disagree** on each listed proposition, **Missing** once per proposition left out.
- The lead doesn't see Opus's dev30 labels during the review.

**What is measured:**
- **D**, the disagree rate: (Disagree + Missing) / (Qwen's propositions + Missing), as in G0b.
- **Reported only:** D by kind, the Disagree and Missing split, the Disagree reasons, and D next to G0b's Opus figure (0.005).
- **The bar, minimum counts, stop criteria and fallback** go in `gate.md`, and the lead sets them. Suggested starting point: G0b's D ≤ 0.10 and at least 150 propositions in D's denominator.

**No pipeline behavior changes.** The gate only measures. It adapts G0b's review tooling (`evaluation/g0b/`) to load Qwen's outputs.

## Capabilities

### New Capabilities
None. G1r is a measurement gate, so `.openspec.yaml` sets `skip_specs: true`, as in G0 and G0b.

### Modified Capabilities
None.

## Impact

**Depends on:**
- **Register:** AM-01 (atomicity, unchanged), AM-05 (minimum counts), AM-06 (holdout untouched), D-04, MI-04, SP-01, SP-02.
- **ADRs:** 0012 (where comment data may go), 0020 (dev30 and its Claude annotations), 0023 (Qwen3 32B), 0024 and 0027 (precedent for the lead reviewing model output), 0028 (NARROW), 0029 (per-stage gates).
- **Baseline:** SiLab §4.4.
- **Prior gates:** g0-unit (grids, scoring) and g0b-acceptability (memoryless U2, Qwen's runs, the review page and the D definition).

**If the gate passes, one ADR (not written by this change)** records:
- memoryless U2 as the unit, amending rubric §2.3 (restatements), AM-02 and SiLab §4.4's occurrence counting, with merging repeats moving to G3;
- "reasonable on the lead's review" as the extraction standard, in place of agreement with gold;
- long technical reports as out of scope for now.

The roadmap then unblocks unit implementation and G3, and rewrites G1 around the review standard.

**Code:** measurement tooling only, under `pipeline/src/evidence_mapper/evaluation/`, reusing G0b's review page and scoring. No change to any file that `frozen-step5.json`, G0's `frozen.json` or G0b's `frozen.json` lists, and no change to frozen raw data.

**Data flows:** none new. Qwen's outputs already sit in the gitignored `data/work/runs/`. No Bedrock or Claude calls, and nothing with comment text or model output is committed or logged (SP-01).

**Cost (estimates):**
- **Bedrock and Claude:** none.
- **Lead time (assumption):** about 1 to 1.5 h in all:
  - the review, about 26 min (187 sentences at G0b's 8.4 s per sentence);
  - reading the proposal and gate, about 15 min;
  - reviewing the results, about 30 min.

**Known limits:**
- **The review isn't independent.** The lead sees Qwen's output before judging it, as in G0b. That's the point: the standard is acceptance on review.
- **One person.** D is the lead's judgment, and the lead is the whole team.
- **Dev data.** dev30 is spike 1's development set, and E1 prompts were tuned on it (G0 known limit). `g0-u2/v2` wasn't changed after any dev30 result. Even so, D here may flatter Qwen a little (assumption).
- **Short comments only.** Nothing here says how Qwen does on long technical reports.
- **Review catches bad output better than missing output.** Missing marks depend on the lead noticing what isn't there.
