# Experiment design v1: Argument Relationship Feasibility Spike

- **Status:** Frozen v1, 2026-12-08, by the lead's approval. v1 is v0.3 (confirmed by the lead: v0.1 on 2026-12-01, v0.2 on 2026-12-02, v0.3's §10 items 9 to 16 on 2026-12-08, ADR 0022) with Task 9a closed (§10 item 6) and no other change of method. **Change rule:** after the freeze, the design changes only by a numbered amendment (v1.1, v1.2, …) recorded in an ADR. A change made after the lead has read any holdout comment also gets an entry in the [contamination log](contamination-log.md). **Version record:** a document can't hold its own commit hash, so every run manifest (`data/manifests/runs/`) records this file's version, its last commit and its SHA-256, as the split manifest does (spec 005), and a run refuses to start when this file has uncommitted changes.
- **Date:** 2026-12-01; frozen as v1 2026-12-08; amended 2026-12-02 (v0.2: dependence-adjusted intervals, observed vs statistical readings, distinct-unit floors; AM-11); amended 2026-12-08 (v0.3: one holdout annotator, Claude dev annotation, rubric v1.1, holdout sizing from dev30, a stratified pass 3 pool with weights; ADRs 0019, 0020, 0021)
- **About the figures in v0.3.** Every dev figure comes from `EPA-HQ-OW-2023-0222.v1.dev30`, annotated by Claude (ADR 0020). They are development measurements, never gate results (MI-04, SiLab §7.8). Holdout figures are projections from committed metadata only (the split and freeze manifests: character counts, page counts, strata, DS-03 sections). No holdout text or label was read. Every derived figure gives its numerator and denominator; anything not measured is marked **Assumption**.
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
5. **Annotated sample size.** The split covers every cluster, but only a prefix of each side's order is annotated: **dev 25 to 30 clusters** and **holdout about 100 clusters**, which is about 23% of the docket. That is above the 60 to 80 comments of SiLab §7.4 item 2, and is sized for the AM-05 minimums. The holdout target is an assumption, checked against Task 10's timing (§4). The annotated holdout share is then well above AM-06's 50%. *(v0.3: Task 10 was annotated by Claude and timed nothing (ADR 0019). The 100-cluster prefix stays the order and the ceiling; §4 sets pre-registered stopping points inside it.)*
6. **DS-03 sections:** for each long-attachment comment, register the sections to annotate before the split is made, by section title only, never by how much a section appears to say. Claude Code lists any table of contents; without one, the lead reads the titles in the PDF. When titles don't separate the sections, take the first section after the introduction, up to 15 pages. A note records how each choice was made. *(Amended 2026-12-03: heading detection by font size failed on OCR'd scans; spec 005 FR-10.)*
7. **Write** `data/manifests/splits/<split-id>.json` with the cluster IDs, member IDs, representative IDs, body and attachment hashes, the side, the stratum, the annotation order, the DS-03 sections, the seed, the MinHash threshold and the git hash of this design. Commit it. That commit is the lock.

### 3.3 Who may read the holdout

- **Prompts, thresholds, the rubric and the issue list** are developed on dev only.
- Annotators **must read holdout comments** to label them. The leak risk is an annotator later shaping prompts or thresholds. Two options:
  - **(a) Sequential (recommended if an annotator reviews model output):** finish prompt and threshold work on dev, freeze every config (hashes in `data/manifests/runs/`), and only then annotate the holdout.
  - **(b) Parallel:** holdout annotation runs alongside prompt work, provided neither annotator reviews dev model output or suggests prompt changes after reading the holdout.
- Every exception goes in the **contamination log** (§9), which the gate report includes.

**v0.3: ADR 0019 puts holdout annotation in parallel with development.** §10 item 3 chose option (a), and says that switching to (b) needs a recorded decision before holdout annotation. ADR 0019 says holdout annotation "doesn't hold up other work" and runs alongside step 5, which is option (b), but it doesn't mention (b)'s condition. Under (b), **after reading any holdout comment the lead doesn't review dev model output, approve prompt or threshold changes on the basis of output, or suggest prompt changes.** The lead can still approve process (budgets, ADRs, plans) and freeze configs. The lead confirmed (b) with this condition on 2026-12-08 (§10 item 9, ADR 0022); it replaces item 3's option (a). Any exception goes in the contamination log.

---

## 4. Sequence

