# Proposal

## Why

Spike 1 failed upstream, at extraction. Recall was 114/348 = 32.8%, and 11 of 64 holdout E1 calls were schema-invalid, all of them in long letters (`docs/gate-report.md` §3; ADR 0028). Every later gate (G1 to G6) counts in some unit, so iteration 2 has to settle the unit first (roadmap item G0, ADR 0029).

Two parts of the unit question are already measured, and two are not:
- **Measured, reader against reader:** two Claude readers already agree at the atomic unit, span F1 578/694 = 0.833 on dev30, above the 0.70 bar (`data/manifests/annotation/EPA-HQ-OW-2023-0222.v1.dev30/agreement.md`).
- **Not measured, person against Claude:** whether a person agrees with Claude at any unit (gate report §2, limit 3; ADR 0019).
- **Not measured, model validity:** whether the pipeline model can output a given unit validly.

**The question (decided by the lead in the explore session, 2026-12-16):**

> Which is the finest unit that readers agree on, that a person agrees with, and that the pipeline model (Qwen3 32B on Bedrock, ADR 0023) can output validly?

This replaces the roadmap's wording ("which unit do two readers agree on, and does output stay schema-valid"). The new wording adds the person-against-Claude check and names the model.

## What Changes

**Four candidate units, finest to coarsest:**

| Unit | What the reader does | Effect on decided semantics |
|---|---|---|
| **U1 atomic** | Draws spans, under AM-01 and rubric v1.1 as they stand. | None. |
| **U2 sentence-anchored atomic** | Boundaries are fixed sentences from the existing splitter (`sentences()` in `extraction/baseline.py`). For each sentence the reader lists 0 to n propositions, each with a kind (SiLab §4.4) and a normalized statement. No span drawing. | Keeps AM-01 and §4.4. Would amend rubric §2.4 (spans) and AM-02 (matching). |
| **U3 sentence** | One label per sentence: none, claim, recommendation or both. | Breaks AM-01 (rubric A3, A5, A7). |
| **U4 passage** | Labels a paragraph or section: claim, recommendation or neither. | Can't carry equivalence or conflict, so G3 and G5 would need redesigning. |

**Readers:**
- **Claude pair:** two Claude agents on different models (Opus and Sonnet, as in ADR 0020) read every unit on every G0 comment.
- **Human anchor:** the lead labels 8 short dev30 comments, blind, at U2 only. U2 is fixed now, before any Claude result. The lead sees no Claude or model output for those 8 comments before labeling.
- **Qwen3 32B is not a reader.** It is used only to measure validity.

**Data:** dev30 (`EPA-HQ-OW-2023-0222.v1.dev30`, 30 comments).
- **The U1 arm is rerun** (lead, 2026-12-16), under rubric v1.1, with the same two reader models as U2 to U4, so all four units share readers. Dev30's earlier figure (0.833) is context only. It mixes v1 (29 comments) with v1.1 (-0313, register task 11), and its reader model versions weren't recorded.
- Dev30's 362 adjudicated occurrences are reused for the resolution-lost measure.
- The 23 pilot comments are excluded (mixed rubric versions v0.x).
- The roughly 91 never-annotated dev clusters are kept for the fallback and for G1.

**What is measured:**
- **Agreement:** Claude-against-Claude F1 on each unit's own grid. U1 is matched by AM-02; U2 to U4 by segment identity.
- **Resolution lost:** dev30's adjudicated atomic occurrences, projected onto each coarser grid. No new reading is needed.
- **Validity:** schema-valid Qwen3 32B calls ÷ all calls, per unit.
- **Anchor gap:** the lead's F1 against Claude, compared with Claude against Claude, on the same 8 comments.

**Not set here:** exact definitions, thresholds, stop criteria and the fallback go in `gate.md`, which is written and approved before any scored run.

**Decision rule:** choose the finest unit, in the order U1, U2, U3, U4, that clears every bar.

**Holdout bookkeeping (no holdout reading in G0):**
- **Retired as holdout:** orders 1 to 20 (scored once; their diagnostics shaped iteration 2) and orders 21 to 30 (drafted, then withdrawn unreviewed).
- **Regression set:** orders 1 to 20 stay one. They are always reported separately and never count toward a gate.
- **Still valid holdout:** orders 31 to 100 and the 117 unmarked clusters, 187 in all.
- **Record:** a `docs/contamination-log.md` entry gives the retirement and its reason.

**No pipeline behavior changes.** G0 only measures. Any tooling it needs serves the measurement only.

## Capabilities

### New Capabilities
None. G0 is a measurement gate, so `.openspec.yaml` sets `skip_specs: true` (lead, 2026-12-16).

### Modified Capabilities
None.

## Impact

**Depends on:**
- **Register:** AM-01, AM-02, AM-03, AM-06, D-04, D-07, MI-04, SP-01, SP-02, DS-03.
- **ADRs:** 0010 (pair labels, unchanged), 0012 (Claude permitted), 0018, 0019, 0020 (Claude readers), 0021 (rubric v1.1), 0023 (Qwen3 32B), 0025 (holdout stopped at 20), 0028 (NARROW), 0029 (per-stage gates).
- **Baseline:** SiLab §4.4 and §7.5.

**Code:**
- Measurement tooling in `pipeline/`: unit grids, projection, agreement and bootstrap, validity runs.
- No change to any file that `frozen-step5.json` lists, and no change to frozen raw data.

**Data flows:**
- **Claude:** dev30 text goes to the Claude readers (ADR 0012).
- **Bedrock:** dev30 text goes to Qwen3 32B for the validity runs.
- **Holdout:** none.
- **Results:** Claude results never count toward a gate. Here they only choose a unit (MI-04).

**Cost (estimates; priced before running):**
- **Bedrock, budget $5** (lead, 2026-12-16). Basis: E1 over dev30 cost $0.0957 measured (`run-20261209T202431Z-e1-qwen3-32b-v1-0-e1-v1.json`). Assumption: per-sentence calls resend 2 to 3 times the context; 4 units × 3 runs.
- **Claude readers:** about 4 to 5 million input tokens for 2 readers × 4 units, U1 rerun included. This is an estimate, with no dollar figure yet.
- **Lead time:** about 2 to 2.5 h in total:
  - the anchor, 45 to 60 min (assumption: 5 to 10 seconds per sentence);
  - reviewing the artifacts, about 1 h;
  - reading the results, about 15 min.

**Known limits:**
- **E1 prompt tuning:** the E1 prompt was tuned on dev30, which flatters U1's validity a little.
- **Anchor size:** 8 comments gives point estimates only.
- **Claude reader versions:** G0 records the exact model IDs of both readers. Dev30 didn't, which is why U1 is rerun.

**Consequences for later gates (not G0's to decide):**
- **Unit implementation:** if G0 picks anything but U1, this roadmap item needs an ADR. U2 amends AM-02 and rubric §2.4; U3 and U4 amend AM-01.
- **Holdout slices:** G1 and G6 each plan a holdout check. Before G1, split the 187 remaining clusters into one slice per gate, so repeated looks don't wear the holdout down.
- **G5:** the docket has 3 conflict labels in 258 pairs (gate report Appendix A). G5 can't be tested on this holdout, whatever G0 decides.
- **If the anchor gap fails:** Claude-made references can't be G1's gold. The alternative is for the lead to label G1's reference, priced first, as a new proposal.

**Decided by the lead (2026-12-16):** rerun the U1 arm; `skip_specs: true`; Bedrock budget $5; G0 marked "in progress" on the roadmap.

**Open question for the lead:** do the Claude readers run on the API, priced before running, or in Claude Code sessions? To settle before `design.md`.
