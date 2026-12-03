# Experiment design v0.2: Argument Relationship Feasibility Spike

- **Status:** Draft v0.2. The lead confirmed v0.1's decisions on 2026-12-01 and the v0.2 amendment on 2026-12-02 (§10). Freeze as v1 (with its git hash recorded in the split manifest) before any prompt or threshold work.
- **Date:** 2026-12-01; amended 2026-12-02 (v0.2: dependence-adjusted intervals, observed vs statistical readings, distinct-unit floors; AM-11)
- **Docket:** EPA-HQ-OW-2023-0222, *Water Quality Standards to Protect Aquatic Life in the Delaware River*; freeze `EPA-HQ-OW-2023-0222.v1` (ADR 0016). Retargeted 2026-12-01 from EPA-HQ-OW-2017-0010 (ADR 0015, superseded)
- **Register:** captures AM-02, AM-04 to AM-09, AM-11, DS-03, MI-06, MI-07 and TX-05 as evaluation method; uses DS-02 (ADR 0008). Annotation definitions are in [`annotation-rubric.md`](annotation-rubric.md).
- **Baseline:** SiLab §6.3 to §6.5 and §7.3 to §7.10. Gate targets are unchanged from §6.5.

---

## 1. Decision question and what this docket can show

**Question (SiLab §7.3):** Is the analytical core accurate, traceable and economical enough to justify building the full application? The answer is GO, NARROW or STOP (§7.10).

**What this docket allows (ADR 0016).** The first spike docket had about 117 distinct submissions, so the holdout would probably have missed the AM-05 minimum of ≥30 genuine conflicts. That made a NARROW outcome likely for a reason that had nothing to do with the method, so the lead switched dockets. This docket has 443 posted comments and up to about 434 distinct submissions (§2.1). That is large enough to annotate a holdout sized for the AM-05 minimums (§3.2), although the number of genuine conflicts is still unknown until annotation. The design separates three kinds of result:

1. **Gate-counting:** metric meets its AM-05 minimum and its AM-11 distinct-unit floor (§8.1), on holdout data, from the chosen open-weight model on Bedrock.
2. **Directional:** below the minimum; reported with intervals, never as a pass. A directional result *can* still show a clear failure (§8.2).
3. **Separate streams:** the constructed challenge set, synthetic cases, Claude runs and any interim runs. Always reported apart, never counted (CLAUDE.md; SiLab §7.8).

**No outcome is expected in advance.** If direct-conflict precision still comes out DIRECTIONAL, the §8.3 rules apply as written, and the gate report says how many genuine conflicts the holdout held.

---

## 2. Data and units

### 2.1 What the source holds (from the bulk-download CSV's metadata; no comment text was read)

Measured 2026-12-01 from `data/sources/EPA-HQ-OW-2023-0222/`. The attachment rows are from the freeze manifest `data/manifests/freezes/EPA-HQ-OW-2023-0222.v1.jsonl` (2026-12-02), which is complete: 443 of 443 comments and 80 of 80 attachment files.

| Measure | Value |
|---|---|
| Posted comments | 443 (standing for 1,605 received) |
| Flagged campaigns | 1 row standing for 1,163 submissions; 5 rows have the subtype *Mass Mail Campaign* |
| Exact-duplicate bodies (comments without attachments) | groups of 6, 2, 2, 2 and 2, so **at most about 434 distinct submissions**. Attachment hashes may merge more, and MinHash (ADR 0008) may find near-duplicates |
| Comments with attachments | 58: 37 with one, 20 with two, 1 with three |
| Attachments | 64 distinct. 63 are available as PDF, and 16 of those are also offered as DOCX or JPG. 1 is XLSX only, which isn't extracted (spec 004). None are restricted |
| PDF text layer | 56 of 63 PDFs extracted (89%); 643 of 753 pages have text (85%) |
| PDFs with no text layer (not annotated) | 7: six of 1 to 3 pages, and one of 55 pages (comment -0319). One has a JPG copy, which isn't extracted either |
| PDFs with some pages lacking text | 4: 26 of 27, 97 of 100, 11 of 12 and 124 of 164 pages with text |
| PDFs over 15 pages (DS-03) | 10: 21, 25, 27, 44, 48, 51, 54, 55 (scanned), 100 and 164 pages |
| Body length (all 443) | < 200 characters: 142 (92 of them with no attachment); 200 to 1,000: 204; 1,000 to 5,000: 97; over 5,000: none |
| Body text volume | about 305,700 characters |
| Submitter subtype (posted) | 394 public, 25 local government, 13 company or organization, 5 mass-mail campaign, 4 state government, 1 federal government, 1 late |
| Agency reference | Final rule -0728 (2025-09-29); response to comments -0839, plus chapter -0822 (A-06) |