| Step | Who | Input | Output | Status |
|---|---|---|---|---|
| 0 | Lead | Register | Recommended entries this design depends on marked Decided (§10) | Done |
| 1 | Claude Code | Freeze | Clusters, split manifest committed (§3) | Done 2026-12-03 (`split1`) |
| 2 | Team + Claude (chat) | 8–12 dev comments | Task 9a manual pilot, optional: findings feed rubric v1 and prompts v0 | Not run; closed 2026-12-08 as overtaken (§10 item 6) |
| 3 | Two Claude annotators, Claude Code adjudicating (ADR 0018) | 23 dev comments over four rounds, rubric v0 to v0.4 | Task 10: Claude-to-Claude agreement, rubric **v1 frozen without agreement between people** (ADR 0019). No time measured, so A-05 is untested | Done 2026-12-08 |
| 4 | Claude annotators A (`claude-opus`) and B (`claude-sonnet`); Claude Code adjudicates and proposes groups; a Claude reviewer signs groups off; two Claude pass 3 labelers on a capped pairing (ADRs 0020, 0021) | The 30 marked dev clusters (`dev30`), rubric v1, issue list v1 | Adjudicated dev annotations: **Claude's reading of the rubric, not gold**. Rubric v1.1 (ADR 0021); issue list v1 frozen (TX-05) | Done 2026-12-08 |
| 5 | Claude Code | Dev annotations | Model shortlist and choice (MI-01), prompts, thresholds and K, all chosen on dev; then **frozen** | Next |
| 6 | **The lead, alone, as time allows** (ADR 0019) | Holdout clusters in split order, rubric **v1.1**, issue list v1 | Passes 1 and 2. **No adjudication between people:** the lead's labels are the reference. A self-check replaces it (below). Runs in parallel with step 5 under §3.3 (b) (§10 item 9, confirmed) | Can start (v1 frozen 2026-12-08), once spec 006 supports holdout sets |
| 7 | Claude Code | Holdout text, frozen configs | Variants A, B, C and ablations; C three times (MI-07); parity slice (MI-06) | After step 5 |
| 8 | Claude Code builds the pool; **the lead labels alone** | Stratified pool (§5.3) | Pass 3 labels, blind to source and stratum, with a same-person consistency sample. Claude never labels holdout pairs (ADR 0019) | After steps 6 and 7 |
| 9 | Claude (chat) + team | Everything | Scorecard, error taxonomy, gate report (SiLab §7.9) with the §9 caveats | Last |

**Self-check in place of adjudication (step 6; confirmed 2026-12-08, §10 item 10).** One person's labels have no second reading, so the design adds two checks that need no second person. Neither is agreement between people, and the gate report doesn't call it that.

- **Positive review.** At the end of pass 2, and again at the end of pass 3, the lead re-reads every multi-member group and every pair labeled `DIRECT_CONFLICT`, `PARTIAL_OR_QUALIFIED_CONFLICT` or `EQUIVALENT`, with the source shown. Every change is recorded with its reason. These labels decide the gate's conflict and equivalence numerators, and they are rare (dev: 6 multi-member groups of 349; 2 conflict pairs of 400), so this is cheap.
- **Same-person consistency.** A seeded sample of 50 pass 3 pairs is shown again, blind, at least two days after its first labeling, mixed into the remaining pairs. Report raw agreement and κ, labeled "same annotator, two readings". With roughly 2 to 5% positives the κ will be unstable; the raw agreement on positives is the more useful number.

**Annotation budget (A-05; still an assumption, revised from dev30).**

*What dev30 measured (Claude annotators, adjudicated; development only).*

| Measure | Value | Source |
|---|---|---|
| Text annotated | 97,276 characters = 33.54 page-equivalents at 2,900 a page | `dev30/tasks.json` |
| Adjudicated occurrences | 362: 266 claims, 96 recommendations | `dev30/agreement.md` |
| Density, whole set | 362 / 33.54 = **10.8 occurrences per page-equivalent** | derived |
| Technical letter (-0338, state government; 27,084 characters = 9.34 pe) | 138 occurrences: 138 / 9.34 = 14.8 per pe | derived |
| Literature review (-0313, under the v1.1 rule; 44,503 characters = 15.35 pe) | 63 occurrences: 63 / 15.35 = 4.1 per pe | derived |
| Other 28 comments (25,689 characters = 8.86 pe) | 161 occurrences: 5.75 per comment (161 / 28), or 18.2 per pe (161 / 8.86) | derived |
| Groups after pass 2 | 349 of 362 occurrences (96.4% singletons by count of groups) | `dev30/groups.json` |

