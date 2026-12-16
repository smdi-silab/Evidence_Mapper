# ADR 0028: Spike 1 decision: NARROW, re-tested one stage at a time

- **Status:** Accepted (lead, 2026-12-16)
- **Date:** 2026-12-16
- **Register:** D-07 (new); closes spec 009 T12. Related: ADR 0002 (spike first), ADR 0025 (holdout stopped at 20), ADR 0027 (step 9 judgments and report), ADR 0029 (OpenSpec and per-stage gates).

## Context
The gate report (`docs/gate-report.md`, figures from `data/manifests/gate/scorecard.v1.json`) scored variant C run 1 on the 20 adopted holdout comments. Three rows FAIL: even the upper end of their adjusted 95% interval is below target.
- Occurrence extraction recall: 114/348 = 32.8% (upper bound 43.2%, target 90%). It is below target in all three C runs: 32.8%, 39.4% and 36.5%.
- Source attribution correctness: 178/208 (upper bound 93.6%, target 98%).
- Canonical equivalence precision: 3/5 (upper bound 93.0%, target 95%).

By experiment design §8.3, any one of these FAILS gives the rule outcome **STOP / REFRAME**. The rules were agreed in advance on 2026-12-01 to decide the outcome. §8.3's NARROW needs extraction, canonicalization, attribution and retrieval to MEET, and none of them did.

No row was gate-counting, because the holdout stopped at 20 comments (ADR 0025). Only a FAILS could decide the outcome.

Claude Code's recommendation (report §9) was to STOP the current configuration and REFRAME into an extraction-first follow-up.

The failure sits upstream. 51 of the 74 relevant group pairs in the pass 3 pool had an end that E1 never extracted. The non-model baseline found 294/348 = 84.5% of reference occurrences as candidate sentences.

## Decision
1. **The lead decides NARROW.** This departs from the §8.3 rule outcome (STOP / REFRAME), and this ADR records the departure.
2. **Reason:** the measured failure is in a stage, not in the whole idea. Extraction fails, and every later stage inherits it. Canonicalization, retrieval and relationships were never measured on complete inputs. So the spike does not show that the approach as a whole is infeasible. It shows that extraction, as configured, is not good enough.
3. **What NARROW means here:**
   - No web application.
   - No conflict edges, for now.
   - The work continues as iteration 2: per-stage gates (ADR 0029), in the order of `docs/roadmap.md`, starting with G0 (unit).
   - The product scope, including whether §8.3's issue and recommendation mapper is the target, is decided later, from G6.
4. **The current configuration is not carried forward as is** (frozen `step5`, variant C). Each stage is re-measured under its own gate.

## Consequences
- **§8.3's NARROW and this NARROW are different things.** This decision is not the §8.3 NARROW: the rows §8.3 needs for NARROW did not MEET. The gate report states the rule outcome and the lead's decision side by side, so a reader sees both.
- **The departure from a pre-agreed rule is on record.** It is in this ADR and in `docs/contamination-log.md` (protocol deviations, 2026-12-16). The gate report's Appendix D is a copy of the log as it stood when the report was drafted, so the new entry is only in the live log.
- **Iteration 2's gates pre-register their own thresholds, stop criteria and fallbacks** (ADR 0029). The next decision rests on those gates, not on this spike's §8.3.
- **G0 can start:** its roadmap dependency, "Spike 1 decision (ADR 0028)", is met.
- **Spec 009 is closed** and archived with the other spike specs.

## Alternatives considered
- **STOP / REFRAME, as the rule gives and as Claude Code recommended.** The reframe it describes (extraction first, relationships only after extraction meets its target) is close to iteration 2's order. The lead chose NARROW for the reason in Decision item 2.
- **STOP.** Rejected: the failure has identifiable causes in one stage (report §9).
- **GO.** Not supported: three rows FAIL.
