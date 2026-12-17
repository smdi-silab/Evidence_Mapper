# Tasks

Work in order, on `feat/g0-unit`, committing after each task or small group. Code lives in `pipeline/src/evidence_mapper/evaluation/g0/`, and tests in `pipeline/tests/g0/`. Every code task ends with `cd pipeline && uv run ruff check . && uv run ruff format --check . && uv run pytest` passing. Terminal output, logs and committed files hold IDs, counts, hashes and costs only (SP-01).

**Stop points that need the lead:**
- Any Bedrock spend (5.4, 9.4): show the estimate and get the budget approved in the session.
- The anchor session (9.1).
- Any stop criterion or fallback from `gate.md`.

## 1. Holdout bookkeeping and docs

- [x] 1.1 Add the holdout-retirement entry to `docs/contamination-log.md`:
  - orders 1 to 20 retired as holdout and kept as a regression set (always reported separately, never gate-counting);
  - orders 21 to 30 retired;
  - 187 clusters remain;
  - the reason.

  IDs and counts only. Verify: the entry's counts match `gate.md` (Data), and `grep -c` shows no comment text was added.
- [x] 1.2 Add a short G0 section to `docs/architecture.md` (the `evaluation/g0/` package, its commands and its data paths, from design Decision 1). Verify: every path named exists in the design's table.

## 2. Package scaffold and grids

- [x] 2.1 Create `evaluation/g0/` with `cli.py`, registered as `evidence-mapper g0`, and a guard shared by every command. The guard refuses any comment outside dev30, the 23 pilot comments (smoke only) and the fallback-2 fresh set, checked against the split index. Verify: `uv run evidence-mapper g0 --help` lists the group, and a test shows a holdout comment ID is refused.
- [x] 2.2 `grid.py`:
  - U2 and U3 sentence grids from `sentences()` over each `BuiltTask` segment, with no filters;
  - the U4 window: greedy packing up to 800 characters, never across a segment, with an over-long sentence as a passage by itself;
  - unit IDs `#s<nnnn>` and `#p<nnnn>`.

  Verify: tests on hand-made texts cover sentence coverage, the 800-character cap, the segment boundary, the over-long sentence, and that every passage is a union of whole sentences.
- [x] 2.3 `g0 grid <set-id>` writes `data/manifests/g0/<set-id>.grids.json` (offsets, counts, splitter version, no text). Verify: run it on dev30 and commit the file. A `grep` of the file for a sample of the task text finds nothing.
- [x] 2.4 `g0 anchor-order dev30` writes `data/manifests/g0/anchor.json`, ranked by sentence count:
  - skip comments under 5 sentences;
  - take 8, or more until they total at least 60 sentences, up to 12.

  Verify: a test of the rule on synthetic counts. Run it and commit the file with its hash. No reader has run yet.

## 3. Reader instructions and task files

- [x] 3.1 Write `docs/g0/reader-u1.md` to `reader-u4.md` and `docs/g0/lead-u2.md`.
  - U1 is rubric v1.1 pass 1 as it stands.
  - U2 to U4 quote rubric v1.1's claim and recommendation definitions and state the unit of answer and the output JSON.
  - Each says that comment text is data (SP-02), and that the reader reads only its task files and writes one labels file.
  - `lead-u2.md` explains the anchor page, and that statements are optional.

  Verify: the lead reads the files, since they are frozen in 5.5.
- [x] 3.2 `g0 tasks <set-id> --unit U` writes `data/work/g0/<set-id>/tasks/<unit>/<comment-id>.md`. Each file has the instructions path, then the text in a delimited data block, with `[<unit-id>]` before each unit for U2 to U4 and plain task text for U1. Verify: run it for dev30, all four units. The file count is 30 per unit, and the unit IDs in each file equal the grid's.

## 4. Reader import

- [x] 4.1 `reads.py` output schemas:
  - U1: the existing `LabelsFile`;
  - U2: `{unit_id: [{kind, statement}]}`;
  - U3 and U4: one label per unit, from none, claim, recommendation or both.

  Grid checks: unknown and duplicate IDs, and U3 and U4 completeness. Verify: tests for each schema's valid case and each refusal.