v0.2 assumed about 150 occurrences in about 125 holdout page-equivalents, which is 150 / 125 = 1.2 per page-equivalent. Dev30 is 10.8 / 1.2 = **9 times denser**.

*What the holdout prefix holds (metadata only).* For each of the first 100 holdout clusters in split order: the representative's body characters ÷ 2,900, plus its attachment pages with text, limited to the DS-03 sections. The same method on dev30 gives 32.6 page-equivalents against the measured 33.54 (97%), so it is a fair proxy.

| First N holdout clusters | Page-equivalents | Of which: 4 government letters, 3 long (pages) | Other comments (pe) |
|---:|---:|---:|---:|
| 25 | 47.9 | 42 | 5.8 |
| 30 | 48.7 | 42 | 6.6 |
| 40 | 64.2 | 49 | 15.2 |
| 50 | 71.5 | 49 | 22.4 |
| 75 | 84.3 | 49 | 35.2 |
| 100 | 89.5 | 49 | 40.4 |

The 100-cluster prefix comes to about **89.5 page-equivalents**, not v0.2's 125. Its time is **front-loaded**: three long government letters sit at orders 7, 12 and 16 (12, 15 and 15 annotated pages), and a fourth government letter, not in the long-attachment stratum, at order 34 (7 pages). Twelve of the 100 clusters have attachments. 89 of the 100 representatives are individuals.

*Projected holdout occurrences.* Three projections, all **assumptions** that the holdout is as dense as dev30:

- **Low:** 5.75 per comment for the 96 other comments, plus the long letters at the review's 63 / 12 annotated pages = 5.25 per page: 96 × 5.75 + 49 × 5.25 = 552 + 257 = **about 810**.
- **Central:** 10.8 per page-equivalent overall: 89.5 × 10.8 = **about 970**.
- **High:** 18.2 per pe for the other comments, plus the letters at the technical letter's 138 / 11 annotated pages = 12.5 per page: 40.4 × 18.2 + 49 × 12.5 = 735 + 613 = **about 1,350**.

So the holdout prefix likely holds **about 800 to 1,350 occurrences**, 5 to 9 times v0.2's 150 (810 / 150 = 5.4; 1,350 / 150 = 9.0). Which density the long letters have is the largest single uncertainty: they are 49 of 89.5 page-equivalents.

*Is v0.2's minutes-per-page figure realistic?* Probably not. At 4 to 6 minutes a page, 89.5 pe takes 6.0 to 9.0 hours, which at 970 occurrences leaves 22 to 33 seconds for each occurrence's span, kind, normalized statement, issues, scope fields, evidence status and links. **Assumption (replacing 4 to 6 minutes a page):** pass 1 takes 2 minutes per page-equivalent to read, plus 1 to 2 minutes per occurrence. Pass 2 takes 0.25 to 0.5 minutes per occurrence (most are singletons). Pass 3 takes 0.5 to 1 minute per pair. None of these has been timed; the first holdout batch will time them (below).

| Stop after N clusters | Projected occurrences (low–high) | Pass 1 hours (low: 1 min/occ on the low count; high: 2 min/occ on the high count) | Pass 2 hours | Pass 3 hours (800-pair pool, §5.3) | Total hours |
|---:|---:|---:|---:|---:|---:|
| 30 | 380–650 | 7.9–23 | 1.6–5.4 | 6.7–13 | **16–42** |
| 40 | 460–890 | 9.9–32 | 1.9–7.4 | 6.7–13 | **19–52** |
| 75 | 670–1,250 | 14–45 | 2.8–10 | 6.7–13 | **23–68** |
| 100 | 810–1,350 | 16.5–48 | 3.4–11 | 6.7–13 | **27–72** |

The spike window is about 1 to 2 weeks (SiLab §7.4). Whether one person can annotate the full 100 depends on hours the lead can give, which this design can't know. As an **assumption**, if the lead can give about 15 to 20 hours, the 100-cluster prefix doesn't fit even at the low end (27 hours), and 30 clusters fits only at the low end (16 hours).

**Pre-registered stopping points (§3.2 stopping rule; confirmed 2026-12-08, §10 item 11).** The lead annotates in split order and may stop only at the end of a day's batch. The stopping decision may use elapsed time and the counts of gold units below. It may never use any model output or score, which is why it stays valid as a random prefix.