**Two rules carried over from the first docket's profile:**

- **Body text alone can't identify duplicates.** On the first docket, several comments shared a short "see attached" body but had different attachments. Duplicate detection uses the body **plus** the attachment text.
- **Campaign letters may sit in an attachment,** with a cover body only. The campaign row is clustered on its attachment text.

### 2.2 Unit of analysis

The unit is a **near-duplicate cluster** (ADR 0008): its representative is annotated and processed, and all member IDs are kept. Every count in this design (occurrences, pairs, comments) is over representatives, so a 1,163-member campaign counts once. Cluster sizes are never weights or votes (SiLab §4.3).

---

## 3. Split and holdout lock (AM-06)

### 3.1 Ordering change: lock the split before Task 10

The current plan pilots the rubric on 5 comments and then locks the holdout. But rubric revision is development, and CLAUDE.md forbids using holdout comments for it. If the 5 pilot comments are drawn before the split, some may land in the holdout. **Lock the split first** (it needs no annotations and no prompts), then draw the Task 10 and Task 9a comments from dev.

### 3.2 Procedure (for Claude Code; this needs a small spec, for example spec 005)

1. **Cluster:** exact-match key on the body and attachment hashes, then MinHash over the normalized body and attachment text at a recorded threshold, inspected by hand (ADR 0008). DS-02 must be Decided first.
2. **Strata** per cluster representative: text length (< 200, 200 to 1,000, 1,000 to 5,000, > 5,000 characters including attachment text); has an attachment; submitter group (individual, organization, government, campaign); and long attachment (> 15 pages).
3. **Assign** 40% dev / **60% holdout** per stratum with a fixed, recorded seed. (AM-06 asks for ≥ 50% of annotated comments in the holdout; 60% gives the gate counts more room.) Long-attachment clusters are spread across both sides.
4. **Annotation order:** a seeded random order within each side, recorded now. Annotators work in this order and may stop early only at the end of a day's batch, **never** by choosing comments, so a shortened holdout is still a random subset.
5. **Annotated sample size.** The split covers every cluster, but only a prefix of each side's order is annotated: **dev 25 to 30 clusters** and **holdout about 100 clusters**, which is about 23% of the docket. That is above the 60 to 80 comments of SiLab §7.4 item 2, and is sized for the AM-05 minimums. The holdout target is an assumption, checked against Task 10's timing (§4). The annotated holdout share is then well above AM-06's 50%.
6. **DS-03 sections:** for each long-attachment comment, register the sections to annotate before the split is made, by section title only, never by how much a section appears to say. Claude Code lists any table of contents; without one, the lead reads the titles in the PDF. When titles don't separate the sections, take the first section after the introduction, up to 15 pages. A note records how each choice was made. *(Amended 2026-12-03: heading detection by font size failed on OCR'd scans; spec 005 FR-10.)*
7. **Write** `data/manifests/splits/<split-id>.json` with the cluster IDs, member IDs, representative IDs, body and attachment hashes, the side, the stratum, the annotation order, the DS-03 sections, the seed, the MinHash threshold and the git hash of this design. Commit it. That commit is the lock.

### 3.3 Who may read the holdout

- **Prompts, thresholds, the rubric and the issue list** are developed on dev only.
- Annotators **must read holdout comments** to label them. The leak risk is an annotator later shaping prompts or thresholds. Two options:
  - **(a) Sequential (recommended if an annotator reviews model output):** finish prompt and threshold work on dev, freeze every config (hashes in `data/manifests/runs/`), and only then annotate the holdout.
  - **(b) Parallel:** holdout annotation runs alongside prompt work, provided neither annotator reviews dev model output or suggests prompt changes after reading the holdout.
