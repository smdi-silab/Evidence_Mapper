# Tasks

**How to work:**
- Work in order, on `feat/g0b-acceptability`, committing after each task or small group.
- Code lives in `pipeline/src/evidence_mapper/evaluation/g0b/`, and tests in `pipeline/tests/g0b/`.
- Every code task ends with `cd pipeline && uv run ruff check . && uv run ruff format --check . && uv run pytest` passing, **G0's tests (`tests/g0/`) unchanged and passing**.
- Terminal output, logs and committed files hold IDs, counts, hashes and costs only (SP-01).
- No file that `data/manifests/runs/frozen-step5.json` or `data/manifests/g0/frozen.json` lists is edited. Check with `git diff --stat main -- <those paths>` at each commit.

**Stop points that need the lead:**
- Any Bedrock spend (5.5, 9.3): show the estimate and get the budget approved in the session.
- Reading the instruction files before the freeze (3.1).
- The review session (9.4).
- Any stop criterion or fallback from `gate.md`.

## 1. Docs and scaffold

- [x] 1.1 Add a short G0b section to `docs/architecture.md`: the `evaluation/g0b/` package, its commands, its data paths (design Decision 1), and what it reuses from `evaluation/g0/`. Verify: every path named matches the design's tables.
- [x] 1.2 Create `evaluation/g0b/` with `cli.py`, registered as `evidence-mapper g0b`, and `guard.py`.
  - The guard has three scopes: dev30 (A and V), the 23 pilot comments (smoke only), and the anchor pool, which is the 91 dev clusters that are neither in dev30 nor task10 a to d.
  - Anything else is refused, and the holdout is refused by name.

  Verify: `uv run evidence-mapper g0b --help` lists the group. Tests show:
  - a holdout comment and a pilot comment outside a smoke run are refused;
  - the pool, built from the committed split and set manifests, has 91 clusters.

## 2. The anchor

- [x] 2.1 `anchor_set.py`: the rule from `gate.md` (Data) and design Decision 2.
  - **Pool:** pool comments with at least 5 grid sentences.
  - **Short stratum:** 5 to 40 sentences, in split order, until it holds at least 150 sentences.
  - **Long stratum:** more than 40 sentences, the first 2 in split order, each cut to its first 60 sentences.
  - **Cap:** stop and report above 330 sentences, with no silent adjustment.

  Verify: tests on synthetic counts cover both strata, the 150 threshold, the cut, too few long comments, and the cap refusal.
- [x] 2.2 `g0b anchor-order` builds pool tasks with DS-03 limits, counts sentences with G0's `comment_grid()`, applies the rule, and writes `data/manifests/g0b/anchor.json`: counts, strata, the chosen comments, cuts and total, with no text. Verify: run it and report the anchor's size and comment count to the lead, then commit it. No reader has run yet.
- [x] 2.3 `g0b grid` writes `data/manifests/g0b/anchor.grids.json`: G0's grid for each anchor comment, keeping only the first 60 sentences of a cut comment, with G0's IDs and offsets. Verify:
  - a test shows a cut grid's IDs are a prefix of the full grid's;
  - run it and commit it;
  - a `grep` for a sample of task text finds nothing.

## 3. Instructions and task files

- [x] 3.1 Write `docs/g0b/reader-u2m.md` and `docs/g0b/lead-review.md` (design Decision 3).
  - **`reader-u2m.md`** is G0's `reader-u2.md`, changed only in "Which sentence": memoryless, the duplicate-text rule kept, rubric §2.3's restatement and fuller-mention rules named as not applying. It also says from the start to apply only the rubric sections it names (-0313).
  - **`lead-review.md`** sends the lead to the same sections, quotes `gate.md`'s Agree, Disagree and Missing definitions word for word, including the splitting cases, and explains the page.

  Verify: a `diff` against `docs/g0/reader-u2.md` shows changes only in those places. **The lead reads both files** before the freeze in 5.6.