| Stop | After | Why this point | What can be gate-counting |
|---|---|---|---|
| **Floor** | 30 clusters | The smallest prefix that can meet the 30-comment distinct-unit floor for extraction, attribution and validity (§8.1). Below 30, those rows can only be DIRECTIONAL | Extraction recall and precision, source attribution and output validity: counts are met far above their minimums (about 380 to 650 occurrences against ≥ 100). Equivalence and conflict rows: almost certainly DIRECTIONAL |
| **Target** | 75 clusters | Where the equivalence row's 15-group floor becomes plausible. Dev30 had 6 multi-member groups in 30 clusters; **assuming** groups grow in proportion to clusters, 15 groups need about 15 × 30 / 6 = 75 | The above, plus canonical equivalence precision if ≥ 15 gold groups and ≥ 15 predicted clusters turn up. Retrieval recall likely (§8.1) |
| Ceiling | 100 clusters | The marked prefix (§3.2 step 5) | As at 75, with more room |

**Check after the first batch.** After the first batch that reaches order 20 (it includes the first two long letters), the lead records hours spent and occurrences produced. Claude (chat) then re-projects the three stopping points with measured rates, replacing the assumptions above. The lead picks the stop (floor, target or ceiling) at that point, from time alone, and records it before continuing. The pick can be lowered later at the end of a batch, never raised past the recorded pick. **AM-05's conflict minimum is not reachable by adding clusters alone** (§8.1); no stopping point is chosen for it.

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

Predicted occurrences are mapped to gold through the AM-02 matching (§6.1). Unmatched predictions are extraction errors and aren't pair-labeled. The pool is deduplicated and shuffled, and annotators never see which variant proposed a pair. ~~A dual-labeled sample of at least 100 pairs measures κ (AM-03). The rest is labeled by one annotator and reviewed by the other.~~ *(v0.3: one annotator, ADR 0019; see "Who labels" below.)*

~~Estimated size: about 150 gold occurrences in about 110 groups over about 10 issues gives roughly 250 to 300 within-issue group pairs, plus 150 to 300 from items 2 to 5.~~ *(v0.3: replaced below.)*

#### 5.3.1 Why items 1 to 5 can't all be exhaustive (v0.3)

**Dev30 pool sizes** (`dev30/pairs.json`, FR-7 pairing, group pairs):

| Stratum | Pool | Drawn | Labeled conflicts (both labelers) |
|---|---:|---:|---|
| Recommendation pairs, all issues, cross-comment | 2,351 | 195 (173 cross-issue, 22 within-issue) | 1 `DIRECT_CONFLICT`, a within-issue pair; none among the 173 cross-issue pairs |
| Within-issue claim pairs, cross-comment | 3,140 | 195 | 1 `DIRECT_CONFLICT` |
| Cross-issue claim pairs | 25,229 | 10 | 0 |
| Same-comment pairs | 7,566 | dropped | |

Without same-comment and cross-issue claim pairs, dev30's pool is 2,351 + 3,140 = **5,491** pairs from 349 groups.