- Every exception goes in the **contamination log** (§9), which the gate report includes.

---

## 4. Sequence

| Step | Who | Input | Output |
|---|---|---|---|
| 0 | Lead | Register | Recommended entries this design depends on marked Decided (§10) |
| 1 | Claude Code | Freeze | Clusters, split manifest committed (§3) |
| 2 | Team + Claude (chat) | 8–12 dev comments | Task 9a manual pilot, optional: findings feed rubric v1 and prompts v0. Its open-weight leg can run on Bedrock now |
| 3 | Both annotators | 5 dev comments, rubric v0 | Task 10: agreement measured, rubric v1, minutes per page timed (A-05 check) |
| 4 | Both annotators | Dev comments in order (target 25–30 clusters) | Adjudicated dev annotations; issue list refined and **frozen** (TX-05) |
| 5 | Claude Code | Dev annotations | Model shortlist and choice (MI-01), prompts, thresholds and K, all chosen on dev; then **frozen** |
| 6 | Both annotators | Holdout clusters in order | Passes 1 and 2, adjudicated |
| 7 | Claude Code | Holdout text, frozen configs | Variants A, B, C and ablations; C three times (MI-07); parity slice (MI-06) |
| 8 | Claude Code + annotators | Pool (§5.3) | Pass 3 labels, blind to source |
| 9 | Claude (chat) + team | Everything | Scorecard, error taxonomy, gate report (SiLab §7.9) |

**Annotation budget (A-05; an assumption until Task 10 times it).** A random 100 holdout clusters carry about 23% of roughly 305,000 body characters, about 25 page-equivalents at about 2,900 characters a page. They also carry attachments from about 13 comments. The freeze holds 643 text pages, and 9 extracted PDFs run past 15 pages; with long attachments capped at 15 pages, a random 23% share comes to roughly 70 to 100 pages. That makes about 125 page-equivalents in all. At 4 to 6 minutes a page for pass 1, that's 8 to 12 hours per annotator, plus adjudication. Pass 3 is estimated at 400 to 600 pairs (§5.3). If Task 10's timing projects past the spike window, the stopping rule in §3.2 applies: fewer clusters, still random. If it projects well inside the window, the holdout prefix may be extended in order, decided before holdout annotation starts.

---

## 5. Variants and comparisons (SiLab §7.7)

All variants run on the same frozen holdout and are scored against the same labels. Models are open-weight on Bedrock (D-01), shortlisted to 2 or 3 of different sizes and selected on dev (MI-01). Temperature 0, fixed seeds where supported, structured output validated against the Pydantic schema with up to 2 retries (MI-02).

### 5.1 The three variants

| Stage | A: basic baseline | B: LLM direct | C: hybrid (the proposed architecture) |
|---|---|---|---|
| Extraction | Sentence segmentation; drop boilerplate; kind from a cue lexicon ("should", "must", "urge", "request", "oppose", "support"…), tuned on dev | LLM extraction prompt E1 (spans, kind, normalized statement, scope fields, issue, evidence) | **Same E1 outputs as B**, so extraction differences are A vs LLM only |
| Canonicalization | Embedding agglomerative clustering, threshold τ_eq tuned on dev | LLM whole-list clustering within each issue (MP-05) | Candidate pairs within issue → LLM pairwise equivalence with scope fields → merge with cannot-link constraints; a deterministic veto blocks merges where an explicit scope field differs |
| Candidate retrieval | Embedding top-K | None (B classifies the bounded labeled set directly) | Issue-filtered embedding top-K over canonical propositions, same kind |
| Classification | Rules: cosine ≥ τ_eq → `EQUIVALENT`; high similarity with negation or number mismatch → `DIRECT_CONFLICT`; cosine ≥ τ_r → `RELATED_COMPATIBLE`; else `UNRELATED` | LLM pair prompt P1 on raw spans, no scope fields | LLM pair prompt P2 with spans **and** structured scope fields; deterministic check downgrades a conflict to `RELATED_COMPATIBLE` or `INDETERMINATE` when explicit scopes don't overlap |
| Evidence | Not attempted | E1 output | E1 output |

