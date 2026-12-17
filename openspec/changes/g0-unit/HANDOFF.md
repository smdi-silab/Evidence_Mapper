# Handoff: g0-unit (G0, unit gate)

Written 2026-12-16 at the end of the explore session that scoped G0. Read this first, then re-read the files it cites from disk. This file holds counts and IDs only, no comment text (SP-01). Delete it, or fold it into `proposal.md` and `gate.md`, before the change is archived.

## Where things stand

**Updated 2026-12-16, in apply:**
- **Branch:** `feat/g0-unit`. Planning is complete and approved (proposal, gate, design, tasks; specs skipped).
- **Done (11/30):** 1.1 contamination-log entry; 1.2 architecture G0 section; 2.1 `g0` CLI group and `evaluation/g0/guard.py`; 2.2 `grid.py`; 2.3 dev30 grids committed (30 comments, 622 sentences, 168 passages; `data/manifests/g0/EPA-HQ-OW-2023-0222.v1.dev30.grids.json`, SHA-256 `a34775eb…77b0`); 2.4 anchor order committed (`data/manifests/g0/anchor.json`, SHA-256 `874ea66c…3b53`: 8 comments, 97 sentences; 11 eligible, 19 under 5 sentences; spares of 38, 180, 255 sentences); 3.1 reader instructions `docs/g0/reader-u1.md` to `reader-u4.md` and `lead-u2.md`; 3.2 `g0 tasks` and `evaluation/g0/tasks.py` (dev30 task files written for all four units: 30 each, 622 sentence units for U2 and U3, 168 passage units for U4; gitignored). 4.1 `reads.py` schemas and grid checks; 4.2 `labels_comment_result` and `comment_result` in `annotate/review.py` (`build_draft` now calls `comment_result`; still holdout-only); 4.3 `g0 import`.
- **Added by the lead after 2.4 (before any scored run):** `gate.md` stop criterion 3 now has a time cap: no replacement may bring the anchor above 360 grid sentences. Task 6.1 and design Decision 4 enforce it in `g0 anchor --replace`.
- **Choices made in apply:**
  - The guard lives in `guard.py` (not in design's module table).
  - The fresh set = the first 10 dev clusters in split order not in dev30 or task10 a to d (orders 32, 34, 36, 37, 39, 40, 41, 42, 43, 45).
  - Set arguments are full set IDs (`EPA-HQ-OW-2023-0222.v1.dev30`).
  - `g0 grid` refuses the pilot sets (design: pilot comments for `validity --smoke` only), so smoke runs build pilot grids in memory.
  - Manifests are written once: an identical rerun is left alone, and a different one is refused.
  - Task files wrap the text in `<comment_data id="<comment-id>">` blocks, the model client's data tag, escaped the same way (SP-02). U2 to U4 show each segment's header line, then one `[<unit-id>] text` line per unit, whitespace collapsed. `g0 tasks` refuses unless the rebuilt text and grid equal the committed grids file.
  - U1 readers write the existing `LabelsFile` (`annotate/review.py`): full pass 1 regions and fields by Label Studio control name, spans as exact quotes, `nth` counted from 0.
  - U2 to U4 output JSON as given in `docs/g0/reader-u2.md` to `reader-u4.md`: `{set_id, unit, comments: [{comment_id, units | labels}]}`. Task 4.1's schemas follow it.
  - U3 and U4 labels follow U2's assignment rules (the sentence stating the assertion; restatements once, at the fuller mention), so a U3 label equals "holds a U2 proposition of that kind", which is what gate.md's anchor projection assumes.
  - `g0 import` takes the file as `--labels <path>` (not in design's table). It keeps a copy at `data/work/g0/<set-id>/reads/<unit>/<reader>/<sha256[:16]>.json` and appends to `data/manifests/g0/reads.json` (one entry per file; not write-once). The same file again is "Unchanged"; a file holding a comment that already has a valid read for that unit and reader is refused, so only failed comments are re-read. It prints coverage per unit and reader, and flags comments that failed again after a re-read (stop criterion 2).
  - SP-01 in import messages: reader-chosen strings (unit-ID keys, comment IDs, U1 region keys, relation labels, field names, choice values) are echoed only when they are short tokens with no spaces (`reads.safe`); validation errors give field paths and error types, never values. U1 refuses offsets (quotes only) and the U1 annotator is `g0-u1-<reader>`, stamped with the current rubric version (v1.1; dev30's task manifest says v1).
  - `g0 import` doesn't check `frozen.json` yet: 5.5 adds that to every scored command.
- **Done 2026-12-17 (15/30):** 5.1 prompts `g0-u2@v1` to `g0-u4@v1` and list-shaped output schemas (`evaluation/g0/schemas.py`; lead: lists, so a repeated unit ID is detectable); 5.2 `validity.py` and `g0 validity`; 5.3 estimates (dev30 per run: U1 58 calls $0.1590, U2 58 $0.0557, U3 58 $0.0358, U4 58 $0.0272; 3 runs $0.8331); 5.4 smoke runs on the 23 pilot comments, budget $0.10 approved: U2 28/28 valid $0.0129, U3 28/28 $0.0088, U4 28/28 $0.0065, no retries, no format fixes. `freeze.py` and `g0 freeze` are committed (036e19b), but `frozen.json` is not written yet.
- **Choices made in apply (5.x):** smoke runs count toward G0's $5 and 1,200 attempts; `g0 validity` smoke runs take `<freeze-id>.pilot` (the four pilot sets); a complete scored (unit, run) is refused a second time, an incomplete one may be rerun; scored validity runs need a clean tree, so commit each run's manifest before the next; `g0 import` checks the freeze; seeds: bootstrap 20261217, shuffle 20261218.
- **Bedrock:** the `silab` AWS profile was missing on 2026-12-17 and the lead restored it. Bedrock commands run outside Claude Code's sandbox (the lead approved).
- **The freeze (5.5, 2026-12-17):** the lead read the three prompts; `data/manifests/g0/frozen.json` (SHA-256 `aae5a480…8369`, 19 files, code commit 642646b). Model output format (JSON vs a line format, short IDs) is noted as technical debt on the roadmap, out of G0.
- **Done 2026-12-17 (17/30):** 6.1 `anchor.py` and `g0 anchor`. Choices made in apply:
  - `g0 anchor` takes no set argument: it reads `anchor.json` (as `docs/g0/lead-u2.md` says) and checks the freeze and the grids hash.
  - `--replace <comment-id>` only makes the replacement, logs it in `lead.json` and exits. The next unused comment in `anchor.json`'s `order` replaces it, in the same position. When the anchor stops (a third replacement, over 360 sentences, or no comment left), the stop is recorded in `lead.json`, and `g0 anchor` refuses from then on.
  - `lead.json` holds the current anchor, propositions per (sentence, kind) with optional statements (300 characters at most), `done`, `seconds_open` per comment, replacements and the stop. It is bound to the hashes of `anchor.json` and the grids file, and written as soon as the page is served.
  - Time is counted while a comment is shown and the tab is visible, reported every 15 s (60 s at most per report).
  - The command refuses if any `data/manifests/g0/scorecard*.json` exists.
  - `anchor.complete(lead)` is what `g0 score` will check.
  - Manual check on dev30: the page served 8 comments and 97 sentence rows on 127.0.0.1, returned 403 without the token, and sent the CSP header. The empty `lead.json` it made was deleted. The clicks are tested over HTTP, but the page's JavaScript hasn't been run in a browser yet.
- **Done 2026-12-17 (21/30):** 7.1 to 7.4, `evaluation/g0/score.py` and `g0 score`. Choices made in apply:
  - **Bootstrap stratum:** the 30 comments are resampled as **one** stratum of `draws()`, as `gate.md` says ("resample the 30 comments with replacement"). Design Decision 6 now says so too (the lead agreed, 2026-12-17).
  - **Degenerate interval:** flagged when every comment with positives has the same 2·matched/n (the interval is then [p, p]), or when no comment has positives (no interval).
  - **Shuffle baseline:** reader B's per-unit count vectors are permuted across each comment's grid units (empty units included); the mean pooled F1 over 1,000 permutations.
  - **Stop criterion 2 in scoring:** a (unit, reader) with more than 2 comments failed after a re-read makes that unit's A NOT_MEASURED. With 1 or 2, A is computed on the comments both readers read validly, and the floor (all 30) makes it DIRECTIONAL.
  - **"Every read imported":** `g0 score` refuses while any comment is unread or failed without its re-read; a comment that failed its re-read counts as settled.
  - **A stopped anchor:** `g0 score` runs (the anchor can never be complete, and blindness no longer matters), with G NOT_MEASURED for every unit (fallback 3). Otherwise it refuses until `anchor.complete`.
  - **G's floor:** every comment of the current anchor (at least 8) read validly by both readers; minimum 30 lead positives on the unit's grid. U1's G is U2's.
  - **V:** pooled over the unit's scored runs on the set (phase `g0`); NOT_MEASURED with no run, DIRECTIONAL under 150 calls or with no complete run. Distinct failing calls come from `data/work/runs/<run-id>/g0-outputs.json` when present.
  - **R1 to R3:** main spans only (not restatements). The adjudicated occurrences file is checked against the committed `adjudication.json` hash; occurrences on no task segment are counted as `unmapped`, and those overlapping no grid unit as `unplaced`.
  - The scorecard records each unit's A, V and G `clears` and `finest_clearing_unit` (the decision rule applied mechanically). The GO/NARROW/STOP mapping is left to `results.md`.
  - `score.py` and `cli.py` aren't in `frozen.json` (only the scoring parameters are), as design Decision 7 lists.
- **The anchor (9.1) is labeled:** the lead labeled it on 2026-12-17: 8 of 8 comments done, 65 propositions, about 11 minutes open, no replacements, not stopped. Done (9.1, 2026-12-17): the lead confirmed the page's tracked time is right (10.7 minutes open over the 8 comments, against the 45 to 60 minute estimate) and that no Claude or model output was seen before or while labeling. No replacements; stop criterion 3 not triggered. 65 lead propositions at U2, so G's minimum of 30 lead positives is met at U2 (U3 and U4 counts depend on the projection).
- **Done 2026-12-17 (22/30):** 8.1, `tests/g0/test_g0_dry_run.py`. It runs grid, anchor order, tasks (U1 to U4), freeze, anchor clicks over HTTP, fake readers answering from their task files only, import, validity (4 units × 3 runs on `models/fake.py`) and score, from start to finish. It also checks that no committed file or terminal output holds comment text or reader statements. CI commands passed locally (796 tests with the `embed` extra). Without that extra, 2 tests in `tests/test_runs_chain.py` fail on `numpy`: they run only when the gitignored challenge set is present, which it isn't in CI (d1b852c). They aren't G0's.
- **2026-12-17:** the lead reviewed the branch (8.1) and approved the $5 Bedrock budget for 9.4.
- **9.2 and 9.3, in progress (2026-12-17):** batches (IDs in `data/work/g0/<set>/batches.json`): the 28 shorter comments in grid order as batches 1 to 3 (10, 9, 9), and -0313 and -0338 as batches 4 and 5. One fresh agent per (unit, reader, batch): 40 in all. Each agent got a task message naming its instruction file, the rubric, (U1) the issue list and its task files, and the one output path, `data/work/g0/<set>/labels/<unit>/<reader>/batch<n>.json`. Agents reported model IDs: reader A `claude-opus-5-5`, reader B `claude-sonnet-5-5`.
  - **U2:** imported, 30/30 valid for each reader, no failures.
  - **Reader deviations (self-reported, U2):** reader B batch 3 ran one Bash command (`grep` of the rubric's heading lines and `wc -c` of its 9 task files); reader A batch 2 ran one no-op `echo`. Neither opened a file outside its list or saw another reader's labels or any model output, so blindness holds. To report in `results.md`.
- **U3 rejected reads (rule set before any labels were seen, on process only):** a read is rejected if a required input wasn't read, or if its labels weren't written by the agent itself with the Write tool. Checked against each agent's tool calls (tool names and paths only). Rejected unread, kept in `labels/rejected/`: U3 B batch 5 (-0338; labels written by a Python script through Bash, rubric not read; self-reported) and U3 B batch 4 (-0313; rubric not read; not self-reported, found in the audit). Each re-read once by a fresh agent with stricter wording (read the rubric first, no scripts, Write tool only). The same wording was added to every U1 and U4 task message before launch. Not import failures, so they aren't stop criterion 2's re-reads.
- **Known limit, from U3 A batch 4 (-0313):** reader-u2 to u4 name only rubric §1.1, §1.2, §2.1 to §2.3 (and §2.5 for U2), but U1 readers follow all of §2, including §2.10 (v1.1, literature reviews: findings attributed to cited studies). -0313 is the comment that rule was written for (the rubric's change log names it). So U1 and U2 to U4 differ on -0313's literature-review sentences. Within a unit both readers have the same instructions, so A is comparable; across units on -0313 it isn't like for like. The instructions are frozen; report in results.md. The agent also saw the whole rubric in one Read (the rubric is an allowed input).
- Further minor Bash greps of rubric headings: U3 B batches 1 and 2 (self-reported).
- **The lead's decision on -0313 (2026-12-17, after the U2 and U3 imports, whose counts showed U2 A 264 against B 80 claims on -0313):** keep the frozen instruction text and re-read -0313 at U2 to U4, both readers, with an explicit note to apply only the rubric sections the instruction file names (so neither reader applies §2.10). Recorded as a deviation for `results.md` (a re-read decided after seeing import counts), with the U1 vs U2 to U4 difference on §2.10 as a known limit. Mechanics: `g0 import --supersede lead-2026-12-17-0313-named-sections` (new option, 5a632f2) replaces the imported U2 and U3 -0313 reads and records it; the original U4 -0313 reads were never imported (`labels/rejected/u4-*-batch4.superseded-0313.json`). Re-reads write `labels/<unit>/<reader>/batch4r.json`.
- **U1:** reader A 30/30 valid; reader B 29/30: -0313 failed import (an unknown control, `secondary_note`), re-read once by a fresh agent (stop criterion 2's re-read).
- **Usage limit:** the Claude 5-hour limit was hit at about 14:30 ET while the U1 readers ran. All ten had already written their files (checked by the audit); they failed at hand-back only.
- **9.4 done:** 12 scored validity runs on dev30, all complete, no infrastructure errors. Valid calls: U1 52, 52, 53 of 58 (157/174); U2 58, 58, 57 (173/174); U3 58, 57, 58 (173/174); U4 58, 58, 58 (174/174). G0's spend, smoke runs included, about $0.62 of $5; about 840 of 1,200 attempts. Run IDs and costs are in the 12 manifests (`run-20261217T19*-g0-qwen3-32b-u*-run*`).
- **-0313 re-reads done (2026-12-17):** every re-read passed the audit and was imported. U2 A and B and U3 A and B with `--supersede lead-2026-12-17-0313-named-sections`; U4 A and B as first imports; U1 B's stop-criterion-2 re-read imported valid. Minor deviations: one no-op `echo` each by U3 A and U4 B (self-reported). U3 B's first -0313 re-read (labels written by a Python script through Bash, self-reported) was set aside unread as `labels/rejected/u3-b-batch4r.script-written.json`. It was re-read once more by a fresh Sonnet agent told to use no Bash or program at all (`batch4s.json`); that read used only Read and Write. Not an import failure, so not a stop-criterion-2 re-read.
- **9.2 and 9.3 done (2026-12-17):** `reads.json` shows 30/30 valid per unit per reader. One import failure in all (U1 B -0313), fixed by its one re-read; stop criterion 2 not triggered for any unit.
- **Next (superseded):** the lead reviews the branch before any scored run. Then 9.1's bookkeeping (hours, blindness confirmed), 9.2 Claude reads, 9.3 import, and 9.4 Bedrock validity (budget approval first: estimate $0.8331 for 12 runs, task 5.3).
- **Tooling notes:** `uv` and `openspec` are in `~/.local/bin` (add it to `PATH`). Tests are in `pipeline/tests/g0/` and use the `ann_env` fixture.

*The original handoff from the explore session follows.*

- **Branch:** `feat/g0-unit` (from `main` at 1baca2f).
- **Next artifact (then):** `proposal.md`. All planning artifacts now exist.

## The G0 question (decided by the lead)

The roadmap's wording ("which unit do two readers agree on, and does output stay schema-valid") is replaced by:

> **Which is the finest unit that readers agree on, that a person agrees with, and that the pipeline model (Qwen3 32B on Bedrock, ADR 0023) can output validly?**

Why it was reworded: dev30 already shows Claude-against-Claude atomic agreement at span F1 578/694 = 0.833, above the 0.70 bar (`data/manifests/annotation/EPA-HQ-OW-2023-0222.v1.dev30/agreement.md`). Most disagreement is in two long letters: of the 98 occurrences only reader A found, 59 are in -0313 and 22 in -0338. Spike 1 failed on the model's output, not on reader agreement: extraction recall was 114/348 = 32.8%, and 11 of 64 holdout E1 calls were schema-invalid, all in long letters (`docs/gate-report.md` §3). The unmeasured parts are agreement between a person and Claude (gate report §2, limit 3) and model validity per unit.

## Decisions (all confirmed by the lead in the explore session)

1. **Candidate units, finest to coarsest:**
   - **U1 atomic:** AM-01 and rubric v1.1 as they stand. The reader draws spans.
   - **U2 sentence-anchored atomic:** boundaries are fixed sentences from the existing splitter (`sentences()` in `pipeline/src/evidence_mapper/extraction/baseline.py`). For each sentence the reader lists 0 to n propositions, each with a kind (claim or recommendation, SiLab §4.4) and a normalized statement. No span drawing. Keeps §4.4 and AM-01 semantics; would change rubric §2.4 (spans) and AM-02 (matching).
   - **U3 sentence:** one label per sentence (none, claim, recommendation, both). Breaks AM-01 (for example rubric A3, A5, A7).
   - **U4 passage:** paragraph or section; contains a claim, a recommendation or neither. Can't carry equivalence or conflict, so G3 and G5 would need redesigning.
2. **Readers:**
   - **Claude pair:** two Claude agents on different models (Opus and Sonnet, as in ADR 0020) read every unit on every G0 comment.
   - **Human anchor:** the lead labels **8 short dev30 comments, blind, at U2 only**. U2 is fixed in advance, not chosen after the Claude results. The lead must not see any Claude or model output for those comments before labeling.
   - **Qwen3 32B is not a reader.** It is used only for the validity measure.
3. **Data:** dev30 (`EPA-HQ-OW-2023-0222.v1.dev30`, 30 comments, listed in its `agreement.md`).
   - Reuse its U1 Claude agreement and its adjudicated occurrences (362). Rerun the U1 arm if the Claude reader model versions differ from those used on 2026-12-08. **That check is still to do.**
   - Exclude the 23 pilot comments (task10 a to d, mixed rubric versions v0.x).
   - Keep the roughly 91 never-annotated dev clusters for the fallback re-measure and for G1.
   - **Known bias:** the E1 prompt was tuned on dev30, which flatters U1 validity a little. Record it as a known limit.
4. **Metric (three axes):**
   - **Agreement:** F1 between the two Claude readers on positive units, kinds must match. Each unit is scored on its own grid: AM-02 matching for U1, segment identity for U2 to U4.
     - Report it minus a shuffle baseline (one reader's labels permuted within each comment), plus κ for U3 and U4.
     - Use comment-clustered bootstrap intervals, as in spec 009.
     - Report long letters (DS-03) separately as a breakdown, but the bar uses all 30 comments.
   - **Resolution lost:** no new reading. Project dev30's adjudicated atomic occurrences onto each grid and report:
     - the share of positive units holding 2 or more occurrences;
     - the share mixing a claim with a recommendation;
     - the share of occurrences crossing a unit boundary.
   - **Validity:** schema-valid Qwen3 32B calls ÷ all calls, per unit.
5. **Thresholds (accepted by the lead; they go in `gate.md`):**
   - **Agreement:** the lower bound of the comment-clustered 95% interval is at least **0.70**, on all 30 dev30 comments, long letters included. The lead accepted the strict version knowingly: U1's lower bound may fall below 0.70 because of the long letters.
   - **Validity:** at least **99%** of calls schema-valid, all runs pooled.
   - **Anchor gap:** the lead's F1 against Claude must be at least the Claude-against-Claude F1 minus **0.10**.
     - Both are point estimates on the same 8 comments, averaged over the two Claude readers.
     - Report them with their counts. No interval: 8 comments is too few.
6. **Decision rule:** choose the finest unit, in the order U1 < U2 < U3 < U4, that clears all three bars.
7. **Fallback (accepted by the lead):**
   - **Validity fails but agreement passes:** one build fix to the output (smaller calls, constrained output, or new output limits), then re-measure validity once. If it fails again, that unit is out.
   - **Agreement fails for U1, U2 and U3:** one rubric revision based on the dev disagreements, re-measured on 10 of the fresh dev clusters. If it still fails, pick U4 and narrow the product to an issue-tagged passage map with no propositions. That needs an ADR amending AM-01, and G3 and G5 are rewritten.
   - **Anchor gap fails:** STOP. Claude-made references can't be G1's gold. The other way forward is for the lead to label G1's reference themselves, priced first, as a new proposal, not inside G0.
8. **Holdout (`EPA-HQ-OW-2023-0222.v1.split1`, 217 holdout clusters):**
   - **Orders 1 to 20 are retired as a holdout.** They were scored once, and their aggregate diagnostics shaped iteration 2 (ADR 0028, gate report §9). They stay a regression set, always reported separately and never gate-counting.
   - **Orders 21 to 30 are retired.** Claude Code drafted them and they were withdrawn unreviewed.
   - **Orders 31 to 100 and the 117 unmarked clusters (187 in all) remain a valid holdout.**
   - **G0 itself never touches the holdout.**
   - **A `docs/contamination-log.md` entry records the retirement and its reason.** This becomes a task in this change.

## Proposed but not yet confirmed (ask the lead)

- **`skip_specs: true`** in `.openspec.yaml`. G0 only measures. Set it when writing `gate.md` if the lead agrees.
- **Bedrock budget of $5** for validity runs.
  - Basis: E1 over dev30 cost $0.0957 measured (353,467 input and 71,145 output tokens; `data/manifests/runs/run-20261209T202431Z-e1-qwen3-32b-v1-0-e1-v1.json`).
  - **Assumption:** per-sentence calls resend 2 to 3 times the context; 4 units × 3 runs.
  - Point out the cost before running (CLAUDE.md AWS rules).
- **Claude reader cost:** roughly 3 to 4 million input tokens (an estimate) for 2 readers × 3 new units (× 4 if U1 is rerun). It has no dollar figure yet. Price it with current rates if the readers run on the API.
- **Lead time:** about 2 to 2.5 h in total:
  - the anchor, 45 to 60 min (assumption: 5 to 10 seconds per sentence);
  - reviewing the artifacts, about 1 h;
  - reading the results, about 15 min.
- **`docs/roadmap.md`:** set G0's status to "in progress" in the commit with the proposal.

## Flags for later gates (not G0's to decide; mention in the proposal's consequences)

- G1 and G6 each plan a holdout check. Split the 187 remaining clusters into slices, one per gate, before G1, so repeated looks don't wear the holdout down.
- The docket has 3 conflict labels in 258 pairs (gate report Appendix A). G5 can't be tested on this holdout whatever G0 decides.
- If G0 picks anything other than U1, the roadmap's "Unit implementation" item needs an ADR. U3 and U4 amend AM-01. U2 amends AM-02 and the rubric's span rule (§2.4).

## What to cite in the proposal

- **Register:** AM-01, AM-02, AM-03, AM-06, D-04, D-07, MI-04, SP-01, SP-02, DS-03.
- **ADRs:** 0010 (pair labels, unchanged), 0012 (Claude permitted), 0018, 0019, 0020 (Claude readers), 0023 (Qwen3 32B), 0025 (holdout stopped at 20), 0028 (NARROW), 0029 (per-stage gates).
- **Baseline:** SiLab §4.4 (claims versus recommendations), §7.5 (atomicity, agreement).

## Files to read before writing

`docs/roadmap.md`, `docs/decisions/0028-spike-1-decision-narrow.md`, `docs/decisions/0029-adopt-openspec-and-per-stage-gates.md`, `docs/gate-report.md` (§2, §3, §9), `docs/annotation-rubric.md` (§1 to §2.5, §5), `docs/Regulatory_Evidence_Mapper_SiLab_Spec.md` §4.4 and §7.5, `data/manifests/annotation/EPA-HQ-OW-2023-0222.v1.dev30/agreement.md`, `openspec/config.yaml`.
