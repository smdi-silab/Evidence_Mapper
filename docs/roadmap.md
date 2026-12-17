# Roadmap

**Iteration 2 goal:** answer the feasibility question one stage at a time, with a small gate per stage, ending in GO / NARROW / STOP (ADR 0029).
**Kinds:** *gate* = an OpenSpec change under the `gate` schema (the default); *build* = a change under `--schema spec-driven`.
**Rules:** see CLAUDE.md, OpenSpec workflow. Claude Code updates this file whenever it archives a change.

## Now
| Item | Kind | Change | Depends on | Status |
|---|---|---|---|---|
| G0 Unit: the finest unit (atomic, sentence-anchored atomic, sentence, passage) that readers agree on, that a person agrees with, and that Qwen3 32B outputs validly | gate | g0-unit | Spike 1 decision (ADR 0028): Done | in progress |

## Next
| Item | Kind | Depends on | Note |
|---|---|---|---|
| Unit implementation (sentence splitter, if G0 picks sentences) | build | G0 | Needs an ADR: changes SiLab §4.4 |
| Technical debt, model output format: decide whether label-only outputs (G0's U3 and U4) need JSON, or a line format (`<unit-id> <label>`) parsed into the schema in code; and use short local unit IDs (`s0042`) mapped back in code instead of full comment IDs | build | G0 | Raised by the lead on 2026-12-17 in g0-unit, kept out of G0 on purpose. A line format removes JSON syntax errors only; missing, unknown or repeated IDs and truncation still need checks. U2 keeps some structure (free-text statements). Check first what caused spike 1's invalid E1 calls (error classes only). Measure validity in the format the pipeline will use; a format change after G0's freeze needs an ADR (gate.md fallback 1) |
| G1 Extraction: E1 recall and precision on dev, then one holdout check | gate | G0, unit implementation | |
| G2 Attribution: quoted spans verify at their locators | gate | G1 | Mostly deterministic |
| G3 Grouping: canonicalization on gold occurrences | gate | G0 | Gold inputs; runs alongside G1 |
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