### 5.2 Ablations (each changes one thing in C)

1. **C without scope:** P1 instead of P2 and no deterministic checks. Tests whether scope fields cut false conflicts (SiLab §7.7).
2. **Retrieval:** embeddings alone vs issue-filtered embeddings, at K ∈ {5, 10, 20, 50}.
3. **Canonicalization:** pairwise (C) vs whole-list (B) on the same extracted occurrences (MP-05).
4. **Model size:** each shortlisted model on C, at fixed prompts.
5. **Parity (MI-06):** the chosen model on Bedrock vs the same weights locally on a holdout slice, if MI-05 hardware is available. Quantized local models are separate variants.

### 5.3 Pooling for pass 3 (AM-04)

The pass-3 pool on the holdout, same-kind pairs only:

1. **All within-issue group pairs** from pass 2 (exhaustive within each issue).
2. **Top-K candidates** from A, C and the retrieval ablation, at the largest K tested.
3. **Every predicted merge and every predicted conflict** from every variant, so each precision denominator is fully labeled.
4. **A random sample of 100 cross-issue pairs,** to estimate what issue bucketing misses.
5. **Pairs annotators flagged** while reading in pass 1.

Predicted occurrences are mapped to gold through the AM-02 matching (§6.1). Unmatched predictions are extraction errors and aren't pair-labeled. The pool is deduplicated and shuffled, and annotators never see which variant proposed a pair. A dual-labeled sample of at least 100 pairs measures κ (AM-03). The rest is labeled by one annotator and reviewed by the other.

Estimated size: about 150 gold occurrences in about 110 groups over about 10 issues gives roughly 250 to 300 within-issue group pairs, plus 150 to 300 from items 2 to 5. This is an estimate to check after dev annotation.

The challenge set (20 to 30 pairs, SiLab §7.8) is built from **dev** occurrences plus written cases, labeled with `pair_source = challenge`, and scored separately.

---

## 6. Metrics

Each metric reports its numerator, denominator and Wilson 95% interval (AM-05), plus the dependence-adjusted interval, bootstrap check and concentration figures of §6.3 (AM-11), separately for claims and recommendations where that applies, and for each variant.

### 6.1 Occurrence matching (AM-02)

Token sets come from each span's normalized-text offsets.

- **Candidate match** (same comment only): Jaccard ≥ 0.5, **or** containment: one span lies inside the other and covers at least 30% of its tokens. The 30% floor is proposed here, so that a short prediction can't match a long gold span by accident.
- **Assignment:** one-to-one, maximizing total Jaccard (Hungarian algorithm).
- **Merged error:** a prediction that is a candidate for two or more gold occurrences. **Split error:** a gold occurrence with two or more candidate predictions. Each is counted as its own error type.
- **Duplicates:** a prediction matching a gold `restatement_span` is a duplicate. It is reported separately and excluded from the precision denominator.
- **Semantic check:** an annotator confirms meaning on 50 random matched pairs. Below 90% confirmation, revisit the matching rule on dev and report the change.

### 6.2 Formulas

