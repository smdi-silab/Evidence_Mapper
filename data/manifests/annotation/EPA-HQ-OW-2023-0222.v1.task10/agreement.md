# Agreement report: EPA-HQ-OW-2023-0222.v1.task10

> **Development pilot (register task 10).** Agreement here is a check before scaling annotation (AM-03, design §7). It never counts toward the gate (MI-04, SiLab §7.8). IDs and numbers only (SP-01).

## Inputs

- **Split:** `EPA-HQ-OW-2023-0222.v1.split1` (freeze `EPA-HQ-OW-2023-0222.v1`)
- **Rubric:** v0.1, SHA-256 `bb718a26b59ee23ef6b8b87fc0b4b1a06099e30e2c631d0a65351554cb2d4b8a`
- **Issue list:** v0, SHA-256 `0375ce094b0c117f6fe2146dfb07b946b94bfaa41191168b32a3445dcd8af1dc`
- **Comments (5):** `EPA-HQ-OW-2023-0222-0589`, `EPA-HQ-OW-2023-0222-0519`, `EPA-HQ-OW-2023-0222-0362`, `EPA-HQ-OW-2023-0222-0337`, `EPA-HQ-OW-2023-0222-0378`
- **Tool:** evidence-mapper 0.1.0

## Pass 1: occurrences

Annotator A: `claude-opus` (54 occurrences); annotator B: `claude-sonnet` (45). Matching: AM-02 (design §6.1), token Jaccard ≥ 0.5 or containment ≥ 30%, one-to-one assignment maximizing total Jaccard, within each comment.

| Measure | Value | Threshold | Status |
|---|---|---|---|
| Span F1, all | 86/99 = 0.869 | ≥ 0.70 | at or above |
| Span F1, claims (matched within kind) | 62/74 = 0.838 | — | — |
| Span F1, recommendations (matched within kind) | 20/25 = 0.800 | — | — |
| Kind agreement (matched pairs) | 41/43 = 0.953 | — | — |
| Evidence status agreement (matched pairs) | 40/43 = 0.930 | — | — |
| Evidence status κ (four-way) | 0.374 (95% CI -0.172 to 0.920; n = 43) | — | — |
| Primary issue agreement (matched pairs) | 36/43 = 0.837 | — | — |

### Disagreements

With A as the reference: a *merge* is one B occurrence that is a candidate for two or more A occurrences; a *split* is one A occurrence with two or more B candidates (design §6.1).

| Type | Count | By comment |
|---|---|---|
| Only A | 11 | `EPA-HQ-OW-2023-0222-0337` 10, `EPA-HQ-OW-2023-0222-0362` 1 |
| Only B | 2 | `EPA-HQ-OW-2023-0222-0337` 2 |
| Merge | 5 | `EPA-HQ-OW-2023-0222-0337` 3, `EPA-HQ-OW-2023-0222-0519` 2 |
| Split | 2 | `EPA-HQ-OW-2023-0222-0519` 2 |

- **Only A:** `occ_264bf079c2ab7d32` (EPA-HQ-OW-2023-0222-0337), `occ_3955fdd2c2c02d11` (EPA-HQ-OW-2023-0222-0337), `occ_4332d29502413e80` (EPA-HQ-OW-2023-0222-0337), `occ_514279f8525be74a` (EPA-HQ-OW-2023-0222-0337), `occ_539a615a50fd5fa6` (EPA-HQ-OW-2023-0222-0337), `occ_5b7f68f0687992f1` (EPA-HQ-OW-2023-0222-0337), `occ_8aeb9e90731314c9` (EPA-HQ-OW-2023-0222-0337), `occ_a47e0cd6b1e42eee` (EPA-HQ-OW-2023-0222-0337), `occ_cb5040b0c4de19a3` (EPA-HQ-OW-2023-0222-0337), `occ_fe7e0b5715b17c64` (EPA-HQ-OW-2023-0222-0337), `occ_a5951443051c2a13` (EPA-HQ-OW-2023-0222-0362)
- **Only B:** `occ_1be155bf1e4cb98d` (EPA-HQ-OW-2023-0222-0337), `occ_83a4aa4eaf0259fc` (EPA-HQ-OW-2023-0222-0337)
- **Merge:** `occ_14aebd1cd6911b85` (EPA-HQ-OW-2023-0222-0337), `occ_bfe9f8218e346f0b` (EPA-HQ-OW-2023-0222-0337), `occ_f865d9f51a94551d` (EPA-HQ-OW-2023-0222-0337), `occ_02fc701869bf3564` (EPA-HQ-OW-2023-0222-0519), `occ_fc720ebeb9719049` (EPA-HQ-OW-2023-0222-0519)
- **Split:** `occ_02fc701869bf3564` (EPA-HQ-OW-2023-0222-0519), `occ_fc720ebeb9719049` (EPA-HQ-OW-2023-0222-0519)
- **Matched by containment only:** 3 of 43

