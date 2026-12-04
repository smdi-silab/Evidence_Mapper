# Agreement report: EPA-HQ-OW-2023-0222.v1.task10c

> **Development pilot (register task 10).** Agreement here is a check before scaling annotation (AM-03, design §7). It never counts toward the gate (MI-04, SiLab §7.8). IDs and numbers only (SP-01).

## Inputs

- **Split:** `EPA-HQ-OW-2023-0222.v1.split1` (freeze `EPA-HQ-OW-2023-0222.v1`)
- **Rubric:** v0.3, SHA-256 `5350c266abb5106a026a3bc53ad5f8a1881b2d85ea234c78104e67bf0827e9d9`
- **Issue list:** v0.2, SHA-256 `a6ddf5f32ec0cd63d903b80b455456260d531bc89f7445db713305f75113fe5a`
- **Comments (5):** `EPA-HQ-OW-2023-0222-0714`, `EPA-HQ-OW-2023-0222-0610`, `EPA-HQ-OW-2023-0222-0644`, `EPA-HQ-OW-2023-0222-0659`, `EPA-HQ-OW-2023-0222-0511`
- **Tool:** evidence-mapper 0.1.0

## Pass 1: occurrences

Annotator A: `claude-opus` (37 occurrences); annotator B: `claude-sonnet` (38). Matching: AM-02 (design §6.1), token Jaccard ≥ 0.5 or containment ≥ 30%, one-to-one assignment maximizing total Jaccard, within each comment.

| Measure | Value | Threshold | Status |
|---|---|---|---|
| Span F1, all | 72/75 = 0.960 | ≥ 0.70 | at or above |
| Span F1, claims (matched within kind) | 44/45 = 0.978 | — | — |
| Span F1, recommendations (matched within kind) | 28/30 = 0.933 | — | — |
| Kind agreement (matched pairs) | 36/36 = 1.000 | — | — |
| Evidence status agreement (matched pairs) | 36/36 = 1.000 | — | — |
| Evidence status κ (four-way) | undefined (n = 36; one category only or no items) | — | — |
| Primary issue agreement (matched pairs) | 29/36 = 0.806 | — | — |

### Disagreements

With A as the reference: a *merge* is one B occurrence that is a candidate for two or more A occurrences; a *split* is one A occurrence with two or more B candidates (design §6.1).

| Type | Count | By comment |
|---|---|---|
| Only A | 1 | `EPA-HQ-OW-2023-0222-0714` 1 |
| Only B | 2 | `EPA-HQ-OW-2023-0222-0610` 1, `EPA-HQ-OW-2023-0222-0714` 1 |
| Merge | 0 | — |
| Split | 0 | — |

- **Only A:** `occ_6730c605ab9c59a6` (EPA-HQ-OW-2023-0222-0714)
- **Only B:** `occ_ac3bbc907cce4a1b` (EPA-HQ-OW-2023-0222-0610), `occ_4b0366cc97bae0ad` (EPA-HQ-OW-2023-0222-0714)
- **Matched by containment only:** 0 of 36

## Adjudication

- Items: 55 (base 36, issue_primary 7, issue_secondary 6, keep 3, span 3)
- Decided by: claude-code 19, default 36
- Unmatched occurrences kept: 1; dropped: 2
- Indeterminate items: 0
- Adjudicated occurrences: 37
- Adjudication file SHA-256: `beb6023adb992fc315b4266a4af0fd1004c74ec6f34b4a0f2445d1a9f326a0b5`

## Pass 2: groups

- Reviewed groups: 37

## Pass 3: pair labels

Pairs labeled by both: 143 (cross_issue_recommendation 83, random_cross_issue 10, within_issue 50); labeled by one only: 0. Distinct groups touched: 37.

| Measure | Value | Threshold | Status |
|---|---|---|---|
| κ, six labels | 0.802 (95% CI 0.716 to 0.888; n = 143) | ≥ 0.6 | at or above |
| κ, collapsed (conflict / compatible / other) | 0.767 (95% CI 0.668 to 0.866; n = 143) | — | — |
| Raw agreement, six labels | 125/143 = 0.874 | — | — |
| Raw agreement, collapsed | 125/143 = 0.874 | — | — |

Method: Cohen's kappa; 95% interval from the large-sample SE of Fleiss, Cohen and Everitt (1969), kappa ± 1.96·SE, clipped to [−1, 1]. Pairs share groups, so they aren't independent (AM-11): the interval is too narrow.

Confusion matrix (six labels; rows A, columns B):

| A \ B | EQUIVALENT | DIRECT_CONFLICT | PARTIAL_OR_QUALIFIED_CONFLICT | RELATED_COMPATIBLE | UNRELATED | INDETERMINATE |
|---|---|---|---|---|---|---|
| EQUIVALENT | 0 | 0 | 0 | 0 | 0 | 0 |
| DIRECT_CONFLICT | 0 | 9 | 0 | 0 | 0 | 0 |
| PARTIAL_OR_QUALIFIED_CONFLICT | 0 | 0 | 0 | 0 | 0 | 0 |
| RELATED_COMPATIBLE | 0 | 3 | 0 | 40 | 13 | 0 |
| UNRELATED | 0 | 0 | 0 | 2 | 62 | 0 |
| INDETERMINATE | 0 | 0 | 0 | 0 | 0 | 14 |

## Timing (assumption A-05)

From Label Studio's `lead_time` (seconds with the task open; may include idle time). Page-equivalent: 2,900 characters of page text, headers excluded.

| Annotator | Pass | Tasks | Minutes | Page-equivalents | Minutes per page | Minutes per task | Edited after submission | No lead time |
|---|---|---|---|---|---|---|---|---|
| `claude-opus` | 1 | 5 | none recorded | 1.47 | undefined | undefined | 0 | 5 |
| `claude-opus` | 3 | 143 | none recorded | 18.32 | undefined | undefined | 0 | 143 |
| `claude-sonnet` | 1 | 5 | none recorded | 1.47 | undefined | undefined | 0 | 5 |
| `claude-sonnet` | 3 | 143 | none recorded | 18.32 | undefined | undefined | 0 | 143 |
