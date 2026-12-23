# Tasks

**How to work:**
- Work in order, on `feat/g1r-qwen-review`, committing after each task or small group.
- Code goes in `pipeline/src/evidence_mapper/evaluation/g1r/`, and tests in `pipeline/tests/g1r/`.
- Every code task ends with `cd pipeline && uv run ruff check . && uv run ruff format --check . && uv run pytest` passing, with **G0's and G0b's tests (`tests/g0/`, `tests/g0b/`) passing unchanged**.
- Terminal output, logs, committed files and commit messages hold IDs, counts and hashes only. Never statements or comment text (SP-01).
- No file listed in `data/manifests/runs/frozen-step5.json`, `data/manifests/g0/frozen.json` or `data/manifests/g0b/frozen.json` is edited. Check with `git diff --stat main -- <those paths>` at each commit.
- No Bedrock or Claude calls anywhere in this change.

**Stop points that need the lead:**
- Reading `docs/g1r/lead-review.md` before the freeze (6.1).
- The review session (7.1).
- Any stop criterion or fallback from `gate.md`.

## 1. Scaffold and docs

- [x] 1.1 Create `evaluation/g1r/` with `cli.py`, registered in `pipeline/src/evidence_mapper/cli.py` as `evidence-mapper g1r`, and `constants.py` holding the values from design Decision 1. Copy the page wording from G0b's `DEFINITIONS`; don't import it. Verify: `uv run evidence-mapper g1r --help` lists the group, and a test checks that the constants' run ID, hashes, excluded comments, threshold and minimums equal `gate.md`'s.
- [x] 1.2 Add a short G1r section to `docs/architecture.md` (the package, its commands and data paths, and what it reuses from G0 and G0b), and add the `g1r` commands to CLAUDE.md's Commands section. Verify: every path and command named matches design.md.

## 2. The shared review page (design Decision 3)

- [x] 2.1 Generalize `g0b/review.py`: the review file's path becomes a parameter of `review_path`, `load_review`, `save_review`, `make_routes` and `review_server`, and the help line becomes a parameter of `render_page`. G0b's CLI passes its current path and text. Verify: `tests/g0b/` passes unchanged, and a new test shows a review saved to and loaded from a second path.
- [x] 2.2 Fix the navigation:
  - the top-level "next" button marks the current comment done, and is disabled until every proposition on the screen has a mark;
  - "Previous" still moves freely;
  - the progress line lists the comments not yet done, each a link;
  - opening a comment focuses its first unmarked proposition.

  Verify: a test of the rendered page and the routes shows the button refused with an unmarked proposition and marking done once all are marked, and `tests/g0b/` still passes.

## 3. Qwen's output as review labels (design Decision 2)

- [x] 3.1 `labels.py`: `qwen_labels(outputs_path, grids, comment_ids)` returns `ReaderLabels`, with propositions from valid calls by `unit_id`, every comment bound to the outputs file's SHA-256, and `failed` empty. It refuses an invalid call, a comment with no call, or a `unit_id` not in the comment's grid. Verify: fixture tests cover each refusal and the binding hash.
- [ ] 3.2 Check against the real inputs, with a test that skips when `data/work/` is absent: run 1 gives 28 comments, 33 calls, 180 propositions (115 claims, 65 recommendations) and 26 comments with at least one proposition. Verify: the counts match `gate.md`'s Stage and inputs.

## 4. Guard and freeze (design Decision 4)

- [ ] 4.1 Guard: the 28 IDs are dev30 minus -0313 and -0338, every one is in split1's dev30 set, and none is holdout. The split lookup reuses `g0b/guard.py`. Verify: tests show a holdout ID and a long-report ID refused, and the real list passes.
- [ ] 4.2 `freeze.py` and `g1r freeze`: write `data/manifests/g1r/frozen.json` by exclusive create from a clean tree, with the files, settings and thresholds of design Decision 4. Refuse if run 1's outputs or manifest hash differs from the constants (stop criterion 1). Add `check` (current configuration equals the freeze) and `check_committed` (the freeze is tracked by git and unchanged). Verify: tests cover the exclusive create, a dirty tree, a changed input hash, a changed constant, and an uncommitted freeze.

## 5. The review command and scoring (design Decisions 5 and 6)

- [ ] 5.1 `g1r review`: run `check` and `check_committed`, build the labels, and serve the page with G1r's path (`data/work/g1r/review.json`), wording and help line. Print counts only (comments, propositions, done, marked). Verify: a test with fixture inputs shows it refuses without a committed freeze and serves with one, and the rendered page holds no model or reader name.
- [ ] 5.2 `score.py`: D through G0b's `comment_d` with one stratum, G1r's minimums and `clears` at D ≤ 0.10, the Missing rate, the interval with seed 20261224, and run agreement (run 1 against runs 2 and 3) by G0's `Σ min`. Verify: fixture tests cover the bar at exactly 0.10, each minimum making D DIRECTIONAL, an incomplete review refused with the comments named, and run agreement on hand-computed counts.
- [ ] 5.3 `g1r score`: from a clean tree and the frozen configuration, write `data/manifests/g1r/scorecard.json` by exclusive create, holding counts, ratios, hashes and minutes open. Verify: a test shows the scorecard holds no statement or text, and refuses to overwrite.
- [ ] 5.4 Dry run on fixtures (`tests/g1r/test_g1r_dry_run.py`): freeze, then review marks through the routes, then score, all on fake outputs and grids. Verify: the test passes, and the full CI command set passes locally (`uv sync --locked`, ruff check, ruff format check, pytest, `openspec validate --all --strict`, `python3 scripts/check_gate_archive.py`).

## 6. Instructions and freeze

- [ ] 6.1 Write `docs/g1r/lead-review.md`, adapted from `docs/g0b/lead-review.md` (design Decision 6), with the time estimate and the new navigation. **Stop:** the lead reads it and the branch, and approves it before the freeze. Verify: the lead's approval in session.
- [ ] 6.2 Run `g1r freeze` from a clean tree and commit `data/manifests/g1r/frozen.json`. Verify: `g1r review --no-browser` starts, prints 28 comments and 180 propositions, and is stopped with Ctrl+C before any mark.

## 7. The review (the lead)

- [ ] 7.1 **The lead reviews** with `cd pipeline && uv run evidence-mapper g1r review`, until every proposition is marked and all 28 comments are done. **Stop:** this is the scored run. Verify: the command's closing summary shows 28 of 28 done and every proposition marked.

## 8. Score and results

- [ ] 8.1 Run `g1r score` and commit the scorecard. Verify: the scorecard's hash goes in the commit message, and D's status is measured or DIRECTIONAL as the minimums say.
- [ ] 8.2 Write `results.md`: inputs and hashes, the lead's review time, D with numerator and denominator and its interval, the reported-only metrics, run agreement, the verdict (experiment design §8.2), deviations, and the gate decision by `gate.md`'s decision rule and fallback, recorded with the lead's agreement. Verify: every number traces to the scorecard, and the file holds no comment text or statements.

## Workflow follow-up

- Verify the change (`/openspec-verify-change`) and archive it (`/openspec-archive-change`). In the same commit, move G1r to Done in `docs/roadmap.md` with its decision, and update the items that depended on it.
- If GO: draft the ADR named in `gate.md`'s Decision fed (memoryless U2 as the unit, the review standard, long technical reports out of scope), and update the register.
- If STOP: flag the change to the lead and rewrite the affected Next items around the fallback the lead picks.