| Stage | Metric | Definition |
|---|---|---|
| Extraction | Recall | matched gold ÷ gold occurrences in annotated text |
| | Precision | matched predictions ÷ (predictions − duplicates) |
| | Kind accuracy | matched pairs with the same kind ÷ matched pairs |
| | Error counts | missed, invented, merged, split, bad span, wrong kind (pilot scoring sheet) |
| Source attribution | Correctness | predictions whose span verifies **exactly** at its locator (AM-09) **and** that a reviewer confirms expresses the normalized statement ÷ predictions reviewed (all, or a random 200). Fuzzy-fallback matches are counted and reported but are **not** correct for the gate |
| Canonicalization (AM-07) | Precision | predicted same-cluster pairs that gold labels `EQUIVALENT` ÷ predicted same-cluster pairs (all labeled, via §5.3 item 3) |
| | False-merge rate | 1 − precision |
| | Cluster-level precision | predicted clusters of size ≥ 2 containing no pair that gold labels non-equivalent ÷ predicted clusters of size ≥ 2. Reported, not a gate metric: it shows whether false-merge pairs come from many clusters or a few large ones (§6.3) |
| | Recall | gold `EQUIVALENT` pairs that are in one predicted cluster ÷ gold `EQUIVALENT` pairs with both ends matched |
| | Inspection | every predicted cluster of size ≥ 2, up to the 20 largest |
| Retrieval | Pooled Recall@K | relevant gold pairs whose predicted counterparts share a cluster or form a candidate pair ÷ relevant gold pairs with both ends extracted. Relevant = `EQUIVALENT` (across gold groups), `DIRECT_CONFLICT`, `PARTIAL_OR_QUALIFIED_CONFLICT`, `RELATED_COMPATIBLE`. Reported per occurrence pair and per group pair, with the conflict subset separately; and a sensitivity bound from §5.3 item 4 |
| | Candidate efficiency | candidate pairs ÷ all same-kind pairs |
| Classification (conditional) | Per-label P, R, F1 and confusion matrix | on gold pairs, with gold occurrence text as input. A predicted `INDETERMINATE` is an abstention: excluded from precision, counted as a miss for recall |
| | Direct-conflict precision | gold `DIRECT_CONFLICT` among predicted `DIRECT_CONFLICT` ÷ predicted `DIRECT_CONFLICT` |
| | Conflict coverage floor | gold conflicts (direct or partial) predicted as either conflict label ÷ gold conflicts. **Proposed floor: ≥ 0.5** (SiLab §6.5 asks for one) |
| | Abstention rate | predicted `INDETERMINATE` ÷ pairs; also the predicted labels on gold `INDETERMINATE` pairs |
| End to end | Relationship recall | gold conflict pairs that C outputs as a conflict between their matched predictions ÷ gold conflict pairs |
| | Issue coverage | holdout issues (excluding `UNMAPPED`) with ≥ 1 matched prediction tagged with that issue ÷ holdout issues. Also reported: issues in EPA's response to comments (-0839, A-06) that the frozen issue list has no counterpart for, as a check on the list, not a gate metric |
| Scope | Field agreement | per field, on matched occurrences: same status, and same value where both are explicit |
| Evidence (AM-08) | Link P and R | on (occurrence, evidence locator) pairs; locators match when they overlap on the same document and page |
| | Status accuracy | four-way, with a confusion matrix |
| | Explicit vs inferred | accuracy on matched links |
| | Premise links | P and R on within-comment `JUSTIFIED_BY` (TX-02) |
| Engineering | Schema validity | outputs valid after ≤ 2 retries ÷ calls, per model and stage |
| Stability (MI-07) | Run agreement | over C's three runs: occurrence-set Jaccard (deterministic IDs, then AM-02 matching), cluster pairwise F1 between runs, pair-label κ on shared pairs |
| Cost | Per 1,000 comments | measured tokens × the Bedrock price on the run date, per stage, per cluster. The projection scales by text volume and by candidate pairs (about n × K) and is labeled **projection** (SiLab §7.9) |

### 6.3 Uncertainty and dependence between units (AM-11)

**The problem.** A plain Wilson interval treats every item in a denominator as an independent Bernoulli trial. Ours aren't:

- **Occurrences sit inside comments.** Occurrences from one comment share its format, its extraction quality and its author, so errors cluster. One badly extracted PDF can produce many errors at once. Cluster sizes vary widely: a 15-page attachment contributes far more occurrences than a one-paragraph comment.
- **Pairs share endpoints.** Each pair touches two comments, and one occurrence takes part in many pairs.
- **Merges come in blocks.** One predicted cluster of k occurrences yields k(k−1)/2 merged pairs that are right or wrong together. A single false merge of 10 occurrences is 45 false pairs.

When items are dependent, the plain interval is too narrow, and a count such as "≥ 100 gold occurrences" carries less information than it seems to. Near-duplicate collapse (§2.2, ADR 0008) already removes the largest source of dependence, the campaigns. This section deals with what is left.