**Holdout projection.** Within-issue pairs grow with the square of the number of groups. **Assuming** the holdout has dev30's ratio of groups to occurrences (349 / 362 = 0.964) and a similar spread over issues, the 100-cluster prefix's 810 to 1,350 occurrences give 780 to 1,300 groups, and a pool (2.2 to 3.7 times dev30's groups, squared) of **5.0 to 13.9 times 5,491, about 27,000 to 76,000 pairs** (central, at 970 occurrences: 7.1 × 5,491 ≈ 39,000). Item 1 alone (within-issue pairs of both kinds) is smaller, but still roughly 17,000 to 47,000. Item 2 at the largest K tested (50) is up to about 50 candidates per group, tens of thousands more. v0.2 planned 400 to 600 pairs.

**Labeling budget (Assumption).** At 0.5 to 1 minute per pair, one person labels 800 pairs in 6.7 to 13 hours. This design proposes **800 pairs** as the pass 3 budget at the 100-cluster ceiling, and scales strata S3 and S4 below by N / 100 at an earlier stop.

#### 5.3.2 Strata (confirmed 2026-12-08, §10 item 12)

The pool is the union of items 1 to 5, same-kind group pairs only, **same-comment pairs dropped** (as on dev; equivalence inside a comment is handled by pass 1 restatements). A predicted pair whose two ends map into **one** gold group needs no label: pass 2 already makes it `EQUIVALENT`. Every remaining pair is assigned to exactly **one** stratum, the first that contains it in the order below, so each pair has one sampling weight. Pool sizes are counted after that assignment.

| Stratum | Contents (from §5.3 items) | Draw | Weight |
|---|---|---|---|
| **S1: gate denominators** | Item 3 for **variant C**: every predicted merged pair across gold groups and every predicted `DIRECT_CONFLICT` and `PARTIAL_OR_QUALIFIED_CONFLICT`; plus item 5, every flagged pair | **All** (exhaustive) | 1 |
| **S2: other variants' predictions** | Item 3 for A, B and the ablations, not in S1; sub-strata by variant group (A, B, ablations) × predicted label (merge, conflict) | Up to 100, split evenly over sub-strata | pool / drawn |
| **S3: retrieval candidates** | Item 2 not in S1 or S2, by best rank across variants in bands 1–5, 6–10, 11–20, 21–50 | Up to 50 per band (200) | pool / drawn, per band |
| **S4: within-issue pairs** | Item 1 not in S1 to S3, by kind: recommendation, claim | Up to 250, split evenly (an unfilled share goes to the other kind, as in ADR 0021) | pool / drawn, per kind |
| **S5: cross-issue sample** | Item 4: random cross-issue same-kind pairs not in S1 to S4 | 50 (down from 100) | **Not weighted into any rate** (below) |

Draws are simple random samples without replacement with a recorded seed; every stratum's pool and draw are recorded, as in `pairs.json`. Total labels: S1 + up to 600.

**How items 1 to 5 interact with the cap.**

- **Item 3 (predicted merges and conflicts) stays exhaustive for C,** so every gate precision denominator is fully labeled and unweighted (§6.2). This is S1. If S1 is larger than 400 pairs, Claude Code stops and the lead decides whether to raise the budget, since S1 can't be sampled without making a gate precision an estimate. Other variants' predictions are sampled (S2); their precisions are estimates and never gate rows.
- **Item 5 (flagged pairs) stays exhaustive.** It is small and it is where a reader's eye found relationships.
- **Item 2 (top-K) is sampled by rank band.** Recall@K for K ∈ {5, 10, 20, 50} needs relevant pairs at every depth; bands keep each depth represented. Pairs already in S1 or S2 are counted there.
- **Item 1 (within-issue pairs) is sampled by kind,** half to recommendations (ADR 0021). Dev30's 2 conflicts were split evenly, one claim pair and one recommendation pair, each within a single issue.
- **Item 4 (cross-issue) can't enter a weighted rate.** Its pool is huge (dev30: 25,229 cross-issue claim pairs, so 10 drawn pairs carry a weight of about 2,500 each). One relevant pair found there would add about 2,500 to a recall denominator and swamp it; none found says little (0 of 10: Wilson upper bound 27.8%). It stays what §6.2 already calls it: a sensitivity bound, reported separately.

**Who labels (ADR 0019).** The lead labels the whole pool alone, shuffled, blind to variant and to stratum (the stratum would reveal the source). The self-checks in §4 apply: every positive label is re-read at the end, and 50 seeded pairs are labeled twice. There is no holdout κ between people, and the gate report says so (§9). Claude doesn't label holdout pairs, not even as a second reader.

**Counting unit for conflicts.** Pass 3 labels **group pairs**. A docket-wide disagreement (everyone who supports the rule against everyone who opposes it) is one or a few group pairs, however many comments sit in each group. That is likely why dev30's conflicts were rare per pair. AM-05's "≥ 30 genuine conflicts" is counted in **labeled group pairs**, not expanded occurrence pairs: expanding would reach 30 from one disagreement and add no information (§6.3, merges come in blocks).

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

**Rates from sampled strata (v0.3; confirmed 2026-12-08, §10 item 13).** With the §5.3.2 strata, a pair-level metric is weighted only when its denominator reaches into a sampled stratum:

| Metric family | Denominator | Comes from | Weighted? |
|---|---|---|---|
| Canonical equivalence precision, direct-conflict precision (C) | C's predictions | S1, exhaustive | **No.** Exact counts, as in v0.2 |
| Precision for A, B and ablations | their predictions | S1 overlap + S2 | Yes; never a gate row |
| Pooled retrieval Recall@K, canonical recall, conflict coverage floor, relationship recall, per-label recall | gold relevant pairs | S1 (weight 1), S2 to S4 (pool / drawn) | **Yes**, plus within-group equivalent pairs from pass 2 at weight 1 |
| Classification P, R, F1 on gold pairs (conditional) | labeled pairs | S1 to S4 | Yes |

Each labeled pair *i* in stratum *h* carries w_i = N_h / n_h (pool ÷ drawn; 1 in S1 and for pass 2 pairs). A weighted rate is R̂ = Σ w_i y_i ÷ Σ w_i over the pairs in its denominator. The gate report gives, for every weighted rate: the raw labeled x and n, the weighted numerator and denominator, each stratum's N_h and n_h, and R̂. A stratum with a positive pool and no draw makes the rate undefined for that stratum's share; the report says so instead of dropping it silently.

**Minimum counts use raw labeled items, never weighted estimates.** "≥ 30 genuine conflicts" means 30 group pairs the lead labeled as a conflict, not a weighted projection of how many exist. The same goes for every §8.1 minimum and distinct-unit floor.

**Rarity of conflicts, reported as a finding.** The gate report states the weighted estimate of genuine conflicts among the eligible holdout pairs (S1 to S4 universe), with its interval, and conflicts per labeled pair. On dev30 (Claude labels, development only): 2 conflicts in 400 labeled pairs (0.5%; Wilson 95% 0.14% to 1.8%). One sat in each stratum, so the weighted estimate is 1 / 195 × 2,351 + 1 / 195 × 3,140 ≈ 12 + 16 = **about 28** conflict pairs in the 5,491-pair pool. Each stratum's Wilson 95% interval for 1 / 195 is 0.09% to 2.8%, about 2 to 67 in the recommendation pool and 3 to 89 in the within-issue claim pool. Adding those bounds (about 5 to 156) gives a crude, conservative range, not a proper interval for the total.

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

**Weighted rates (v0.3).** For a rate from sampled strata (§6.2), replace V_dep with its weighted, linearized form and let the sampling weights and the dependence enter the effective size together:

- e_i = w_i (y_i − R̂).
- V_dep,w = J/(J−1) · Σ_i Σ_i′ 1[i and i′ share a unit label] · e_i · e_i′ ÷ (Σ_i w_i)².
- n_eff = R̂(1 − R̂) / V_dep,w, capped at the raw labeled n (weighting never adds information).
- **Fallbacks:** when R̂ is 0 or 1, n_eff = min(J, n_Kish), where n_Kish = (Σ w_i)² / Σ w_i²; when J < 10, n_eff = min(n_eff, J) and the metric is flagged **few units**, as above.
- **Bootstrap:** resample comment units within the §3.2 strata as above; each pair keeps its sampling weight, multiplied by its draw counts. Strata of the pair pool aren't redrawn.
- The verdict uses the adjusted Wilson interval at this n_eff (§8.2), unchanged otherwise. Unweighted rates (w_i = 1) reduce exactly to the v0.2 formulas.

**Fixed in advance.** The unit labels, the DEFF rule and its fallbacks, the 25% concentration threshold, B, the strata and the seed rule are fixed by this design. *(v0.3: so are the §5.3.2 pair strata, their caps and draw rule, and the weighted variance above.)* None of them is tuned after holdout scoring.

---

## 7. Agreement gates before scaling (AM-03)

After Task 10 and again after dev annotation: pair κ ≥ 0.6 and pass-1 span F1 ≥ 0.70 (the F1 threshold is proposed in the rubric). Below either, revise the rubric on dev and re-pilot. Report κ with its interval. Below about 50 pairs it's a check, not a verdict.

**v0.3: both checks were run between two Claude models, not people (ADRs 0018 to 0020).** On dev30 (rubric v1): pass 1 span F1 578 / 694 = 0.833 (≥ 0.70); pass 3 κ 0.698 (95% CI 0.585 to 0.810, n = 400; raw agreement 376 / 400), at or above 0.6. The interval is too narrow, since pairs share groups (AM-11). The κ rests on a sample with very few positives: 2 conflict pairs and 30 to 31 `RELATED_COMPATIBLE` pairs out of 400. These show that Claude applies the rubric consistently; they say nothing about agreement between people, and no check of that kind is run in the spike (ADR 0019). Rubric v1.1's one change (ADR 0021) has been applied only in the adjudication of one dev comment (-0313); no full annotation pass has used v1.1 yet.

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

**v0.3: the one revision window is now** (dev annotation is done; holdout annotation hasn't started). Dev30 evidence, row by row, assuming the holdout behaves like dev30:

| Row | Dev30 evidence | Reachable? | Recommendation |
|---|---|---|---|
| Extraction, attribution, validity | 362 occurrences from 30 comments | Yes, from the 30-cluster floor (§4) | Keep. Expect a **concentrated** flag: at 30 clusters, the three long letters hold 42 of 48.7 page-equivalents |
| Canonical equivalence | 41 equivalent pairs in 6 multi-member groups; 36 of the 41 from one 9-member group (C(9,2) = 36). Pass 2 merged 19 of 362 occurrences | Pair count yes; the 15-group floor only around 75 clusters (§4) | Keep. The floor is doing its job: without it, one support group would meet ≥ 50 pairs alone |
| Retrieval recall | 30 to 31 `RELATED_COMPATIBLE` pairs and 2 conflicts in 400 sampled pairs | Plausible | Keep |
| Direct-conflict precision | 2 conflicts in 400 labeled pairs (0.5%) | **Unlikely** (below) | Keep the AM-05 minimum (it is Decided); report under the rules below |

The lead decided on 2026-12-08, before holdout annotation, to keep every floor unchanged (§10 item 14). This window is now closed.

**Is AM-05's conflict minimum reachable?** Probably not by sampling, and only possibly by prediction.

- **By the sampled strata:** at dev30's rate of 2 per 400 labeled pairs, the 600 sampled pairs of S2 to S5 would hold about 3 conflicts (Wilson range for 2 / 400 applied to 600: about 1 to 11). Thirty conflicts at 0.5% would need about 30 / 0.005 = 6,000 labeled pairs, 7.5 times the budget.
- **By S1 and item 5:** S1 holds every pair C predicts as a conflict, plus every flagged pair, so it is enriched. The count reaches 30 only if C predicts well over 30 conflicts and most are genuine, or readers flag many. Nothing measured on dev says whether that happens: no variant has run yet.
- **What exists to find:** dev30's weighted estimate is about 28 conflict group pairs in its pool, with a crude range of about 5 to 156 (§6.2). So the holdout may hold 30 or more, but the design can't promise to label them.

**What the gate can claim if fewer than 30 are labeled** (the v0.2 rules, made explicit):

- Direct-conflict precision is **DIRECTIONAL**, written with its observed reading and the count, for example "DIRECTIONAL (observed met; 11 genuine conflicts labeled, endpoints in 9 comments)". §8.3's NARROW and "mixed" rules apply as written, and §8.3's "no expected outcome" still holds.
- It can still be **FAILS**. Precision's denominator is C's predicted conflicts (S1, exact), so an adjusted upper bound below 90% is a clear failure at any n.
- The report adds the rarity finding (§6.2): conflicts per labeled pair and the weighted estimate of how many exist, with intervals. It may say "genuine conflicts were rare in this docket's eligible pairs (x of n labeled; estimated X, interval L to U)". It may not say that conflict detection works or doesn't, beyond FAILS.
- It doesn't borrow conflicts from the challenge set, synthetic cases or dev (§1, separate streams).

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
- **Reference labels and reliability (v0.3; ADRs 0019, 0020, 0021).** Stated plainly near the top, and attached to every rate that depends on reference labels:
  - "The holdout reference labels come from **one person** (the project lead), under rubric v1.1 and issue list v1, with **no adjudication between people**."
  - "The rubric's reliability was checked **only between two Claude models**, on development comments, which probably agree more than people would. Agreement between people wasn't measured."
  - "**Development annotations were made by Claude**, not people, and were used to choose prompts, thresholds and the model; they are Claude's reading of the rubric."
  - The same-person consistency figures and the changes from the positive review (§4).
  - Annotation time measured on the holdout, and which stopping point was chosen and when (§4).
- **Pass 3 sampling (v0.3):** every stratum's pool and draw, the seed, and for every weighted rate the raw and weighted numerator and denominator (§6.2). "Pooled recall" is labeled as estimated from a stratified sample.

---

## 10. Decisions (confirmed by the lead, 2026-12-01; item 8 on 2026-12-02; items 9 to 16 on 2026-12-08)

1. **Register entries marked Decided:** DS-02, DS-03, AM-01 to AM-09, TX-01 to TX-07, MI-06 and MI-07. ADR 0008 and ADR 0010 are Accepted.
2. **Task 10 is reordered** so the split is locked first (§3.1), and the pilot comments come from dev.
3. **Holdout annotation is sequential** (§3.3, option a; *replaced by item 9 on 2026-12-08*): prompt and threshold work finishes on dev and every config is frozen before holdout annotation starts. This is the safe choice whichever annotator ends up reviewing model output. Switching to parallel needs a recorded decision before holdout annotation.
4. **The 60% holdout share** (§3.2), the annotated sample sizes (§3.2 step 5), and the proposed minimums and coverage floor (§6.2, §8.1) are adopted.
5. **No expected outcome** (§8.3). This replaces v0's "expected NARROW reading", which belonged to the first docket.
6. ~~**Still open:** Task 9a (keep it, or fold it into dev annotation).~~ **Closed 2026-12-08 (lead), not run:** its outputs came from elsewhere. Rubric findings came from the Claude pilot and dev annotation (ADRs 0018 to 0021), prompts v0 come from step 5, and its pairwise vs whole-list question is ablation 3 (§5.2). The Bedrock housekeeping is done (2026-12-02): D-05 Decided, MI-04 moot, MI-01 unblocked.
7. **The 117-unique correction for ADR 0015 is moot:** ADR 0016 supersedes ADR 0015.
8. **Dependence and confidence (v0.2, confirmed 2026-12-02; AM-11).** Items within a comment, pairs sharing an endpoint, and pairs in one predicted cluster are not independent. Verdicts use a Wilson interval at a design-effect-adjusted effective size, with a cluster bootstrap as a sensitivity check and concentration figures for every metric (§6.3). Each metric is reported with separate count, observed and statistical readings; the gate decides on observed acceptance, and every MEETS states whether it is confirmed or only compatible (§8.2). Distinct-unit floors join the minimum counts (§8.1).


### v0.3 (2026-12-08): already decided, now reflected

- ADR 0019: rubric v1 frozen without agreement between people; no annotation timing; the lead annotates the holdout alone, as time allows (§4 steps 3, 6, 8; §5.3; §7; §9).
- ADR 0020: Claude annotated `dev30`; dev annotations are not gold (§4 step 4; §9).
- ADR 0021: rubric v1.1, and the dev pass 3 cap with strata and recorded pools (§4 step 4; §5.3.1).
- **Holdout annotation uses rubric v1.1** (ADR 0021; rubric header). Confirmed by this design. The holdout's records carry `rubric_version` v1.1 and its hash, and the rubric doesn't change once the first holdout comment is read; a later change would mean re-annotating what came before it.

### v0.3: confirmed by the lead, 2026-12-08 (ADR 0022)

9. **Parallel holdout annotation, option (b)** (§3.3), replacing item 3: after reading holdout comments, the lead doesn't review dev model output, approve prompt or threshold changes on the basis of output, or suggest prompt changes.
10. **Self-check in place of adjudication** (§4): positive review at the end of passes 2 and 3; 50 pass 3 pairs labeled twice.
11. **Stopping points** (§4): floor 30, target 75, ceiling 100 clusters; time measured after the batch that reaches order 20, a stop picked then from time alone and recorded; never raised later.
12. **Stratified pass 3 pool** (§5.3.2): strata S1 to S5, a budget of S1 plus 600, S1 exhaustive, S5 cut to 50. This changes how AM-04 (Decided) is applied on the holdout; the register's AM-04 entry carries the same note.
13. **Weighted rates** (§6.2, §6.3): pool ÷ drawn weights for recall-type rates; precision for C stays exact; minimums count raw labels; the weighted variance and fallbacks fixed in advance.
14. **Distinct-unit floors** (§8.1): kept unchanged. This was the one window to revise them, and it is now closed.
15. **Conflict counting unit** (§5.3.2): AM-05's ≥ 30 genuine conflicts counts labeled group pairs. This sets how AM-05 (Decided) is applied; the register's AM-05 entry carries the same note.
16. **Annotation-time assumptions** (§4): replace 4 to 6 minutes a page with 2 minutes per page-equivalent plus 1 to 2 minutes per occurrence (pass 1), 0.25 to 0.5 minutes per occurrence (pass 2) and 0.5 to 1 minute per pair (pass 3), until the first holdout batch measures them.

*(Done 2026-12-08 by Claude Code: the strata of dev30's 2 conflict pairs, reported from the gitignored labels by pair ID only, are used in §5.3.1 and §6.2; the register's A-05, AM-04 and AM-05 entries are updated; ADR 0022 records items 9 to 16.)*

**Frozen as v1 on 2026-12-08** (lead), with §10 item 6 closed. Step 5 and holdout annotation may start; holdout annotation also needs spec 006 to support holdout sets.