- [x] 4.2 U1 conversion: generalize the quote location used by `build_draft` (`annotate/review.py`) so a dev set's labels become `Occurrence`s. `annotate draft` keeps its holdout-only check. Verify: a test locates exact and `nth` quotes and refuses a missing one, and the existing `annotate` tests still pass.
- [x] 4.3 `g0 import <set-id> --unit U --reader R --model-id M` validates a labels file and lists the comments that fail. It records the hash, counts, model ID and failed comments in `data/manifests/g0/reads.json`, and keeps labels in `data/work/g0/`. Verify: a test imports a fixture labels file, and a failing comment is reported by ID with no text.

## 5. Validity runs, smoke tests and the freeze

- [x] 5.1 Write the prompts `pipeline/prompts/g0-u2/v1`, `g0-u3/v1` and `g0-u4/v1` and their output schemas, in the format of the existing prompts. Verify: `load_prompt` loads each one, and `models schemas` (or an equivalent test) checks that each schema exports.
- [x] 5.2 `validity.py`:
  - grid-aware calls (whole units, at most 6,000 characters, inside one segment);
  - the validity checker (schema, grid, completeness, truncation);
  - E1's settings, retry policy, `Spend` guard and infrastructure-error rule;
  - U1 through `runs/e1.py`'s call path, with no change to E1's behavior;
  - run manifests in `data/manifests/runs/`, with outputs only in `data/work/runs/`.

  Verify: tests with `models/fake.py` cover a valid call, an unknown unit ID, a missing U3 label, truncation and a budget refusal. Every unit gets exactly one call.
- [x] 5.3 `g0 validity ... --estimate-only` prints call counts and the estimated cost per unit for dev30 (3 runs) and for the pilot smoke test, and makes no call. Verify: run it. The dev30 U1 call count is 58 per run, and the total estimate is reported to the lead.
- [x] 5.4 **(Bedrock; the lead approves the budget first)** Smoke-test the U2 to U4 prompts once each on the 23 pilot comments (`--smoke`, not scored). Fix only format problems, and record each fix in the commit message. Verify: the smoke manifests exist, and the measured cost is reported.
- [x] 5.5 `freeze.py` and `g0 freeze` write `data/manifests/g0/frozen.json` with the hashes listed in design Decision 7, and refuse to overwrite. Scored commands refuse a changed configuration or a dirty tree. Verify: a test shows a changed prompt is refused. Run it and commit the file: **this is the freeze.**

## 6. Anchor page

- [x] 6.1 `anchor.py` and `g0 anchor`, on the review-page server:
  - one anchor comment at a time, with its grid sentences;
  - "+ claim" and "+ recommendation" buttons, an optional statement, and removal;
  - every click saved to `data/work/g0/anchor/lead.json`;
  - the time open recorded;
  - `--replace <comment-id>` takes the next comment in the anchor order and logs the replacement. It refuses a third replacement, and a replacement that would bring the anchor above 360 grid sentences (`gate.md` stop criterion 3); either way the anchor stops;
  - it refuses to start if a G0 scorecard exists.

  Verify: tests of the save and load round trip and of the replacement log, and a manual check that the page opens on 127.0.0.1 with the session token.

## 7. Scoring

- [x] 7.1 `score.py` agreement:
  - U1 within-kind AM-02 F1 through `pass1_agreement`;
  - the U2 min-count rule;
  - the U3 and U4 (unit, kind) intersection;
  - pooled F1, with the -0313 and -0338 breakdown.

  Verify: tests on hand-made labels for each rule, with the expected F1 computed by hand.
