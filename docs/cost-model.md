# Cost model: cost per reviewing office per day (draft v0.1, input to AM-12)

**Status:** estimate, not a gate metric. Written 2026-12-08, before any measured Bedrock tokens exist (spec 007 phase 2 not yet run). Uses only volumes, token assumptions and prices: no dev scores or model output. When the smoke test and R1 give measured tokens per call, the assumptions marked **A** below are replaced and the tables are rerun (script: [`docs/cost_model.py`](cost_model.py), standard library only: `python3 docs/cost_model.py`).

Labels: **M** = measured (source given); **D** = derived from measured figures; **A** = assumption.

## 1. Definitions (the lead, 2026-12-08)

- **User = one reviewing office** handling one docket. Cost per user per day = docket processing cost ÷ review-window working days. Per reviewer-day is also shown (÷ team size), for reference only.
- **Processing is per docket.** Each docket is processed once (plus retries and partial reruns, below); its cost is spread over the office's review window.
- **No model call per query.** Reviewing (SiLab F8: search, filter, export) reads stored results, so interactive model cost is $0. App hosting (database, API) is excluded.
- **Docket sizes** in distinct submissions after campaign and near-duplicate collapse (the unit is the cluster representative, design §2.2): 300 and 1,000 (D-03's range) and a **large rule at 5,000**.

## 2. Prices (checked 2026-12-08)

Bedrock on-demand, Standard tier, us-east-1, USD per 1M tokens. **Source: the AWS Price List** (`pricing.us-east-1.amazonaws.com/.../AmazonBedrock/current/us-east-1/index.json`, published 2026-12-04, effective 2026-12-01). The Bedrock pricing web page lists Standard-tier rows for these models only for Asia Pacific (Sydney), at about 3% more ($0.0721 / $0.3090 for gpt-oss-20b), so the page alone doesn't confirm us-east-1. The price list does.

| Model | Input | Output | Flex / Batch (50% off) | Priority (+75%) |
|---|---:|---:|---:|---:|
| gpt-oss-20b | $0.07 | $0.30 | $0.035 / $0.15 | $0.1225 / $0.525 |
| Qwen3 32B | $0.15 | $0.60 | listed | listed |
| gpt-oss-120b | $0.15 | $0.60 | $0.075 / $0.30 | $0.2625 / $1.05 |

- **Reasoning tokens bill as output.** Neither the page nor the price list says so explicitly for these models; it is how Converse reports them (reasoning is counted in `outputTokens`). Every output assumption below **includes reasoning** at effort `low`.
- No prompt-caching price is listed for these three models, so no cache discount is assumed.
- Qwen3 32B and gpt-oss-120b have identical prices, so on Bedrock they differ in cost only through their token counts (for example, how long each one reasons), which are not measured yet.

EC2 on-demand, Linux, shared tenancy, us-east-1 (**AWS Price List**, effective 2026-12-01, read 2026-12-08; the Vantage mirror agrees): g6e.xlarge (1× L40S 48 GB) $1.861/h; g6e.2xlarge $2.242/h; g6e.12xlarge (4× L40S) $10.493/h; g5.xlarge (1× A10G 24 GB) $1.006/h; p5.4xlarge (1× H100 80 GB) $6.88/h.

## 3. Volumes and token assumptions

| Input | Low | Central | High | Basis |
|---|---:|---:|---:|---|
| Characters per comment | | 3,281 | | **M**: dev30 `tasks.json`, 98,437 characters ÷ 30 (design §4 gives 97,276 annotated characters) |
| Characters per token | | 4 | | **A** |
| E1 chunks per comment | 1.5 | 1.93 | 2.5 | Central **M**: dev30 has 58 segments, none over 6,000 characters, so ≈ 58 chunks ÷ 30. Low **A**. High **D**: whole docket (443 bodies + 643 attachment pages with text) ÷ 434 distinct, ignoring the DS-03 section limit |
| E1 prompt tokens per call (besides the chunk) | | 3,000 | | **A**, implied by plan 007's R1 allocation (0.2 M input over ≈ 58 calls) |
| Occurrences per comment | 8.1 | 12.1 | 18.0 | Central **M** dev30: 362 ÷ 30 (Claude annotations, development only). Low **D**: design §4's low holdout projection, 810 ÷ 100. High **A**: the model over-extracts by 1.5× |
| E1 output tokens per occurrence | | 414 | | **A**: plan 007, 0.15 M ÷ 362 |
| Q (pairwise equivalence): candidates per occurrence M | 5 | 10 | 20 | **A**: R6's choice range; default 10 |
| Q tokens per call, in / out | | 1,667 / 150 | | In **A**: plan 007, 3 M ÷ 1,800 calls. Out **A** |
| P2 (pair labelling): retrieval K | 10 | 20 | 50 | **A**: R7's default is 20; the pool uses 50 |
| Groups per occurrence | | 0.964 | | **M** dev30: 349 ÷ 362 |
| P2 tokens per call, in / out | | 2,000 / 250 | | **A** |
| Pair dedup (a pair found from both ends is called once) | 0.5 | 0.5 | 1.0 | **A**. High = plan 007's "n × M" and "n × K" taken literally |
| Overhead: schema retries and reruns | ×1.05 | ×1.35 | ×2.5 | **A**. Central: 10% retries + 25% partial reprocessing. High: 25% retries + one full rerun |
| Review window (working days) | 30 | 20 | 10 | **A** |
| Reviewers per office | 8 | 4 | 2 | **A**, for the per-reviewer column only |

Calls per comment: Q = occurrences × M × dedup; P2 = occurrences × 0.964 × K × dedup. Variant B (W) and embeddings are excluded: W is a comparison arm, not the production path, and embeddings run locally (MI-03).

**The cases stack.** "High" sets every input to its high value at once, so it is an upper bound rather than a likely outcome. The same goes for "low".

## 4. Results: Bedrock on demand

Per comment (before overhead): low 61 calls, 117 k input and 16 k output tokens; central 179 calls, 341 k and 43 k; high 1,230 calls, 2.34 M and 278 k.

**Cost per 1,000 comments, by stage (overhead included)**

| Case | Model | E1 | Q | P2 | Total |
|---|---|---:|---:|---:|---:|
| Low | gpt-oss-20b | $1.45 | $3.44 | $8.81 | **$13.70** |
| Low | Qwen3 32B or gpt-oss-120b | $2.95 | $7.23 | $18.45 | **$28.63** |
| Central | gpt-oss-20b | $2.65 | $13.21 | $33.86 | **$49.72** |
| Central | Qwen3 32B or gpt-oss-120b | $5.40 | $27.77 | $70.87 | **$104.04** |
| High | gpt-oss-20b | $7.05 | $145.52 | $466.38 | **$618.94** |
| High | Qwen3 32B or gpt-oss-120b | $14.30 | $306.04 | $976.14 | **$1,296.48** |

**Cost per office per day** (docket cost ÷ window; per reviewer-day in brackets)

| Docket | Case | gpt-oss-20b | Qwen3 32B | gpt-oss-120b |
|---|---|---:|---:|---:|
| 300 | Low | $0.14 ($0.02) | $0.29 ($0.04) | $0.29 ($0.04) |
| 300 | Central | $0.75 ($0.19) | $1.56 ($0.39) | $1.56 ($0.39) |
| 300 | High | $18.57 ($9.28) | $38.89 ($19.45) | $38.89 ($19.45) |
| 1,000 | Low | $0.46 ($0.06) | $0.95 ($0.12) | $0.95 ($0.12) |
| 1,000 | Central | $2.49 ($0.62) | $5.20 ($1.30) | $5.20 ($1.30) |
| 1,000 | High | $61.89 ($30.95) | $129.65 ($64.82) | $129.65 ($64.82) |
| 5,000 | Low | $2.28 ($0.29) | $4.77 ($0.60) | $4.77 ($0.60) |
| 5,000 | Central | $12.43 ($3.11) | $26.01 ($6.50) | $26.01 ($6.50) |
| 5,000 | High | $309.47 ($154.74) | $648.24 ($324.12) | $648.24 ($324.12) |

Docket totals, central: 300 comments $15 to $31; 1,000 comments $50 to $104; 5,000 comments $249 to $520.

**What drives it.** P2 is 64% to 75% of cost in every case, and Q most of the rest; E1 is under 11%. Cost rises with occurrences × K for P2 and occurrences × M for Q. So the K and M chosen on dev (R6, R7) and the model's extraction density move the result far more than model price does. Flex or Batch (−50%) would halve every figure, if a docket can wait for them.

## 5. Self-hosted comparison (all **A**)

One GPU instance per model, vLLM-style batched serving. Throughputs are **assumptions, not measured** (aggregate input / output tokens per second): gpt-oss-20b on g6e.xlarge 10,000 / 1,500; Qwen3 32B (FP8) on g6e.xlarge 3,000 / 400; gpt-oss-120b on p5.4xlarge 15,000 / 2,000. GPU hours = input ÷ input rate + output ÷ output rate (no overlap, so conservative). Prefix caching of the shared prompt could cut input time a lot; it isn't credited.

| Model, instance | Always on | 1,000 comments, central | 5,000 comments, central | 5,000 comments, high |
|---|---|---|---|---|
| gpt-oss-20b, g6e.xlarge $1.861/h | $44.66/day, $1,359/month | 23.6 GPU-h, $44 | 118 GPU-h, $220 | 1,458 GPU-h, $2,714 |
| Qwen3 32B, g6e.xlarge $1.861/h | $44.66/day, $1,359/month | 83 GPU-h, $155 | 416 GPU-h, $774 | 5,129 GPU-h, $9,545 |
| gpt-oss-120b, p5.4xlarge $6.88/h | $165.12/day, $5,022/month | 16.6 GPU-h, $114 | 83 GPU-h, $572 | 1,026 GPU-h, $7,058 |

**Cost per office per day, self-hosted:**
- **Instance kept running for the office (idle included):** $44.66 a day (g6e.xlarge) or $165.12 a day (p5.4xlarge), whatever the docket size. Model for model, that is about 9 (Qwen3 32B) to 32 (gpt-oss-120b) times the central Bedrock figure at 1,000 comments.
- **Instance started only to process, then stopped:** the processing cost ÷ window, similar to Bedrock in the central case: for example, gpt-oss-20b at 1,000 comments is $44 ÷ 20 = $2.20 a day, against $2.49 on Bedrock.
- **Wall-clock limits:** a 5,000-comment docket takes about 5 days (gpt-oss-20b) to 17 days (Qwen3 32B) of one GPU in the central case, and longer than any review window in the high case. A large rule would need more GPUs, which would not raise the GPU-hour cost but would add parallel idle time.
- **Owned local hardware (MI-05)** is a different basis (capital cost and power, not hourly rent) and isn't estimated here. Once MI-05 is answered, the throughput assumptions above apply to it unchanged.

## 6. What this means for AM-12 (proposal, not a decision)

- On Bedrock, at D-03's sizes and the central case, model cost is **about $0.75 to $5 per office per day**, or **$50 to $105 per 1,000 comments**. A large rule (5,000) is about $12 to $26 a day. Only the stacked high case reaches hundreds of dollars a day.
- A per-1,000-comment ceiling (option b) would be stated as a cost per 1,000 comments, which matches design §6.2's measured metric and doesn't need this per-office conversion. The conversion depends on the window and team assumptions above, which the spike can't measure.
- A self-hosted, always-on deployment is dominated by idle time ($45 to $165 a day), not by tokens. If local hosting is the cost basis (MI-05), the ceiling should be a monthly figure per deployment, not per 1,000 comments.

## 7. To replace before this is used

1. Tokens per call per stage, from the smoke test and R1 (both measured from Converse `usage`, with reasoning).
2. M and K, from R6 and R7.
3. Extraction density from E1 on dev (counts only, no scores).
4. Self-hosted throughput, from the MI-06 parity test or a local benchmark.
5. Bedrock tokens-per-minute quotas for us-east-1 (read-only `service-quotas` check): a 5,000-comment central run is about 1.7 billion input tokens before overhead, so quotas may set the wall-clock time.
