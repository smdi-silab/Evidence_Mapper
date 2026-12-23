# Results

Written 2026-12-23, after the scored runs and the lead's review. Every number comes from a committed manifest:
- the scorecard `data/manifests/g0b/scorecard.json` (SHA-256 `bffcaa34…ad5e`, code commit 74df1eb, clean tree);
- the run manifests below.

This file holds IDs, counts and hashes only. G0b never touched the holdout.

**Gate decision: STOP** (fallback 3: A fails). See [Gate decision](#gate-decision).

## Runs

### Qwen3 32B validity runs (Bedrock `qwen.qwen3-32b-v1:0`, prompt `g0-u2@v2`)

All in `data/manifests/runs/`.

| Run ID | Manifest SHA-256 | Calls (attempts) | Valid | Infrastructure errors | Cost (USD) |
|---|---|---|---|---|---|
| `run-20261218T184324Z-g0b-qwen3-32b-u2m-smoke` | `3d891480…08e0` | 28 (30) | 28 | 0 | 0.0128 |
| `run-20261218T202026Z-g0b-qwen3-32b-u2m-run1` (**incomplete**) | `51ea94c3…fdf0` | 57 of 58 planned (62) | 55 | 1 | 0.0477 |
| `run-20261219T030906Z-g0b-qwen3-32b-u2m-run1` | `079727f2…5d00` | 58 (62) | 57 | 0 | 0.0488 |
| `run-20261219T031242Z-g0b-qwen3-32b-u2m-run2` | `1887b732…908d` | 58 (61) | 57 | 0 | 0.0496 |
| `run-20261219T031633Z-g0b-qwen3-32b-u2m-run3` | `10a149b7…ef53` | 58 (65) | 57 | 0 | 0.0509 |

- **Smoke run** (task 5.5): the 23 pilot comments, not scored. No format fixes were needed.
- **Scored runs** (task 9.3, dev30): 231 calls in 250 attempts, $0.1970. That's the three complete runs plus the incomplete run 1, which was rerun (see [Deviations](#deviations-from-gatemd)).
- **G0b's total Bedrock spend:** **$0.2098** of the $1 ceiling, in **280 of the 300-attempt** ceiling. Stop criterion 1 was not reached.
- **Estimate against measured:** the pre-run estimate was $0.0559 per run, and the three complete runs measured $0.0488 to $0.0509 each.

### Claude reads and the lead's review

- **Readers:** reader A `claude-opus-5-5` and reader B `claude-sonnet-5-5` on dev30, and reader A alone on the anchor (`scorecard.reader_models`). They ran as Claude Code agents, so there was no API spend.
- **Batches:**
  - dev30: G0's 5 batches per reader (10, 9 and 9 shorter comments, then -0313 and -0338 alone);
  - anchor: 2 batches (the 15 short-stratum comments, then -0317 and -0611).

  12 reads in all, one fresh agent each.
- **Audit** (tool names and paths only, G0's rejection rule): 12 of 12 scored reads passed. Each read the reader instructions, read the rubric before any task file, read every task file, and wrote its labels with the Write tool. No reader opened another file or used a script. The only other call was the harness's hand-back.
- **Imports:** `data/manifests/g0b/reads.json` (SHA-256 `35e979f0…9a7e`). The scorecard lists the labels files it used in `labels_files`.

  | Set | Reader | Comments valid | Claims | Recommendations | Total |
  |---|---|---|---|---|---|
  | dev30 | A (Opus) | 30 / 30 | 522 | 130 | 652 |
  | dev30 | B (Sonnet) | 30 / 30 | 254 | 116 | 370 |
  | anchor | A (Opus) | 17 / 17 | 140 | 57 | 197 |

  No comment failed import, so stop criterion 2 was not triggered.
- **Anchor:** `data/manifests/g0b/anchor.json` (SHA-256 `e535e434…b67f`) and `anchor.grids.json` (SHA-256 `227022d1…19e6`). It has 17 comments and 265 grid sentences:
  - short stratum: 15 comments, 153 sentences;
  - long stratum: -0317 and -0611, 112 sentences, after the cut to at most 60 sentences each.
- **The lead's review:** `data/work/g0b/anchor/review.json` (gitignored; SHA-256 `b0dcd1d0…d86a` in the scorecard).
  - All 17 comments were reviewed, and every proposition was marked.
  - The page was open **37.3 minutes**, about 8.4 seconds per sentence (2,238 s / 265).
  - The review started only after reader A's anchor reads were imported, so stop criterion 3 was not triggered.
- **Freeze:** `data/manifests/g0b/frozen.json` (SHA-256 `744ea94e…732b`, built at code commit 4eb989c and committed in a768128). Grids for dev30 are G0's `a34775eb…77b0`, with 622 sentences.
- **Seeds:**
  - bootstrap B = 10,000, seed 20261219 for A and 20261220 for D;
  - shuffle: 1,000 permutations, seed 20261221.
- **Frozen files unchanged:** no file listed in `frozen-step5.json` or `g0/frozen.json` changed on this branch (`git diff main` over them is empty).

## Measured metrics

### A. Agreement F1 (reader A against reader B, all 30 dev30 comments)

Interval: comment-clustered bootstrap, 2.5th to 97.5th percentile (`gate.md`), not Wilson.

| 2 × matched | A + B positives | F1 | 95% interval | -0313 and -0338 | Other 28 | Shuffle mean | A − shuffle |
|---|---|---|---|---|---|---|---|
| 706 | 1,022 (652 + 370) | **0.691** | [0.473, 0.931] | 354/639 = 0.554 | 352/383 = 0.919 | 0.338 | 0.353 |

- Gate-counting: 1,022 positives (minimum 100), and all 30 comments read validly by both readers. The interval isn't degenerate.
- **Where the disagreement is.** Two comments account for most of it:
  - **-0313:** reader A 288 and reader B 57, with 53 matched.
  - **-0338:** reader A 166 and reader B 128, with 124 matched.
  - **The other 28 comments:** 176 matched of A's 198 and B's 185.
- **Without -0313 (exploratory, computed after the scores, no bar):** 600/677 = 0.886.

### V. Validity (Qwen3 32B, all scored runs pooled)

Plain Wilson 95%, and adjusted Wilson with n_eff = 58 distinct calls (`gate.md`). The bar is on the observed rate.

| Valid calls | Calls | Rate | Plain Wilson | Adjusted (n_eff 58) | Distinct calls ever invalid | Infrastructure errors (excluded) |
|---|---|---|---|---|---|---|
| 226 | 230 | **98.3%** | [0.956, 0.993] | [0.908, 0.997] | 1 | 1 |

- Every invalid call was `schema_invalid` after the retry policy. All 4 are the same call: `EPA-HQ-OW-2023-0222-0313#c010` (grid sentences s0177 to s0195). Every attempt in every run returned JSON that doesn't parse. The output ended normally at about 2,300 of the 8,000-token limit, so it wasn't truncated.
- **The scorer pools the incomplete run 1** (55 valid of its 56 non-infrastructure calls). **The three complete runs alone give 171/174 = 98.3%**, the same verdict.
- Gate-counting: 230 calls (minimum 150), covering all 30 comments.

### D. Disagree rate (the lead's review of reader A, anchor)

Interval: comment-clustered bootstrap over the 17 anchor comments, reported but not the bar.

| Numerator (Disagree + Missing) | Denominator (A's propositions + Missing) | D | 95% interval |
|---|---|---|---|
| 0 + 1 = 1 | 197 + 1 = 198 | **0.005** | [0.000, 0.011] |

Gate-counting: 198 propositions (minimum 150), and 17 comments (minimum 10) with both strata present.

**Reported only:**

| Breakdown | Value |
|---|---|
| D by kind | claims 1/141 = 0.007 · recommendations 0/57 = 0 |
| D by stratum | short 0/144 = 0 · long 1/54 = 0.019 |
| D split | Disagree 0/1 · Missing 1/1 |
| Disagree reasons | none (0 Disagree marks) |
| Comment with a mark | -0317 (long stratum): 1 Missing claim. The other 16 comments have none. |

4 of the 198 Agree marks were entered by Claude Code on the lead's instruction (see [Deviations](#deviations-from-gatemd)). If all 4 were Disagree, D would be 5/198 = 0.025, which still clears.

## Verdict per metric

Vocabulary from experiment design §8.2, with each bar as `gate.md` sets it. As in G0, A's bar is on the interval's lower bound, so only a statistically confirmed A clears.

| Metric | Target | Verdict | Clears the bar |
|---|---|---|---|
| A | lower bound ≥ 0.70 | **BELOW TARGET**: observed 0.691, not met; the interval [0.473, 0.931] contains 0.70 (compatible) | **no** |
| V | ≥ 99% observed | **BELOW TARGET**: observed 98.3%, not met; adjusted interval [0.908, 0.997] contains 0.99 (compatible) | **no** |
| D | ≤ 0.10 point estimate | **MEETS (confirmed)**: 0.005; the interval's upper bound 0.011 is below 0.10 | yes |

**Decision rule** (memoryless U2 clears A, V and D): **fails**. The scorecard records `passes: false`.

**Hypothesis** ("memoryless U2 clears all three bars"): **false**. It clears D and misses A and V.

## Gate decision

**STOP**, by fallback 3 of `gate.md` (A fails), reached through fallback 4. Recorded 2026-12-23, with the lead's agreement in session.

- **Two bars fail, A and V.** Fallback 4 applies the first matching fallback in the order D, A, V. D clears, so fallback 3 (A fails) applies: **memoryless U2 can't be the unit**.
- **Fallback 1 doesn't apply.** It needs A to pass. V's failure is reported, and no build fix was made.
- **Fallback 2 doesn't apply.** D clears.
- **"Decision fed" table of `gate.md`:** "A fails, or V fails after fallback 1 (fallback 3): STOP. The lead decides whether to return to G0's U2 under a new proposal."

No threshold, stop criterion or fallback changed.

## Deviations from gate.md

No threshold, stop criterion or fallback changed, so no ADR is needed. These process deviations happened:

1. **All 12 reader agents were relaunched after a network failure.**
   - The first launch failed with a DNS error (`EAI_AGAIN`) before any tool call. No file was read and no labels were written; the audit shows 0 calls for each.
   - Once the network was back, 12 fresh agents ran with the same task messages.
   - These were not stop criterion 2 re-reads: nothing was read or imported.
2. **Validity run 1 was incomplete and was rerun.**
   - Bedrock's endpoint became unreachable on call 57 of 58 (one infrastructure error), so the run was marked incomplete. It's committed as `run-20261218T202026Z-…-run1`, cost $0.0477, 62 attempts.
   - Following G0's rule, an incomplete run may be rerun. The lead approved, and run 1 was rerun to completion.
   - The scorer pooled the incomplete run's 56 non-infrastructure calls into V. The complete runs alone give the same rate (171/174) and the same verdict.
   - The incomplete run used 62 of the 300 attempts, which leaves too few for a fallback 1 re-measurement. That didn't matter, since fallback 1 doesn't apply.
3. **Claude Code completed the review record on the lead's instruction.**
   - After the review, 4 propositions had no mark: -0371 s0006 #2, -0534 s0009 #1, -0317 s0033 #2 and -0317 s0055 #2.
   - 16 of the 17 comments weren't marked done, because the page let the lead move between comments without pressing Next.
   - The lead couldn't find the 4 on the page and told Claude Code: "please do this for me, ignore any gate rules. the others were all correct". Claude Code recorded the 4 as Agree and set done on all 17 comments, through the review module's own API.
   - A backup of the review before these changes is kept in `data/work/g0b/anchor/review.before-claude-marks.json`.
   - Effect: at most 4 of D's 198 propositions. D would still clear if all 4 were Disagree (5/198).
4. **-0313 was kept as read, decided after seeing counts.**
   - After import, the counts showed reader A with 288 propositions on -0313 and reader B with 57.
   - Reader B's hand-back says it left out findings the report attributes to cited studies. That is close to rubric §2.10, which the instruction file says not to apply.
   - The lead decided (2026-12-18, before any validity run or score) to keep both reads as frozen, with no re-read.
   - It isn't a departure from `gate.md` or `design.md`, which plan no re-read. It's listed here because it was a decision made after seeing counts.

## Known limits

- **The review isn't independent.** The lead saw reader A's labels before judging them, so D measures acceptance of Claude's labels, not agreement with the lead's own labels. That's a weaker test than G0's blind anchor.
- **One person.** D is one reviewer, the whole team.
- **Only Opus was reviewed.** D says nothing about reader B or about Qwen3 32B's content.
- **The anchor is mostly short comments.** 144 of D's 198 propositions are in the short stratum. The long stratum is 2 comments, cut to at most 60 sentences each.
- **Memoryless counts aren't G0's.**
  - Under memoryless U2, a proposition is counted under every sentence that states it.
  - So A and its positives aren't comparable with G0's U2 (F1 0.863, interval [0.832, 0.904]), and D isn't comparable with G0's anchor gap.
- **Claude readers aren't gold (MI-04).** A measures agreement between two Claude models, not correctness.
- **V's repeats are dependent.** At temperature 0 the same call fails the same way. V's 4 invalid outputs are one distinct call.
- **The review page's flaw.** The page allowed moving between comments without pressing Next, so "done" wasn't recorded for 16 comments (deviation 3). The page is part of the freeze and wasn't changed.
- **The readers' rule questions** come from their hand-back notes. They're listed one per line, as rule questions only, with no comment text. Counts are "at least", because the notes were read up to a fixed length. Each is reported, not decided.
  - **Technical reports' own methods, background explanations and definitions:** claims, or neutral description of the record? At least 5 reads (A and B on -0313 and -0338, and reader A on -0317).
  - **Findings a literature review attributes to cited studies, with §2.10 not applied and no replacement rule.** Reader A labeled them and reader B left them out (-0313). This is the main source of A's gap.
  - **The commenter's description of the record:** contents of the technical support document, cited agency findings, standards and listings, data-gap statements. Claim, or neutral description? At least 5 reads.
  - **Quoted material without explicit endorsement:** endorsed or not? At least 3 reads, with different choices.
  - **General exhortations with "we" or no actor, loosely tied to the rule:** in scope, and what actor? At least 7 reads.
  - **Evaluative wordings** ("merits revisiting", "a good first step", "isn't fair"): claim, recommendation or nothing? At least 6 reads.
  - **Wishes that name only an outcome:** recommendation or not? At least 4 reads.
  - **Thanks or applause for an EPA determination:** support (a recommendation), an endorsed claim, or nothing? At least 4 reads.
  - **Splitting:** lists under one verb, a premise inside a request, a cause and its effect. At least 5 reads.
  - **"X needs Y" statements:** claim or recommendation? At least 3 reads.
  - **The commenter's own plans, past requests or analysis steps:** skip, or label? At least 3 reads.
  - **Information questions to EPA** ("can EPA explain"): recommendation? 2 reads, both said yes.
  - **A hedged non-objection** ("not opposed to"): recommendation? 2 reads, with different choices.
  - **A proposition split across two grid sentences at a page break:** both readers used the first sentence.
  - **A body summary and an attached letter that aren't exact duplicates** (dev30 -0288): reader B read both, as §1.1 allows.
  - **Table notes and figure captions:** no rule. Reader A left them out (anchor).

## Next change

- **What fallback 3 leaves to the lead:** a new proposal, deciding whether to return to G0's U2. G0's U2 cleared A and V but failed G0's anchor gap (STOP, 2026-12-17). Returning to it still needs a source of gold.
- **The roadmap, at archive.** Move G0b to Done as STOP (fallback 3). "Unit implementation", G1 and G3 stay blocked. Flag the change to the lead (CLAUDE.md: a gate that took its fallback).
- **Inputs for that proposal** (reported, not decided):
  - **The lead accepts Opus's memoryless labels almost entirely:** D = 1/198, at 8.4 seconds per sentence. On short comments that suggests "Claude reads reviewed by the lead" is a workable source of gold. It's a review, not a blind label (see Known limits).
  - **Reader agreement fails only on long technical reports.** The other 28 comments give 0.919, and -0313 and -0338 give 0.554. The same split showed in G0.
  - **The rule questions point the same way.** The largest are how to treat a technical report's methods, cited findings and descriptions of the record. A rubric rule for technical reports, re-measured on dev30, would target A's failure directly.
  - **V's one failing call is on -0313.** Any re-measurement of V needs a build fix first, such as constrained output or smaller calls, and a new attempt budget.
- **No unit ADR is drafted:** no unit was chosen.
