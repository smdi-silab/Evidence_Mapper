# Roadmap

**Iteration 2 goal:** answer the feasibility question one stage at a time, with a small gate per stage, ending in GO / NARROW / STOP (ADR 0029).
**Kinds:** *gate* = an OpenSpec change under the `gate` schema (the default); *build* = a change under `--schema spec-driven`.
**Rules:** see CLAUDE.md, OpenSpec workflow. Claude Code updates this file whenever it archives a change.

## Now
| Item | Kind | Change | Depends on | Status |
|---|---|---|---|---|
| G0b Acceptability anchor: does a person accept the Claude readers' labels, at U2? Two stages (lead, 2026-12-17): (1) the lead labels a fresh anchor blind, with the same instructions and rubric sections as the Claude readers; (2) the lead tags each disagreement SLIP, BOTH OK or CLAUDE WRONG, shown without saying which reader wrote which label. The gate bar is on the CLAUDE WRONG rate (threshold set by the lead in `gate.md`); raw lead-against-Claude agreement is reported too | gate | (not created) | G0: Done (STOP) | Not started. Why: G0's anchor gap mostly reflected an unequal setup: the lead worked from a summary at about 6.7 s per sentence, the readers from the full rubric. Many disagreements are judgment calls, where exact agreement is the wrong bar. To settle in the proposal: anchor from the ~91 reserved dev clusters, stratified (short letters and technical text), about 250 to 300 sentences, never G0's 8 anchor comments (the lead has since seen Claude's labels on them); a statement or "two in one?" check per proposition; whether U2 drops "once per comment" (memoryless; duplicates go to G3); new Claude reads for the new comments. Lead time (estimate): about 20 min reading, 60 to 75 min labeling at 12 to 15 s per sentence, 15 to 20 min tagging. Inputs: G0 `results.md` and the 2026-12-17 explore session's diagnosis (exploratory, after the scores) |

## Next
| Item | Kind | Depends on | Note |
|---|---|---|---|
| Lead-labeled reference: a priced proposal for a reference the lead labels, to serve as G1's gold, with the unit question reopened on it | to decide (proposal first) | G0b | Needed only if G0b fails. If G0b passes, Claude-made references reviewed by the lead can serve as G1's gold. G0's fallback 3: Claude-made references can't serve as G1's gold. Price the lead's hours from the anchor's measured rate (about 6.7 s per sentence), say which clusters it uses (the ~91 reserved dev clusters or a slice of the 187 holdout clusters), and say how one person can be the reference. Inputs from G0 are in `openspec/changes/archive/2026-12-17-g0-unit/results.md` |
| Unit implementation (sentence splitter, if a unit with sentences is chosen) | build | a unit choice (G0 chose none; G0b would choose U2 if it passes) | On hold: G0 stopped with no unit chosen. Needs an ADR: changes SiLab §4.4. Also detect reference-list fragments (citation details the splitter makes into sentences) and keep them off the proposition grid without losing them as evidence (SiLab §4.6) |
| Technical debt, model output format: decide whether label-only outputs (G0's U3 and U4) need JSON, or a line format (`<unit-id> <label>`) parsed into the schema in code; and use short local unit IDs (`s0042`) mapped back in code instead of full comment IDs | build | a unit choice | Raised by the lead on 2026-12-17 in g0-unit, kept out of G0 on purpose. A line format removes JSON syntax errors only; missing, unknown or repeated IDs and truncation still need checks. U2 keeps some structure (free-text statements). Check first what caused spike 1's invalid E1 calls (error classes only). Measure validity in the format the pipeline will use; a format change after G0's freeze needs an ADR (gate.md fallback 1) |
| G1 Extraction: E1 recall and precision on dev, then one holdout check | gate | G0b (or, if it fails, lead-labeled reference), unit implementation | Blocked: G0 stopped (anchor gap failed), so there is no unit and no gold yet. G0b decides where the gold comes from |
| G2 Attribution: quoted spans verify at their locators | gate | G1 | Mostly deterministic |
| G3 Grouping: canonicalization on gold occurrences | gate | a unit choice (G0b) | Blocked: G0 chose no unit; G0b may. Gold inputs; runs alongside G1 |
| G4 Retrieval: recall@K on gold propositions | gate | G3 | Gold inputs; no LLM cost |
| G5 Relations, LLM baseline: P2 on gold pairs | gate | G4 | Sets the bar for G5b |
| Pair corpus: more labeled pairs, from a second docket if dev runs short | build | — | Needs an ADR (with the DeBERTa decision) |
| DeBERTa fine-tune: local, pinned weights, recorded seed | build | Pair corpus | Runs locally (ADR 0012) |
| G5b DeBERTa: matches P2 per label on the same gold pairs; passing replaces P2 | gate | G5, DeBERTa fine-tune | Fallback: pre-filter before P2 |

## Later (only if the gates pass)
| Item | Kind | Depends on |
|---|---|---|
| G6 End-to-end: all stages chained on the holdout | gate | G1 to G5b |
| MVP: one docket ingested, web app (SiLab §8) | build | G6 GO or NARROW |

## Done
| Item | Change (archive folder) | Result |
|---|---|---|
| Spike 1, specs 001 to 008 | `openspec/changes/archive/`: `2026-11-25-001-spike-foundation`, `2026-11-25-002-ci`, `2026-12-01-003-docket-shortlist`, `2026-12-01-004-import-and-freeze`, `2026-12-03-005-cluster-and-split`, `2026-12-10-006-annotation-agreement`, `2026-12-10-007-model-development`, `2026-12-11-008-holdout-runs-and-pass3` | Built and ran the single-gate spike |
| Spike 1 gate scoring, spec 009 | `openspec/changes/archive/2026-12-16-009-gate-scoring` | Rule outcome STOP / REFRAME: extraction recall 114/348 = 32.8% (docs/gate-report.md); lead's decision NARROW (ADR 0028): no web app or conflict edges for now, continue with iteration 2's gates |
| OpenSpec adoption | feat/openspec-adoption | OpenSpec 2.4.1, gate schema (ADR 0029) |
| G0 Unit | `openspec/changes/archive/2026-12-17-g0-unit` | **STOP** (fallback 3, anchor gap): no unit clears A, V and G. The lead agrees with the Claude readers less than they agree with each other: U2 lead mean 0.672 against A–B 0.861 (target 0.761), U3 0.727 against 0.910. U4's G is DIRECTIONAL (28 lead positives, under 30), and U1 also fails validity (157/174). Bedrock $0.6185 |