**What each metric reports.**

1. x, n, the point estimate p̂ = x/n, and the **plain Wilson 95% interval** (AM-05).
2. The **adjusted Wilson 95% interval**: the §8.2 formula with p̂ unchanged and n replaced by the effective size n_eff = n / DEFF. **This interval decides the verdicts** (§8.2).
3. A **cluster-bootstrap 95% interval**, as a sensitivity check. It never decides a verdict.
4. **Concentration:** the number of distinct comment units in the numerator and in the denominator; the largest share of the metric's errors, and of its denominator, held by any one comment unit; and the range of p̂ when each comment unit is left out in turn. A metric is **concentrated** when one comment unit holds more than 25% of its errors. Every concentrated metric gets a named review of that unit (§8.3).

**Dependence units.** The comment unit is a holdout near-duplicate cluster (§2.2). Each item carries a set of unit labels, and two items count as dependent when their sets share at least one label.

| Metric | Unit labels on each item |
|---|---|
| Extraction recall, precision and kind accuracy; source attribution; scope; evidence | the comment the occurrence comes from |
| Structured output validity | every comment whose text is in the call |
| Canonical equivalence precision | both endpoints' comments, and the predicted cluster |
| Canonical recall | both endpoints' comments, and the gold group |
| Retrieval recall; classification metrics; relationship recall | both endpoints' comments |

**Design effect.** Let y_i be 1 if item i is correct, e_i = y_i − p̂, and J be the number of distinct comment units in the denominator. Then:

- V_dep = J/(J−1) · (1/n²) · Σ_i Σ_i′ 1[i and i′ share a unit label] · e_i · e_i′, where the double sum includes i = i′.
- V_bin = p̂(1 − p̂) / n.
- DEFF = max(1, V_dep / V_bin), and n_eff = n / DEFF.

With one label per item, V_dep is the standard cluster-robust variance of a ratio estimator. With pairs, counting a shared endpoint as dependence gives the dyadic-robust form. The floor at 1 means an adjustment never makes an interval narrower than the plain one.

**When DEFF can't be estimated.**

- **p̂ is 0 or 1:** both variances are zero. Use n_eff = J, which treats each comment unit as a single observation. This is conservative, and it matters most here: with no errors, the plain interval would credit every occurrence in a long attachment as separate evidence.
- **J < 10:** the variance estimate is unreliable. Use n_eff = min(n / DEFF, J), and flag the metric **few units**.

**Cluster bootstrap (sensitivity).**

- Resample comment units with replacement, within the §3.2 strata. B = 10,000 replicates; the seed is recorded in the run manifest.
- An item's weight in a replicate is the number of times its comment unit was drawn. For a pair across two comments, it is the product of the two draw counts. For a pair inside one comment, it is that comment's draw count.
- Report the percentile interval. Predicted-cluster and gold-group labels aren't resampled separately; the cluster-level precision in §6.2 covers that.
- When a metric has no errors, every replicate gives 1 and the interval collapses to [1, 1]. Report it as **degenerate** and give it no weight. The Wilson-based intervals behave correctly at the boundary, which is why they, and not the bootstrap, decide verdicts.
- If the bootstrap and the adjusted interval put the target on different sides of a bound, the gate report says so for that metric.

**Fixed in advance.** The unit labels, the DEFF rule and its fallbacks, the 25% concentration threshold, B, the strata and the seed rule are fixed by this design. None of them is tuned after holdout scoring.

---

## 7. Agreement gates before scaling (AM-03)

After Task 10 and again after dev annotation: pair κ ≥ 0.6 and pass-1 span F1 ≥ 0.70 (the F1 threshold is proposed in the rubric). Below either, revise the rubric on dev and re-pilot. Report κ with its interval. Below about 50 pairs it's a check, not a verdict.

**For Task 10, choose the 5 dev comments so that they share issues**, otherwise there will be almost no cross-comment pairs to label. One short comment, two medium ones, one organization comment with an attachment of 15 pages or fewer, and one campaign letter is a reasonable mix.