- [x] 3.2 `g0b tasks --set {dev30,anchor}` writes task files to `data/work/g0b/<set>/tasks/` in G0's format, pointing to `reader-u2m.md`. Verify:
  - for dev30, 30 files, with unit IDs equal to G0's dev30 grid;
  - for the anchor, one file per comment, with unit IDs equal to `anchor.grids.json`, so a cut comment shows only its 60 sentences.

## 4. Reader import

- [x] 4.1 `g0b import --set {dev30,anchor} --reader {a,b} --model-id M --labels F` reuses G0's U2 reader schema and grid checks.
  - It refuses reader B on the anchor.
  - It records the hash, counts, model ID and failed comments in `data/manifests/g0b/reads.json`, and keeps a copy under `data/work/g0b/`.
  - A comment that already has a valid read is refused again, so only failed comments are re-read (G0's rule).

  Verify: tests import a fixture file. They show reader B refused on the anchor, a failing comment reported by ID with no text, and a repeated import left unchanged.

## 5. Prompt, validity runs, smoke test and the freeze

- [x] 5.1 Write `pipeline/prompts/g0-u2/v2.md`: G0's `v1.md`, with "Once per block" replaced by the memoryless rule and the duplicate-text rule kept. Verify:
  - `load_prompt("g0-u2@v2")` loads it;
  - a `diff` against `v1.md` shows only that rule changed;
  - `g0-u2/v1.md` is unchanged.
- [x] 5.2 Add `expected_prompt: str | None = None` to `run_validity` in `evaluation/g0/validity.py` (design Decision 5). `None` keeps G0's check. Verify:
  - a new test shows `g0-u2@v2` accepted with `expected_prompt` and refused without it;
  - `tests/g0/` passes unchanged.
- [x] 5.3 `g0b validity --run N --budget-usd X [--estimate-only] [--smoke]`:
  - G0's call packing and validity check for U2, with prompt `g0-u2@v2`;
  - run IDs `run-<ts>-g0b-qwen3-32b-u2m-run<n>` and phase `g0b`;
  - one spend guard over all G0b runs ($1, 300 attempts);
  - a complete run is refused a second time.

  Verify: tests with `models/fake.py` cover a valid call, an unknown unit ID, the shared ceiling refusal and the repeat-run refusal.
- [x] 5.4 Run `g0b validity --estimate-only` for 3 dev30 runs and the pilot smoke run. It makes no call. Verify: the call counts and estimate are reported to the lead.
- [x] 5.5 **(Bedrock; the lead approves the budget first)** Smoke-test `g0-u2@v2` once on the 23 pilot comments (`--smoke`, not scored). Fix only format problems, recording each fix in the commit message. Verify: the smoke manifest exists, and its measured cost is reported.
- [x] 5.6 `constants.py` (review wording, reason list, seeds), `freeze.py` and `g0b freeze`. They write `data/manifests/g0b/frozen.json` with the hashes listed in design Decision 8, and refuse to overwrite. Scored commands refuse a changed configuration or a dirty tree. Verify: a test shows a changed prompt and a changed constant are each refused. After the lead has read the instruction files (3.1), run it and commit the file: **this is the freeze.**

## 6. The review page

- [x] 6.1 `review.py` and `g0b review`, on G0's page server (design Decision 6):
  - one comment per screen, all its grid sentences, each with reader A's propositions (kind and statement);
  - Agree or Disagree per proposition, with an optional reason from the frozen list;
  - "+ Missing claim" and "+ Missing recommendation" on every sentence, removable;
  - the definitions in every header;
  - Next comment only when every proposition is marked;
  - keyboard shortcuts;
  - no reader or model name shown;
  - every click saved to `data/work/g0b/anchor/review.json`, bound to the hash of reader A's anchor labels, with time open per comment;
  - it refuses to start before reader A's anchor reads are imported.

  Verify:
  - tests cover the save and load round trip, the completeness check, the hash-binding refusal and the refusal before import;
  - a manual check shows the page opens on 127.0.0.1 with the session token and shows no reader name.

## 7. Scoring

- [x] 7.1 `score.py`:
  - **A:** G0's U2 min-count rule, pooled F1, bootstrap (B = 10,000, the frozen seed, one stratum), shuffle baseline and the -0313/-0338 breakdown, on dev30.
  - **V:** pooled over the `g0b` runs, with plain and adjusted Wilson.
  - **D:** (Disagree + Missing) ÷ (reader A's propositions + Missing), with its bootstrap interval, D by kind and by stratum, the Disagree/Missing split and the reason counts.

  Verify: tests on hand-made reviews check D, its denominator, the splitting cases from `gate.md` and the by-kind split, with expected values computed by hand.
- [x] 7.2 `g0b score` writes `data/manifests/g0b/scorecard.json`: numerators, denominators, intervals, seeds, input hashes, each metric's `clears`, and its DIRECTIONAL or NOT_MEASURED state against `gate.md`'s minimums. It refuses until every read is imported and every proposition is marked. Verify: a test shows each refusal, and a fixture run writes a scorecard with no text.

## 8. Integration check before the scored runs

- [x] 8.1 Dry run on fixtures, from start to finish: anchor rule, grid, tasks, import, review file, score, with fake readers and `models/fake.py`. Verify:
  - `openspec validate g0b-acceptability --strict` passes;
  - the full pipeline test suite and the CI commands (`.github/workflows/pipeline.yml`) pass locally;
  - nothing G0 or step 5 froze is changed.

  **The lead reviews the branch before any scored run.**

## 9. Scored runs (after the freeze)

- [x] 9.1 Claude reads (design Decision 4):
  - for dev30, a fresh `opus` agent (reader A) and a fresh `sonnet` agent (reader B) per G0 batch (5 each);
  - for the anchor, a fresh `opus` agent per stratum (2);
  - each agent sees only `reader-u2m.md`, the rubric and its task files, writes one labels file with the Write tool, and its tool calls are audited before import;
  - the exact model IDs are recorded.

  Verify: one labels file per (set, reader, batch), and every audit is recorded.
- [x] 9.2 Run `g0b import` for every labels file. A failing comment is re-read once by a fresh agent. Stop criterion 2 applies past its limits. Verify: `reads.json` shows 30 dev30 comments for each reader and every anchor comment for reader A, and the commit holds counts and model IDs only.
- [x] 9.3 **(Bedrock; the lead approves the budget first)** Run `g0b validity` 3 times on dev30. Stop at $1 or 300 attempts. Verify: 3 run manifests are committed, and the measured total cost is reported.
- [x] 9.4 **(The lead)** Review reader A's anchor labels with `g0b review`. Verify: `review.json` marks every proposition, and the total time open is reported.
- [x] 9.5 Run `g0b score` and commit the scorecard. Apply `gate.md`'s decision rule. Verify: each metric's numerator and denominator are in the scorecard, and the result follows from them.
- [ ] 9.6 **(Only if triggered)** Apply `gate.md`'s fallbacks:
  - fallback 1: one build fix, then re-measure V once;
  - fallbacks 2 and 3: record STOP and what follows.

  Agree each step with the lead before starting it. Verify: any fallback run has its own manifest and is named in `results.md`.

## 10. Results

- [ ] 10.1 Write `results.md`:
  - run IDs, manifest hashes and cost;
  - every metric with its numerator and denominator, and a verdict per metric (experiment design §8.2);
  - the reader model IDs and the lead's review time;
  - the known limits (the review isn't independent; one person; only Opus reviewed; memoryless counts aren't G0's);
  - any deviations, each with its ADR;
  - the gate decision (GO or STOP).

  No holdout text. Verify: `openspec validate g0b-acceptability --strict` and `python3 scripts/check_gate_archive.py` pass.

## Workflow follow-up

- Verify the change (`/openspec-verify-change g0b-acceptability`).
- If G0b passes: draft the memoryless-U2 unit ADR (rubric §2.3, AM-02, occurrence counting, duplicate merging in G3) for the lead.
- Archive (`/openspec-archive-change g0b-acceptability`). In the same commit, move G0b to Done on the roadmap with its decision, and update "Lead-labeled reference", "Unit implementation", G1 and G3.
