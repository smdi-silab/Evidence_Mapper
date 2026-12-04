# Agreement report: EPA-HQ-OW-2023-0222.v1.task10b

> **Development pilot (register task 10).** Agreement here is a check before scaling annotation (AM-03, design §7). It never counts toward the gate (MI-04, SiLab §7.8). IDs and numbers only (SP-01).

## Inputs

- **Split:** `EPA-HQ-OW-2023-0222.v1.split1` (freeze `EPA-HQ-OW-2023-0222.v1`)
- **Rubric:** v0.2, SHA-256 `af67a09edd1be1acace4555996828a6957c0c8868eb8d2d22936d555c1158c9a`
- **Issue list:** v0.1, SHA-256 `a9ce188854f3435d7b4d040b81e74aa012f943c2dc9208246ed1a250a610bf29`
- **Comments (5):** `EPA-HQ-OW-2023-0222-0341`, `EPA-HQ-OW-2023-0222-0284`, `EPA-HQ-OW-2023-0222-0689`, `EPA-HQ-OW-2023-0222-0606`, `EPA-HQ-OW-2023-0222-0625`
- **Tool:** evidence-mapper 0.1.0

## Pass 1: occurrences

Annotator A: `claude-opus` (30 occurrences); annotator B: `claude-sonnet` (27). Matching: AM-02 (design §6.1), token Jaccard ≥ 0.5 or containment ≥ 30%, one-to-one assignment maximizing total Jaccard, within each comment.

| Measure | Value | Threshold | Status |
|---|---|---|---|
| Span F1, all | 52/57 = 0.912 | ≥ 0.70 | at or above |
| Span F1, claims (matched within kind) | 32/35 = 0.914 | — | — |
| Span F1, recommendations (matched within kind) | 20/22 = 0.909 | — | — |
| Kind agreement (matched pairs) | 26/26 = 1.000 | — | — |
| Evidence status agreement (matched pairs) | 26/26 = 1.000 | — | — |
| Evidence status κ (four-way) | undefined (n = 26; one category only or no items) | — | — |
| Primary issue agreement (matched pairs) | 23/26 = 0.885 | — | — |

### Disagreements

With A as the reference: a *merge* is one B occurrence that is a candidate for two or more A occurrences; a *split* is one A occurrence with two or more B candidates (design §6.1).

| Type | Count | By comment |
|---|---|---|
| Only A | 4 | `EPA-HQ-OW-2023-0222-0284` 2, `EPA-HQ-OW-2023-0222-0341` 2 |
| Only B | 1 | `EPA-HQ-OW-2023-0222-0606` 1 |
| Merge | 0 | — |
| Split | 1 | `EPA-HQ-OW-2023-0222-0606` 1 |

- **Only A:** `occ_b7fa55b8f57a971d` (EPA-HQ-OW-2023-0222-0284), `occ_d85f1f11c9390c80` (EPA-HQ-OW-2023-0222-0284), `occ_24a42f0fb7089ee4` (EPA-HQ-OW-2023-0222-0341), `occ_a3727181e88688a1` (EPA-HQ-OW-2023-0222-0341)
- **Only B:** `occ_ff964f137f69f5d7` (EPA-HQ-OW-2023-0222-0606)
- **Split:** `occ_091304b434423a97` (EPA-HQ-OW-2023-0222-0606)
- **Matched by containment only:** 1 of 26

## Adjudication

- Items: 50 (base 26, issue_primary 3, issue_secondary 8, keep 5, span 8)
- Decided by: claude-code 24, default 26
- Unmatched occurrences kept: 0; dropped: 5
- Indeterminate items: 0
- Adjudicated occurrences: 26
- Adjudication file SHA-256: `fddefc2dc6f8b6ed84635a8b7d66fd84f3bc012dfb5c243a3e8189d02290a04a`

## Pass 2: groups

- Reviewed groups: 19

## Pass 3: pair labels

Pairs labeled by both: 38 (cross_issue_recommendation 18, random_cross_issue 10, within_issue 10); labeled by one only: 0. Distinct groups touched: 19.

| Measure | Value | Threshold | Status |
|---|---|---|---|
| κ, six labels | 0.598 (95% CI 0.363 to 0.833; n = 38) | ≥ 0.6 | check only |
| κ, collapsed (conflict / compatible / other) | 0.597 (95% CI 0.362 to 0.833; n = 38) | — | — |
| Raw agreement, six labels | 30/38 = 0.789 | — | — |
| Raw agreement, collapsed | 30/38 = 0.789 | — | — |

Method: Cohen's kappa; 95% interval from the large-sample SE of Fleiss, Cohen and Everitt (1969), kappa ± 1.96·SE, clipped to [−1, 1]. Pairs share groups, so they aren't independent (AM-11): the interval is too narrow.

With 38 pairs (fewer than 50), κ is a **check, not a verdict** (design §7): read the disagreements.

Confusion matrix (six labels; rows A, columns B):

| A \ B | EQUIVALENT | DIRECT_CONFLICT | PARTIAL_OR_QUALIFIED_CONFLICT | RELATED_COMPATIBLE | UNRELATED | INDETERMINATE |
|---|---|---|---|---|---|---|
| EQUIVALENT | 0 | 0 | 0 | 0 | 0 | 0 |
| DIRECT_CONFLICT | 0 | 0 | 0 | 0 | 0 | 0 |
| PARTIAL_OR_QUALIFIED_CONFLICT | 0 | 0 | 1 | 0 | 0 | 0 |
| RELATED_COMPATIBLE | 0 | 1 | 0 | 10 | 6 | 0 |
| UNRELATED | 0 | 0 | 0 | 1 | 19 | 0 |
| INDETERMINATE | 0 | 0 | 0 | 0 | 0 | 0 |

## Timing (assumption A-05)

From Label Studio's `lead_time` (seconds with the task open; may include idle time). Page-equivalent: 2,900 characters of page text, headers excluded.

| Annotator | Pass | Tasks | Minutes | Page-equivalents | Minutes per page | Minutes per task | Edited after submission | No lead time |
|---|---|---|---|---|---|---|---|---|
| `claude-opus` | 1 | 5 | none recorded | 2.00 | undefined | undefined | 0 | 5 |
| `claude-opus` | 3 | 38 | none recorded | 8.16 | undefined | undefined | 0 | 38 |
| `claude-sonnet` | 1 | 5 | none recorded | 2.00 | undefined | undefined | 0 | 5 |
| `claude-sonnet` | 3 | 38 | none recorded | 8.16 | undefined | undefined | 0 | 38 |