---

## 8. Gate thresholds and counting rules

### 8.1 Gate table (targets from SiLab §6.5; minimums from AM-05, extended where AM-05 is silent; distinct-unit floors from AM-11)

| Metric (variant C, chosen model, holdout) | Target | Minimum count | Minimum distinct units (AM-11) |
|---|---:|---|---|
| Occurrence extraction recall | ≥ 90% | ≥ 100 gold occurrences (AM-05) | from ≥ 30 comments |
| Occurrence extraction precision | ≥ 90% | ≥ 100 predictions (proposed) | from ≥ 30 comments |
| Canonical equivalence precision | ≥ 95% | ≥ 50 gold equivalent pairs (AM-05) and ≥ 50 predicted merged pairs (proposed) | gold pairs from ≥ 15 gold groups; merged pairs from ≥ 15 predicted clusters |
| Relevant candidate retrieval recall | ≥ 95% | ≥ 50 relevant pairs (proposed) | endpoints in ≥ 20 comments |
| Direct-conflict precision | ≥ 90% | ≥ 30 gold genuine conflicts, direct or partial (AM-05), and the coverage floor met | conflict endpoints in ≥ 15 comments |
| Source attribution correctness | ≥ 98% | ≥ 100 predictions reviewed (proposed) | from ≥ 30 comments |
| Structured output validity | ≥ 99% | ≥ 300 calls (proposed) | covering ≥ 30 comments |

A metric is **gate-counting** only when it meets both its minimum count and its distinct-unit floor. The floors stop a minimum from being met by a handful of comments or clusters (§6.3). They are an assumption about what the holdout will hold: they may be revised once, from dev annotation evidence, before holdout annotation starts, and never after.

### 8.2 Verdict for each metric

The Wilson 95% interval for p = x/n, with z = 1.96:
center = (p + z²/2n) / (1 + z²/n); half-width = z·√(p(1−p)/n + z²/4n²) / (1 + z²/n).

The verdicts use the **adjusted** interval: p unchanged, n replaced by n_eff (§6.3). The plain interval is reported alongside it.

**Three readings for each metric, reported side by side.** Observed acceptance and statistical confidence are different questions, so they get separate readings:

| Reading | Question | Values |
|---|---|---|
| **Count** | Is there enough data for the rate to count? | **gate-counting** (both §8.1 minimums met) · **directional** |
| **Observed** | Did the holdout show the target? | **met** (p̂ ≥ target) · **not met** |
| **Statistical** | Where does the target sit against the adjusted interval? | **confirmed** (lower bound ≥ target) · **compatible** (lower bound < target ≤ upper bound) · **excluded** (upper bound < target) |

**Verdicts:**

- **FAILS:** statistically excluded, at any n. Small samples can still show a clear failure.
- **MEETS:** gate-counting and observed met. Always written with its statistical reading: **MEETS (confirmed)** or **MEETS (compatible)**.
- **BELOW TARGET:** gate-counting, observed not met, and statistically compatible.
- **DIRECTIONAL:** not gate-counting and not excluded. Written with its observed reading, for example "DIRECTIONAL (observed met)".

**The gate tests observed acceptance, not proof.** §8.3 treats MEETS (compatible) as MEETS. That makes the gate a test of what the holdout showed, not a demonstration that the true rate reaches the target. For every MEETS (compatible), the gate report says so in plain words: "met on the holdout; the data are also consistent with a true rate as low as L", where L is the adjusted lower bound.

Requiring "confirmed" would be impossible in practice at spike scale. With no errors at all, the lower bound reaches the target only at these effective sizes (n_eff ≥ z²·t / (1 − t)):

| Target t | Smallest n_eff confirmable with zero errors |
|---:|---:|
| 90% | 35 |
| 95% | 73 |
| 98% | 189 |
| 99% | 381 |

So source attribution (98%, minimum 100) and output validity (99%, minimum 300) can't be confirmed at their minimum counts even with no errors, and dependence lowers n_eff further. As an illustration of the size of the effect: 90 correct of 100 gives a plain interval of [0.826, 0.945]; with DEFF = 2 (n_eff = 50) it is [0.786, 0.957].

