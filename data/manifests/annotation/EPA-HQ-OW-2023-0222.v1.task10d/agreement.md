# Agreement report: EPA-HQ-OW-2023-0222.v1.task10d

> **Development pilot (register task 10).** Agreement here is a check before scaling annotation (AM-03, design §7). It never counts toward the gate (MI-04, SiLab §7.8). IDs and numbers only (SP-01).

## Inputs

- **Split:** `EPA-HQ-OW-2023-0222.v1.split1` (freeze `EPA-HQ-OW-2023-0222.v1`)
- **Rubric:** v0.4, SHA-256 `3e7fb9346725b20f520c1ff5c37a67a561fba18b741f4f31cc302de801f767f9`
- **Issue list:** v0.3, SHA-256 `a1415640669fd93410e1274191a19a742e0dc19f8955b7941c2fd7b4961836dc`
- **Comments (8):** `EPA-HQ-OW-2023-0222-0614`, `EPA-HQ-OW-2023-0222-0638`, `EPA-HQ-OW-2023-0222-0685`, `EPA-HQ-OW-2023-0222-0441`, `EPA-HQ-OW-2023-0222-0591`, `EPA-HQ-OW-2023-0222-0663`, `EPA-HQ-OW-2023-0222-0467`, `EPA-HQ-OW-2023-0222-0364`
- **Tool:** evidence-mapper 0.1.0

## Pass 1: occurrences

Annotator A: `claude-opus` (31 occurrences); annotator B: `claude-sonnet` (27). Matching: AM-02 (design §6.1), token Jaccard ≥ 0.5 or containment ≥ 30%, one-to-one assignment maximizing total Jaccard, within each comment.

| Measure | Value | Threshold | Status |
|---|---|---|---|
| Span F1, all | 54/58 = 0.931 | ≥ 0.70 | at or above |
| Span F1, claims (matched within kind) | 34/36 = 0.944 | — | — |
| Span F1, recommendations (matched within kind) | 20/22 = 0.909 | — | — |
| Kind agreement (matched pairs) | 27/27 = 1.000 | — | — |
| Evidence status agreement (matched pairs) | 26/27 = 0.963 | — | — |
| Evidence status κ (four-way) | 0.649 (95% CI 0.018 to 1.000; n = 27) | — | — |
| Primary issue agreement (matched pairs) | 24/27 = 0.889 | — | — |

### Disagreements

With A as the reference: a *merge* is one B occurrence that is a candidate for two or more A occurrences; a *split* is one A occurrence with two or more B candidates (design §6.1).

| Type | Count | By comment |
|---|---|---|
| Only A | 4 | `EPA-HQ-OW-2023-0222-0364` 1, `EPA-HQ-OW-2023-0222-0441` 1, `EPA-HQ-OW-2023-0222-0685` 2 |
| Only B | 0 | — |
| Merge | 0 | — |
| Split | 0 | — |

- **Only A:** `occ_4bf18ce6018a28c0` (EPA-HQ-OW-2023-0222-0364), `occ_8ec9e2d7378d456e` (EPA-HQ-OW-2023-0222-0441), `occ_2ecad552b784a200` (EPA-HQ-OW-2023-0222-0685), `occ_77f10238727b2bf6` (EPA-HQ-OW-2023-0222-0685)
- **Matched by containment only:** 1 of 27

## Adjudication

- Items: 43 (base 27, evidence_status 1, issue_primary 3, issue_secondary 1, keep 4, span 7)
- Decided by: claude-code 16, default 27
- Unmatched occurrences kept: 3; dropped: 1
- Indeterminate items: 0
- Adjudicated occurrences: 30
- Adjudication file SHA-256: `9a3e5db8afea32679d87840542f6a0d7f89c57e0c3517430f6afaad2955e1173`

## Pass 2: groups

- Reviewed groups: 29

## Pass 3: pair labels

Pairs labeled by both: 103 (cross_issue_recommendation 41, random_cross_issue 10, within_issue 52); labeled by one only: 0. Distinct groups touched: 29.

| Measure | Value | Threshold | Status |
|---|---|---|---|
| κ, six labels | 0.831 (95% CI 0.727 to 0.935; n = 103) | ≥ 0.6 | at or above |
| κ, collapsed (conflict / compatible / other) | 0.863 (95% CI 0.765 to 0.961; n = 103) | — | — |
| Raw agreement, six labels | 94/103 = 0.913 | — | — |
| Raw agreement, collapsed | 96/103 = 0.932 | — | — |

Method: Cohen's kappa; 95% interval from the large-sample SE of Fleiss, Cohen and Everitt (1969), kappa ± 1.96·SE, clipped to [−1, 1]. Pairs share groups, so they aren't independent (AM-11): the interval is too narrow.

Confusion matrix (six labels; rows A, columns B):

| A \ B | EQUIVALENT | DIRECT_CONFLICT | PARTIAL_OR_QUALIFIED_CONFLICT | RELATED_COMPATIBLE | UNRELATED | INDETERMINATE |
|---|---|---|---|---|---|---|
| EQUIVALENT | 1 | 0 | 0 | 0 | 0 | 0 |
| DIRECT_CONFLICT | 0 | 0 | 0 | 0 | 0 | 0 |
| PARTIAL_OR_QUALIFIED_CONFLICT | 0 | 0 | 0 | 0 | 0 | 0 |
| RELATED_COMPATIBLE | 2 | 0 | 0 | 50 | 4 | 0 |
| UNRELATED | 0 | 0 | 0 | 3 | 43 | 0 |
| INDETERMINATE | 0 | 0 | 0 | 0 | 0 | 0 |

## Timing (assumption A-05)

From Label Studio's `lead_time` (seconds with the task open; may include idle time). Page-equivalent: 2,900 characters of page text, headers excluded.

| Annotator | Pass | Tasks | Minutes | Page-equivalents | Minutes per page | Minutes per task | Edited after submission | No lead time |
|---|---|---|---|---|---|---|---|---|
| `claude-opus` | 1 | 8 | none recorded | 0.94 | undefined | undefined | 0 | 8 |
| `claude-opus` | 3 | 103 | none recorded | 13.52 | undefined | undefined | 0 | 103 |
| `claude-sonnet` | 1 | 8 | none recorded | 0.94 | undefined | undefined | 0 | 8 |
| `claude-sonnet` | 3 | 103 | none recorded | 13.52 | undefined | undefined | 0 | 103 |
