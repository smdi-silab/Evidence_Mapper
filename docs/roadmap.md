# Roadmap

**Iteration 2 goal:** answer the feasibility question one stage at a time, with a small gate per stage, ending in GO / NARROW / STOP (ADR 0029).
**Kinds:** *gate* = an OpenSpec change under the `gate` schema (the default); *build* = a change under `--schema spec-driven`.
**Rules:** see CLAUDE.md, OpenSpec workflow. Claude Code updates this file whenever it archives a change.

## Now
| Item | Kind | Change | Depends on | Status |
|---|---|---|---|---|
| Unit implementation: memoryless U2 in the pipeline (the sentence splitter and the proposition grid), chosen by G1r's GO | build | — | G1r: Done (GO); ADR 0030: Accepted | Not started. ADR 0030 (accepted 2026-12-24) records the decisions named in G1r's `gate.md` (Decision fed): memoryless U2 as the unit (amending rubric §2.3, AM-02 and occurrence counting (SiLab §4.3), with merging repeats moving to G3), "reasonable on the lead's review" as the extraction standard in place of agreement with gold, and long technical reports out of scope for now. Its proposal sets the rule that identifies a long technical report (ADR 0030, Decision 3). Also detect reference-list fragments (citation details the splitter makes into sentences) and keep them off the proposition grid without losing them as evidence (SiLab §4.6) |

## Next
| Item | Kind | Depends on | Note |
|---|---|---|---|
| Technical debt, model output format: decide whether label-only outputs (G0's U3 and U4) need JSON, or a line format (`<unit-id> <label>`) parsed into the schema in code; and use short local unit IDs (`s0042`) mapped back in code instead of full comment IDs | build | Unit implementation | Raised by the lead on 2026-12-17 in g0-unit, kept out of G0 on purpose. A line format removes JSON syntax errors only; missing, unknown or repeated IDs and truncation still need checks. U2 keeps some structure (free-text statements). Check first what caused spike 1's invalid E1 calls (error classes only). Measure validity in the format the pipeline will use; a format change after G0's freeze needs an ADR (gate.md fallback 1). G0b: U2's only invalid call (-0313 chunk 10) is a JSON syntax error at temperature 0, repeated in every run, so constrained output or a line format would target it |
| G1 Extraction, reviewed on fresh comments: the lead reviews the pipeline's extraction the way G1r did, on comments not yet seen (reserved dev clusters or holdout), since G1r ran on dev data | gate | Unit implementation | Rewritten after G1r's GO: the standard is "reasonable on the lead's review", not agreement with gold, and no lead-labeled reference is built. Short comments; long technical reports stay out of scope for now |
| G2 Attribution: quoted spans verify at their locators | gate | G1 | Mostly deterministic |
| G3 Grouping: canonicalization, including merging repeated propositions (memoryless U2 lists a proposition under every sentence that states it) | gate | ADR 0030: Accepted (G1r: GO) | Unblocked by G1r's GO. Runs alongside G1. Its proposal says what it is measured against, now that the extraction standard is the lead's review |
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
| G1r Qwen extraction, reviewed | `openspec/changes/archive/2026-12-23-g1r-qwen-review` | **GO**: the lead's D for Qwen3 32B's memoryless U2 output on dev30's 28 shorter comments is 1/181 = 0.0055 (bar 0.10, minimums met; 0 Disagree, 1 Missing; bootstrap [0.000, 0.019]); run agreement 284/340 and 314/354. No Bedrock or Claude spend. "Lead-labeled reference" dropped; G1 rewritten as the same review on fresh comments |
