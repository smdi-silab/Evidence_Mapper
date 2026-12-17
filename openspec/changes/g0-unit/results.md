# Results

Written 2026-12-17, after the scored runs. Every number comes from a committed manifest: the scorecard `data/manifests/g0/scorecard.json` (SHA-256 `fd543af2…41ff`, code commit 6615de4, clean tree) and the 15 run manifests below. This file holds IDs, counts and hashes only. G0 never touched the holdout.

**Gate decision: STOP** (fallback 3: the anchor gap fails). See [Gate decision](#gate-decision).

## Runs

### Qwen3 32B validity runs (Bedrock `qwen.qwen3-32b-v1:0`)

All in `data/manifests/runs/`. Every run completed, with no infrastructure errors.

| Run ID | Manifest SHA-256 | Calls (attempts) | Valid | Cost (USD) |
|---|---|---|---|---|
| `run-20261217T150913Z-g0-qwen3-32b-u2-smoke` | `910714d2…72e3` | 28 (28) | 28 | 0.0129 |
| `run-20261217T151018Z-g0-qwen3-32b-u3-smoke` | `83dbcd79…9d7c` | 28 (28) | 28 | 0.0088 |
| `run-20261217T151058Z-g0-qwen3-32b-u4-smoke` | `b968a9cc…77c8` | 28 (28) | 28 | 0.0065 |
| `run-20261217T190012Z-g0-qwen3-32b-u1-run1` | `51a4ce76…5b6d` | 58 (72) | 52 | 0.0955 |
| `run-20261217T190840Z-g0-qwen3-32b-u1-run2` | `b513e765…6ee9` | 58 (76) | 52 | 0.0957 |
| `run-20261217T191517Z-g0-qwen3-32b-u1-run3` | `7b021cf9…0c4b` | 58 (74) | 53 | 0.1045 |
| `run-20261217T192314Z-g0-qwen3-32b-u2-run1` | `b6f34e88…74e1` | 58 (61) | 58 | 0.0493 |
| `run-20261217T192718Z-g0-qwen3-32b-u2-run2` | `edd77300…9e86` | 58 (61) | 58 | 0.0493 |
| `run-20261217T193119Z-g0-qwen3-32b-u2-run3` | `e6c6822f…5db7` | 58 (62) | 57 | 0.0506 |
| `run-20261217T193530Z-g0-qwen3-32b-u3-run1` | `07c590a2…00f6` | 58 (58) | 58 | 0.0302 |
| `run-20261217T193737Z-g0-qwen3-32b-u3-run2` | `83ce62ab…e539` | 58 (60) | 57 | 0.0322 |
| `run-20261217T193957Z-g0-qwen3-32b-u3-run3` | `91483c33…d40d` | 58 (58) | 58 | 0.0302 |
| `run-20261217T194202Z-g0-qwen3-32b-u4-run1` | `a39f2494…93a7` | 58 (58) | 58 | 0.0176 |
| `run-20261217T194302Z-g0-qwen3-32b-u4-run2` | `9af2bbfe…6bf5` | 58 (58) | 58 | 0.0176 |
| `run-20261217T194356Z-g0-qwen3-32b-u4-run3` | `5512c2c6…6ea3` | 58 (58) | 58 | 0.0176 |

- **Smoke runs** (task 5.4, the 23 pilot comments, not scored): 84 calls, $0.0282. No format fixes were needed.
- **Scored runs** (task 9.4, dev30): 696 calls in 756 attempts, $0.5903.
- **G0's total Bedrock spend:** $0.6185 of the $5 ceiling, in 840 of the 1,200-attempt ceiling. Stop criterion 1 was not reached.

### Claude reads and the anchor

- **Readers:** reader A `claude-opus-5-5` and reader B `claude-sonnet-5-5`, for every unit (ADR 0020). They ran as Claude Code agents, so there was no API spend.
- **Imports:** 45 labels-file imports in `data/manifests/g0/reads.json` (SHA-256 `1e04f75c…5d29`). For each unit and reader, the 5 files the scorecard uses are listed in its `labels_files`. Every unit has 30 of 30 comments valid for both readers.
- **Anchor:** `data/manifests/g0/anchor.json` (SHA-256 `874ea66c…3b53`): 8 comments, 97 grid sentences. The lead labeled them blind on 2026-12-17: 65 propositions at U2, 10.8 minutes open, no replacements, and no Claude or model output seen first. Stop criterion 3 was not triggered.
- **Freeze:** `data/manifests/g0/frozen.json` (SHA-256 `aae5a480…8369`, 19 files, code commit 642646b). Grids: `data/manifests/g0/EPA-HQ-OW-2023-0222.v1.dev30.grids.json` (SHA-256 `a34775eb…77b0`), with 622 sentences and 168 passages.
- **Seeds:** bootstrap B = 10,000, seed 20261217; shuffle 1,000 permutations, seed 20261218.
- **Batches:** 5 per unit and reader (10, 9 and 9 shorter comments, then -0313 and -0338 alone), one fresh agent each. `design.md` (Choices made in apply) has the details.
- **Integration check before the scored runs (task 8.1):** a dry run on fixtures (`tests/g0/test_g0_dry_run.py`) went from grid to score with fake readers and `models/fake.py`. The CI commands passed locally (796 tests with the `embed` extra), and the lead reviewed the branch before any scored run.

## Measured metrics

### A. Agreement F1 (reader A against reader B, all 30 dev30 comments)

Interval: comment-clustered bootstrap, 2.5th to 97.5th percentile (`gate.md`), not Wilson.

| Unit | 2 × matched | A + B positives | F1 | 95% interval | -0313 and -0338 | Other 28 | Shuffle mean | A − shuffle | κ |
|---|---|---|---|---|---|---|---|---|---|
| U1 | 516 | 644 (355 + 289) | 0.801 | [0.692, 0.895] | 256/345 = 0.742 | 260/299 = 0.870 | none (no grid) | none | none |
| U2 | 974 | 1,128 (602 + 526) | 0.863 | [0.832, 0.904] | 682/797 = 0.856 | 292/331 = 0.882 | 0.470 | 0.394 | none |
| U3 | 698 | 820 (444 + 376) | 0.851 | [0.757, 0.966] | 434/542 = 0.801 | 264/278 = 0.950 | 0.480 | 0.371 | 0.689 (503/622 observed) |
| U4 | 362 | 377 (188 + 189) | 0.960 | [0.901, 0.979] | 234/238 = 0.983 | 128/139 = 0.921 | 0.778 | 0.182 | 0.872 (154/168 observed) |

Each unit has at least 100 positives and all 30 comments read validly by both readers. No interval is degenerate.

### V. Validity (Qwen3 32B, the 3 scored runs pooled)

Plain Wilson 95%, and adjusted Wilson with n_eff = 58 distinct calls. That n_eff is `gate.md`'s assumption: temperature-0 repeats aren't independent. The bar is on the observed rate.

| Unit | Valid calls | Calls | Rate | Plain Wilson | Adjusted (n_eff 58) | Distinct calls ever invalid |
|---|---|---|---|---|---|---|
| U1 | 157 | 174 | 90.2% | [0.849, 0.938] | [0.799, 0.955] | 9 |
| U2 | 173 | 174 | 99.4% | [0.968, 0.999] | [0.928, 1.000] | 1 |
| U3 | 173 | 174 | 99.4% | [0.968, 0.999] | [0.928, 1.000] | 1 |
| U4 | 174 | 174 | 100% | [0.978, 1.000] | [0.938, 1.000] | 0 |

Every invalid call was `schema_invalid` after the retry policy. There were no infrastructure errors.

### G. Anchor gap (the 8 anchor comments, point estimates; `gate.md` sets no interval)

| Unit | Lead positives | Lead–A | Lead–B | Lead mean | A–B (same 8) | Target (A–B − 0.10) | Observed |
|---|---|---|---|---|---|---|---|
| U1 | uses U2's | | | 0.672 | 0.861 | 0.761 | not met |
| U2 | 65 | 90/139 = 0.647 | 94/135 = 0.696 | 0.672 | 124/144 = 0.861 | 0.761 | not met |
| U3 (lead's U2 projected) | 65 | 94/130 = 0.723 | 98/134 = 0.731 | 0.727 | 122/134 = 0.910 | 0.810 | not met |
| U4 (lead's U2 projected) | 28 | 46/53 = 0.868 | 46/55 = 0.836 | 0.852 | 46/52 = 0.885 | 0.785 | met, below the minimum n |

### R1 to R3. Resolution lost (reported only; dev30's 362 adjudicated occurrences, main spans)

| Unit | R1 crowded (≥ 2 occurrences) | R2 mixed kinds | R3 crossing a boundary |
|---|---|---|---|
| U2, U3 (same sentence grid) | 58/284 = 20.4% | 9/284 = 3.2% | 5/362 = 1.4% |
| U4 | 86/110 = 78.2% | 46/110 = 41.8% | 3/362 = 0.8% |

All 362 occurrences were mapped and placed.

## Verdict per metric

Vocabulary from experiment design §8.2, with each bar as `gate.md` sets it. `gate.md` departs from §8.2 in two places, and the verdicts follow `gate.md`:
- **A's bar is on the interval's lower bound**, so only a statistically confirmed A clears.
- **G has no interval**, so a gate-counting G that misses its target is written "NOT MET". §8.2 can't tell FAILS from BELOW TARGET there.

| Unit | Metric | Target | Verdict | Clears the bar |
|---|---|---|---|---|
| U1 | A | lower bound ≥ 0.70 | MEETS (compatible): observed 0.801, lower bound 0.692 | **no** |
| U1 | V | ≥ 99% observed | FAILS: excluded (adjusted upper 0.955) | **no** |
| U1 | G | U2's | NOT MET (U2's) | **no** |
| U2 | A | lower bound ≥ 0.70 | MEETS (confirmed) | yes |
| U2 | V | ≥ 99% observed | MEETS (compatible): met on dev30; the data are also consistent with a true rate as low as 0.928 | yes |
| U2 | G | lead mean ≥ 0.761 | NOT MET: 0.672, gate-counting (65 lead positives, 8 comments) | **no** |
| U3 | A | lower bound ≥ 0.70 | MEETS (confirmed) | yes |
| U3 | V | ≥ 99% observed | MEETS (compatible): as low as 0.928 | yes |
| U3 | G | lead mean ≥ 0.810 | NOT MET: 0.727, gate-counting (65 lead positives, 8 comments) | **no** |
| U4 | A | lower bound ≥ 0.70 | MEETS (confirmed) | yes |
| U4 | V | ≥ 99% observed | MEETS (compatible): as low as 0.938 | yes |
| U4 | G | lead mean ≥ 0.785 | DIRECTIONAL (observed met): 28 lead positives, under the minimum of 30 | **no** (a DIRECTIONAL metric can't qualify a unit) |

**Decision rule** (finest unit clearing A, V and G): no unit clears. The scorecard records `finest_clearing_unit: null`.

**Hypothesis** ("U2 is the finest unit to clear all three bars"): **false**. U2 clears A and V and misses G.

## Gate decision

**STOP**, by fallback 3 of `gate.md`: the anchor gap fails. Recorded 2026-12-17, with the lead's agreement in session.

- **G fails at U2 and U3 with gate-counting data.** The two Claude readers agree with each other (0.861 at U2, 0.910 at U3) more than either agrees with the lead (mean 0.672 at U2, 0.727 at U3). Both gaps are wider than the 0.10 margin.
- **U4's G is DIRECTIONAL.** The lead's labels give 28 positive passages, under the minimum of 30, so U4 can't be chosen.
- **U1 also fails V** (157/174), whatever G shows.
- **Fallbacks 1 and 2 don't apply.** Both fix A or V, and the failing bar is G. Fallback 4 isn't reached.
- **By `gate.md`'s "Decision fed" table,** a failed anchor gap maps to STOP: Claude-made references can't serve as G1's gold.

The thresholds stand as frozen. The lead didn't change U4's G minimum from 30 to 28. That change would have needed a new ADR, and since it would be decided after seeing the results, it would have had to be reported as a post-hoc change.

## Deviations from gate.md

No threshold, stop criterion or fallback changed, so no ADR is needed. These process deviations happened in the runs:

1. **-0313 was re-read at U2 to U4, decided after seeing import counts.**
   - What prompted it: after the U2 and U3 imports, the counts showed U2 reader A with 264 claims on -0313 against reader B's 80.
   - The lead's decision (2026-12-17): keep the frozen instruction text, and re-read -0313 at U2 to U4 with both readers. The re-read note said to apply only the rubric sections the instruction file names, so that neither reader applies rubric §2.10, the literature-review rule.
   - How: the original U2 and U3 -0313 reads were superseded through `g0 import --supersede lead-2026-12-17-0313-named-sections`. The original U4 -0313 reads were never imported.
   - Effect: A at U2 to U4 uses the re-reads. The decision came after seeing counts, not scores.
2. **Some reads were rejected on process grounds and re-read.**
   - The rule, set before any labels were seen: a read is rejected if a required input wasn't read, or if its labels weren't written by the agent with the Write tool. It was checked against tool names and paths only.
   - Rejected, unread:
     - U3 B batch 5 (-0338): labels written by a script, rubric not read;
     - U3 B batch 4 (-0313): rubric not read;
     - U3 B's first -0313 re-read: labels written by a script.
   - Each was re-read by a fresh agent. These weren't import failures, so they weren't stop criterion 2's re-reads.
   - After the first two rejections, the stricter wording (read the rubric first, no scripts, Write tool only) was added to every later task message.
3. **Minor reader tool use** (self-reported or found in the audit):
   - greps of the rubric's headings and `wc -c` of its own task files (U2 B batch 3; U3 B batches 1 and 2);
   - no-op `echo` commands (U2 A batch 2; U3 A and U4 B -0313 re-reads).

   No reader opened a file outside its list, or saw another reader's labels or any model output, so blindness held.
4. **Stop criterion 2 was handled once.** U1 B -0313 failed import (an unknown control) and passed on its one re-read. Final failures: 0 for every unit.

## Known limits

- **E1 was tuned on dev30.** This flatters U1's V a little, and U1 failed V anyway.
- **The anchor is small and short.**
  - It has 8 comments, 97 sentences and 65 lead propositions, from one person.
  - The anchor rule picked the shortest dev30 comments with at least 5 sentences, so G is measured on short comments only, while A uses all 30.
  - G is a pair of point estimates with no interval. At U2, each extra proposition the lead shares with both readers raises the lead mean by about 0.015, so closing the 0.089 gap would take about 6 more matched propositions out of the lead's 65.
  - The lead labeled at about 6.7 seconds per sentence (10.8 minutes for 97 sentences).
- **U4 is a window, not a paragraph.** Passages are greedy packs of whole sentences up to 800 characters within a segment (design), so they don't follow the author's paragraphs.
- **U1 and U2 to U4 differ on -0313.** U1 readers follow all of rubric §2, including §2.10. U2 to U4 readers apply only the sections their instructions name, and the -0313 re-reads applied only those. Across units on -0313 the readings aren't like for like. Within a unit, both readers had the same instructions.
- **Claude readers aren't gold (MI-04).** A measures agreement between two Claude models, not correctness. G shows the lead agrees with them less than they agree with each other.
- **V's repeats are dependent.** Temperature-0 repeats aren't independent: U1's 17 invalid calls come from 9 distinct calls.
- **The usage limit didn't affect the reads.** The Claude 5-hour limit was hit while the U1 readers ran. All ten had already written their files, as the audit confirmed. They failed at hand-back only.

## Next change

- **G1's reference.** By fallback 3, the way forward is a **new, priced proposal outside G0** for a reference that the lead labels. It should give:
  - the lead hours it needs, at the anchor's measured rate of about 6.7 seconds per sentence and with the unit still open;
  - which slice of the 187 remaining holdout clusters, or of the roughly 91 reserved dev clusters, it would use;
  - whether a second person is needed, given that one person is the team.
- **The roadmap, at archive.** Move G0 to Done as STOP. Mark "Unit implementation", G1 and G3 as blocked on the reference proposal, and flag the change to the lead (CLAUDE.md: a gate that took its fallback).
- **Inputs for that proposal** (reported, not decided):
  - At U2 and U3, Claude readers agree with each other well above the 0.70 bar, and Qwen3 32B output is valid at 99.4%. Only agreement with a person is missing.
  - U4 would merge most items: R1 is 86/110.
  - A larger anchor would settle whether U4's G holds at the minimum n.
- **No unit ADR is drafted:** no unit was chosen.
