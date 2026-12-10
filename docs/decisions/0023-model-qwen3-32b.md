# ADR 0023: Qwen3 32B is the spike's open-weight model, chosen on dev by rule R1

- **Status:** Accepted
- **Date:** 2026-12-10
- **Register:** MI-01; related to D-01, D-05, MI-02, MI-05, MI-06; ADRs 0003, 0005, 0012, 0022; spec 007 (FR-6, FR-13, FR-15, FR-16)

## Context
MI-01 asked which open-weight model the spike uses. Spec 007 set the process. The lead approved a shortlist of three Apache-2.0 models of different sizes, each with published weights (D-01): gpt-oss-20b, Qwen3 32B and gpt-oss-120b (`data/manifests/runs/shortlist.v1.json`, 2026-12-08). The lead kept Qwen3 32B after considering its origin (Alibaba) the same day. Plan 007 fixed rule R1 before any scored run:
- E1 v1 runs on all 30 dev30 comments for each model.
- A model is eligible with schema validity of at least 99% and at least 95% of spans verified exactly.
- The cheapest eligible model is the incumbent. A more expensive model replaces it only if it beats the incumbent's extraction recall by the R0 margin.
- If no model is eligible, the model with the highest schema validity is chosen and the record says "eligibility not met".

From 2026-12-08, while annotating the holdout, the lead approves process only and doesn't see dev scores (ADR 0022 item 9). So Claude Code applied the rule, and this ADR states the outcome without the scores behind it.

## Decision
**Qwen3 32B** (`qwen.qwen3-32b-v1:0`, on-demand Bedrock, us-east-1) is the spike's model for variants B and C.

- **How it was chosen:** R1 ran on 2026-12-09 (runs `run-20261209T202431Z-e1-*-e1-v1`; selection `sel-004-r1`). No candidate met eligibility. By the rule, the model with the highest schema validity was chosen. The choice is recorded as **not data-driven** (outcome `eligibility_not_met`).
- **E1 revisions didn't change the outcome:** E1 v2 and v3 were run on Qwen3 32B under R2, and neither was kept (`sel-005-r2`, `sel-006-r2`). E1 v1 stands.
- **Frozen:** the lead approved the model with the step 5 freeze, `data/manifests/runs/frozen-step5.json` (T26, commit 480aa01). It is fixed there with every prompt, setting and cap, and step 7 refuses a configuration that differs (FR-15, AC-11). The fixed run settings are:

  | Setting | Value |
  |---|---|
  | Temperature | 0 |
  | Reasoning effort | `low` (a fixed, recorded parameter, R8) |
  | Seed | `unsupported` (Bedrock takes none for this model) |
  | Max output tokens (R8a) | E1 8,000, W 2,048, Q 1,024, P1 1,024, P2 1,024 |

- **Pilot check:** the FR-16 pilot check ran this configuration once on the 23 task 10 comments (`pilot-step5.json`). It is reported and changes nothing.

## Consequences
- **Eligibility floors not met.** The frozen configuration doesn't meet R1's eligibility floors on dev. The gate report must say so, and must say that the model choice wasn't data-driven. Schema-invalid E1 chunks give no occurrences (MI-02), so extraction recall carries that loss. The holdout measures it; step 7 must not compensate by changing the configuration.
- **Output limit.** Qwen3 32B's 8,000-token output limit is the lowest of the three. Dense chunks can be truncated. A truncated answer is retried, then counted as a failed call, never answered by raising the cap (R8a).
- **Context.** Its 32K context is the native length. It is enough for E1's 6,000-character chunks and single pair calls, but it bounds any later design that sends more text in one call.
- **Seeds.** No seed is available, so run-to-run stability rests on temperature 0 and MI-07's three repeat runs on the holdout.
- **Local hosting (D-01, MI-05).** The same weights are published under Apache 2.0, so the model can run locally without code changes (ADR 0005). *Assumption, not measured:* a 32B dense model needs a GPU of roughly 24 GB or more for 4-bit quantized inference, and more at higher precision. MI-05, which gives the local hardware, is still open, and MI-06's parity run must use the same weights and precision.
- **Origin.** The provider is Alibaba. The lead accepted this for the spike (2026-12-08). A federal deployment after the gate may revisit it. Swapping the model then means a new selection and a new freeze, not an edit to this one.
- **Comparison.** Model size on variant C is still measured on the holdout as ablation 4 (plan 007, Alternatives considered). That ablation reports, and doesn't re-choose.

## Alternatives considered
- **gpt-oss-20b, the cheapest candidate.** R1's incumbent rule would have kept it if it had been eligible. It wasn't, and the rule's fallback (highest schema validity) chose Qwen3 32B.
- **gpt-oss-120b, the largest candidate.** Also not eligible, and higher in measured cost than Qwen3 32B on the R1 pass.
- **Changing the rule after seeing that no model was eligible.** For example, relaxing the floors or choosing on recall. That would be a protocol deviation (FR-13), so the written fallback was applied.