## Adjudication

- Items: 102 (base 43, evidence_status 3, issue_primary 7, issue_secondary 18, keep 13, kind 2, span 16)
- Decided by: claude-code 60, default 42
- Unmatched occurrences kept: 8; dropped: 5
- Indeterminate items: 0
- Adjudicated occurrences: 51
- Adjudication file SHA-256: `2f27d62f52a18c5be5ddcb63eef1abae1618c9d8eccfd4867b9f39097224b814`

## Pass 2: groups

- Reviewed groups: 51

## Pass 3: pair labels

Pairs labeled by both: 251 (cross_issue_recommendation 74, random_cross_issue 10, within_issue 167); labeled by one only: 0. Distinct groups touched: 51.

| Measure | Value | Threshold | Status |
|---|---|---|---|
| κ, six labels | 0.639 (95% CI 0.545 to 0.732; n = 251) | ≥ 0.6 | at or above |
| κ, collapsed (conflict / compatible / other) | 0.639 (95% CI 0.540 to 0.738; n = 251) | — | — |
| Raw agreement, six labels | 207/251 = 0.825 | — | — |
| Raw agreement, collapsed | 209/251 = 0.833 | — | — |

Method: Cohen's kappa; 95% interval from the large-sample SE of Fleiss, Cohen and Everitt (1969), kappa ± 1.96·SE, clipped to [−1, 1]. Pairs share groups, so they aren't independent (AM-11): the interval is too narrow.

Confusion matrix (six labels; rows A, columns B):

| A \ B | EQUIVALENT | DIRECT_CONFLICT | PARTIAL_OR_QUALIFIED_CONFLICT | RELATED_COMPATIBLE | UNRELATED | INDETERMINATE |
|---|---|---|---|---|---|---|
| EQUIVALENT | 0 | 0 | 0 | 0 | 0 | 0 |
| DIRECT_CONFLICT | 0 | 6 | 0 | 0 | 0 | 0 |
| PARTIAL_OR_QUALIFIED_CONFLICT | 0 | 0 | 0 | 0 | 0 | 0 |
| RELATED_COMPATIBLE | 0 | 0 | 0 | 146 | 8 | 3 |
| UNRELATED | 0 | 0 | 0 | 19 | 53 | 1 |
| INDETERMINATE | 0 | 0 | 0 | 12 | 1 | 2 |

## Timing (assumption A-05)

From Label Studio's `lead_time` (seconds with the task open; may include idle time). Page-equivalent: 2,900 characters of page text, headers excluded.

| Annotator | Pass | Tasks | Minutes | Page-equivalents | Minutes per page | Minutes per task | Edited after submission | No lead time |
|---|---|---|---|---|---|---|---|---|
| `claude-opus` | 1 | 5 | none recorded | 3.26 | undefined | undefined | 0 | 5 |
| `claude-opus` | 3 | 251 | none recorded | 38.26 | undefined | undefined | 0 | 251 |
| `claude-sonnet` | 1 | 5 | none recorded | 3.26 | undefined | undefined | 0 | 5 |
| `claude-sonnet` | 3 | 251 | none recorded | 38.26 | undefined | undefined | 0 | 251 |
