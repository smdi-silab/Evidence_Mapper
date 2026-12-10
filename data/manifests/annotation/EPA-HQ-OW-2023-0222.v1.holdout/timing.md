# Holdout annotation timing: EPA-HQ-OW-2023-0222.v1.holdout

Spec 006 FR-16; experiment design v1 §4. Hours are as the annotator logged them. Counts are by kind only; this report holds no comment text and no labels. Claude (chat) re-projects the stopping points from it; it gives no projected hours itself.

- **Rubric:** v1.1, SHA-256 `252d1db722e30deefacd32a54d62d6b60ba53bbf5612622f681c7241e2ea5615`
- **Issue list:** v1, SHA-256 `1b62d885c5d6fd66b2c75eb911b04fa930ca9ef6b4b7d74271d9ee9e9cdb13b1`
- **Built:** 20 clusters in 2 batches
- **Stop:** adopted (20 clusters), recorded 2026-12-10T23:42:53+00:00

## Pass 1 by batch

| Batch | Orders | Hours | Page-equivalents | Claims | Recommendations | Min / page-eq. | Min / occurrence | Label Studio time open (h) |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 1–10 | 0.03 | 12.58 | 42 | 23 | 0.12 | 0.02 | 0.00 (0 tasks) |
| 2 | 11–20 | 0.03 | 34.87 | 211 | 72 | 0.04 | 0.01 | 0.00 (0 tasks) |
| **All logged** | | 0.05 | 47.45 | 253 | 95 | 0.06 | 0.01 | |

Minutes per page-equivalent = hours × 60 ÷ page-equivalents; minutes per occurrence = hours × 60 ÷ (claims + recommendations).

## Still to annotate (estimate)

Page-equivalents for clusters not yet built are **estimates** from freeze and split metadata (design v1 §4: body characters ÷ 2,900 plus attachment pages with text, limited to the DS-03 sections). On the clusters built so far the estimate is 48.43 against 47.45 measured from the task text (102%).

| Stop | Clusters | Still to build | Estimated page-equivalents |
|---|---:|---:|---:|
| floor | 30 | 10 | 3.30 |
| target | 75 | 55 | 38.86 |
| ceiling | 100 | 80 | 44.10 |