**Change from v0.1.** FAILS now uses the adjusted interval. It is wider whenever errors cluster, so clustered errors no longer produce a FAILS that the plain interval would overstate. Separate readings replace the single label, and the lower bound is now reported as a reading instead of a side note.

### 8.3 From verdicts to a recommendation (SiLab §7.10)

- **STOP / REFRAME** if source attribution, canonical equivalence precision or extraction recall **FAILS**, or if review finds false merges that would materially mislead.
- **NARROW** (issue and recommendation mapper, no definitive conflict edges) if extraction, canonicalization, attribution and retrieval MEET, and direct-conflict precision is BELOW TARGET, FAILS or DIRECTIONAL.
- **GO** if every row MEETS.
- **Mixed or directional upstream** (for example, extraction DIRECTIONAL because the holdout came in under 100 occurrences): no automatic outcome. The team decides from the evidence and says why.

Whatever the verdicts, review every false merge, false conflict, wrongly attributed evidence link and missed significant issue before deciding (SiLab §7.10). Also review the comment unit behind every **concentrated** metric (§6.3), and say whether the result depends on it. Top-line numbers alone never advance the gate.

**Agreed in advance (2026-12-01):** the rules above decide the outcome. There is no expected outcome. In particular, a DIRECTIONAL direct-conflict result is reported as directional, with the holdout's genuine-conflict count, and doesn't by itself mean NARROW is the expected reading.

---

## 9. Reporting

The gate report contains everything in SiLab §7.9, plus:

- **Contamination log:** every time holdout text or labels touched development, with the date, the person and what changed.
- **Config hashes:** for each run, the dataset, split, rubric, issue list, prompts, model ID, parameters and thresholds (`data/manifests/runs/`).
- **Separate streams:** Claude, challenge-set and synthetic results in their own tables, labeled as not counting.
- **Uncertainty table (§6.3, §8.2):** for every metric, x, n, J, p̂, the plain and adjusted Wilson intervals, DEFF (or which fallback applied), the bootstrap interval (or "degenerate"), the three readings, the concentration figures, and any **few units** or **concentrated** flags.
- **Error taxonomy** with representative failures, linked by occurrence ID (never by quoting comment text in logs, SP-01).

---

## 10. Decisions (confirmed by the lead, 2026-12-01; item 8 on 2026-12-02)

1. **Register entries marked Decided:** DS-02, DS-03, AM-01 to AM-09, TX-01 to TX-07, MI-06 and MI-07. ADR 0008 and ADR 0010 are Accepted.
2. **Task 10 is reordered** so the split is locked first (§3.1), and the pilot comments come from dev.
3. **Holdout annotation is sequential** (§3.3, option a): prompt and threshold work finishes on dev and every config is frozen before holdout annotation starts. This is the safe choice whichever annotator ends up reviewing model output. Switching to parallel needs a recorded decision before holdout annotation.
4. **The 60% holdout share** (§3.2), the annotated sample sizes (§3.2 step 5), and the proposed minimums and coverage floor (§6.2, §8.1) are adopted.
5. **No expected outcome** (§8.3). This replaces v0's "expected NARROW reading", which belonged to the first docket.
6. **Still open:** Task 9a (keep it, or fold it into dev annotation). The Bedrock housekeeping is done (2026-12-02): D-05 Decided, MI-04 moot, MI-01 unblocked.
7. **The 117-unique correction for ADR 0015 is moot:** ADR 0016 supersedes ADR 0015.
8. **Dependence and confidence (v0.2, confirmed 2026-12-02; AM-11).** Items within a comment, pairs sharing an endpoint, and pairs in one predicted cluster are not independent. Verdicts use a Wilson interval at a design-effect-adjusted effective size, with a cluster bootstrap as a sensitivity check and concentration figures for every metric (§6.3). Each metric is reported with separate count, observed and statistical readings; the gate decides on observed acceptance, and every MEETS states whether it is confirmed or only compatible (§8.2). Distinct-unit floors join the minimum counts (§8.1).