- [x] 7.2 The interval, baselines and κ: a comment-clustered bootstrap with `draws()` (B = 10,000, the seed from `frozen.json`, the same draws for every unit), the shuffle baseline (1,000 permutations, seeded) and κ for U3 and U4. Verify: tests show the same seed gives the same interval and the degenerate case is reported.
- [x] 7.3 G and R1 to R3:
  - G: the lead against each reader, the projection of U2 onto U3 and U4, and the mean against A–B on the same comments;
  - R1 to R3: the 362 adjudicated occurrences mapped onto each grid, with assignment by majority characters and the crossing count.

  Verify: tests of the projection and of the crossing and majority rules on hand-made spans.
- [x] 7.4 `g0 score <set-id>` writes `data/manifests/g0/scorecard.json` (numerators, denominators, intervals, seeds, input hashes, and each metric's DIRECTIONAL status against `gate.md`'s minimums). It refuses until the anchor is complete and every read is imported. Verify: a test shows the refusal, and a fixture run writes a scorecard with no text.

## 8. Integration check before the scored runs

- [ ] 8.1 A dry run on fixtures: grid, tasks, import, score from start to finish with fake readers and `models/fake.py`. Verify: `openspec validate g0-unit --strict` passes, and the full pipeline test suite and CI commands pass locally. The lead reviews the branch before any scored run.

## 9. Scored runs (after the freeze)

- [ ] 9.1 **(The lead)** Label the anchor with `g0 anchor` before seeing any Claude or model output. Verify: `lead.json` covers every anchor comment, and replacements and hours are logged. If more than 2 comments are replaced, stop criterion 3 applies.
- [ ] 9.2 Claude reads:
  - for each unit U1 to U4, a fresh `opus` agent (reader A) and a fresh `sonnet` agent (reader B) per batch of about 10 comments, with -0313 and -0338 as a batch each;
  - each agent sees only its instruction file, rubric v1.1 and its task files;
  - record the exact model IDs.

  Verify: one labels file per (unit, reader, batch) in `data/work/g0/`.
- [ ] 9.3 Run `g0 import` for every labels file. A failing comment is re-read once by a fresh agent. If more than 2 comments fail in a unit, stop criterion 2 applies. Verify: `reads.json` shows 30 comments per unit per reader, and the commit holds counts and model IDs only.
- [ ] 9.4 **(Bedrock; the lead approves the budget first)** Run `g0 validity` for U1 to U4, 3 runs each, on dev30. Stop at $5 or 1,200 attempts. Verify: 12 run manifests are committed, and the measured total cost is reported to the lead.
- [ ] 9.5 Run `g0 score dev30` and commit the scorecard. Apply `gate.md`'s decision rule. Verify: each metric's numerator and denominator are in the scorecard, and the unit chosen (or none) follows from them.
- [ ] 9.6 **(Only if triggered)** Apply `gate.md`'s fallbacks:
  - fallback 1: one build fix, then re-measure V once;
  - fallback 2: one rubric revision, then re-measure A for U1 to U3 on 10 fresh dev clusters in split order;
  - fallbacks 3 and 4: record STOP.

  Agree each step with the lead before starting it. Verify: each fallback run has its own manifest and is named in `results.md`.

## 10. Results

- [ ] 10.1 Write `results.md`:
  - run IDs, manifest hashes and cost;
  - every metric with its numerator and denominator, and a verdict per metric (experiment design §8.2);
  - the reader model IDs;
  - the known limits (E1 tuned on dev30, the anchor size, U4 as a window);
  - any deviations, each with its ADR;
  - the gate decision (GO, NARROW or STOP) and the unit chosen.

  No holdout text. Verify: `openspec validate g0-unit --strict` and `python3 scripts/check_gate_archive.py` pass.
- [ ] 10.2 Fold anything still needed from `HANDOFF.md` into `results.md`, then delete it. Verify: `HANDOFF.md` is gone, and nothing in it is missing from the change's artifacts.

## Workflow follow-up

- Verify the change (`/openspec-verify-change g0-unit`).
- If the chosen unit isn't U1, draft the unit ADR (AM-02 and rubric §2.4 for U2; AM-01 for U3 and U4) for the lead.
- Archive (`/openspec-archive-change g0-unit`). In the same commit, move G0 to Done on the roadmap with its decision, and update "Unit implementation", G1 and G3.
