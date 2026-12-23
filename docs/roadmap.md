# Roadmap

**Iteration 2 goal:** answer the feasibility question one stage at a time, with a small gate per stage, ending in GO / NARROW / STOP (ADR 0029).
**Kinds:** *gate* = an OpenSpec change under the `gate` schema (the default); *build* = a change under `--schema spec-driven`.
**Rules:** see CLAUDE.md, OpenSpec workflow. Claude Code updates this file whenever it archives a change.

## Now
| Item | Kind | Change | Depends on | Status |
|---|---|---|---|---|
| Unit and gold after G0b: the lead decides, in a new proposal, whether to return to G0's U2 (fallback 3 of G0b) and where G1's gold comes from | to decide (proposal first) | none yet | G0b: Done (STOP) | **Flagged to the lead:** G0b took its fallback. Not started. Inputs (reported, not decided; `openspec/changes/archive/2026-12-23-g0b-acceptability/results.md`): the lead accepted Opus's memoryless labels on review (D = 1/198, 8.4 s per sentence), so Claude reads reviewed by the lead look workable as gold on short comments; reader agreement fails only on the two long technical reports (other 28: 0.919; -0313 and -0338: 0.554), where the readers' rule questions cluster (a report's methods, cited findings, descriptions of the record), so a rubric rule for technical reports could target it; G0's U2 cleared A and V but failed G0's anchor gap, so returning to it still needs a source of gold. V failed on one deterministic call (-0313), so any re-measurement needs a build fix first |

## Next
| Item | Kind | Depends on | Note |
|---|---|---|---|
| Lead-labeled reference: a priced proposal for a reference the lead labels, to serve as G1's gold | to decide (proposal first) | Unit and gold after G0b | One option for the proposal above. G0b's D (1/198) suggests a lead review of Claude reads may be enough on short comments; G0b didn't test it on long technical reports or as a blind label. If chosen: price the lead's hours (G0b review 8.4 s per sentence; G0 blind anchor about 6.7 s), say which clusters it uses (the reserved dev clusters, after G0b's anchor took 17, or a slice of the 187 holdout clusters), and say how one person can be the reference. Inputs: G0 and G0b `results.md` |
| Unit implementation (sentence splitter, if a unit with sentences is chosen) | build | a unit choice (none yet: G0 and G0b both stopped) | On hold: no unit is chosen; memoryless U2 is ruled out (G0b fallback 3). Needs an ADR: changes SiLab §4.4. Also detect reference-list fragments (citation details the splitter makes into sentences) and keep them off the proposition grid without losing them as evidence (SiLab §4.6) |
| Technical debt, model output format: decide whether label-only outputs (G0's U3 and U4) need JSON, or a line format (`<unit-id> <label>`) parsed into the schema in code; and use short local unit IDs (`s0042`) mapped back in code instead of full comment IDs | build | a unit choice | Raised by the lead on 2026-12-17 in g0-unit, kept out of G0 on purpose. A line format removes JSON syntax errors only; missing, unknown or repeated IDs and truncation still need checks. U2 keeps some structure (free-text statements). Check first what caused spike 1's invalid E1 calls (error classes only). Measure validity in the format the pipeline will use; a format change after G0's freeze needs an ADR (gate.md fallback 1). G0b: U2's only invalid call (-0313 chunk 10) is a JSON syntax error at temperature 0, repeated in every run, so constrained output or a line format would target it |
| G1 Extraction: E1 recall and precision on dev, then one holdout check | gate | Unit and gold after G0b, unit implementation | Blocked: G0 and G0b both stopped, so there is no unit and no gold yet |
| G2 Attribution: quoted spans verify at their locators | gate | G1 | Mostly deterministic |
| G3 Grouping: canonicalization on gold occurrences | gate | a unit choice (Unit and gold after G0b) | Blocked: no unit chosen (G0 and G0b stopped). Gold inputs; runs alongside G1. Merging repeated propositions belongs here only if a memoryless unit returns |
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
| G0b Acceptability | `openspec/changes/archive/2026-12-23-g0b-acceptability` | **STOP** (fallback 3, A fails, through fallback 4): memoryless U2 can't be the unit. A 706/1022 = 0.691, lower bound 0.473 (bar 0.70; other 28 comments 0.919, -0313 and -0338 0.554); V 226/230 = 98.3% (bar 99%; one deterministic invalid call); D 1/198 = 0.005 (bar 0.10, cleared). Bedrock $0.2098, 280 of 300 attempts |
