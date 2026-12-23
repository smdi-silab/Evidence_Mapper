# Design

## Context

See `proposal.md` (Why) and `gate.md` for what is measured and how it is decided. This file covers how the tooling is built.

What exists:
- **G0b's review page** (`pipeline/src/evidence_mapper/evaluation/g0b/review.py`) shows one comment per screen with every grid sentence, and under each sentence a list of propositions (kind and statement). It takes Agree, Disagree (with an optional reason) and Missing marks, and saves every click. It runs on 127.0.0.1 with a session token and a strict CSP, through `annotate/review.py`'s `ReviewServer`.
  - The page is driven by a `ReaderLabels` value: per comment, its propositions by sentence, plus a hash per comment that binds the review to its source. Nothing in it is specific to Claude readers except where it's built (`reader_labels`, from `reads.json`).
  - The saved review goes to a fixed path, `data/work/g0b/anchor/review.json`.
  - **A known flaw** (G0b `results.md`, deviation 3): the page's top-level "next" button moves between comments without marking the current one done. Only the per-comment "Next comment" button marks it done. So 16 of 17 comments were left not done, and the lead couldn't find 4 unmarked propositions.
- **G0b's scoring** (`g0b/score.py`): `comment_d` and `disagree` compute D, D by kind, the split, the reasons and the bootstrap interval from a review and a map of sentence → kinds. It depends on G0b's constants for the minimums, and on strata, which G1r doesn't have.
- **G0's scoring** (`g0/score.py`) has the U2 count-matching rule and `comment_draws` for the bootstrap.
- **G0b's freeze** (`g0b/freeze.py`): a config of hashed files and settings, written by exclusive create from a clean tree, checked before every scored command.
- **Qwen's outputs:** `data/work/runs/<run-id>/g0-outputs.json`, a list of calls. Each call has `comment_id`, `unit_ids`, `valid` and `output.units[]`, with each unit holding `unit_id` and `propositions[]` (kind, statement), in the U2 schema `schemas/g0_u2_output.v1.json`.

## Goals / Non-Goals

**Goals:**
- Show Qwen's run 1 propositions on the 28 comments on the G0b page, with no model or reader name.
- Refuse to open the page unless the inputs match `gate.md`'s hashes and the freeze is committed (stop criteria 1 and 2).
- Make "complete" (every proposition marked, every comment done) impossible to miss.
- Score D, its breakdowns and run agreement into a committed scorecard holding IDs, counts and hashes only.

**Non-Goals:**
- No model calls, and no change to any prompt, schema, grid or run output.
- No change to G0b's frozen files or results. G0b's code changes only where shared code is generalized (Decision 3), with G0b's tests still passing.
- No general review framework. G1r adds the one adapter it needs.

## Decisions

### 1. A new package, `evaluation/g1r/`, with a `g1r` CLI group

Modules:
- `constants.py`: the page wording (copied from G0b's `DEFINITIONS`), the reason list, the D definition, the bootstrap seed 20261224, the run IDs, the outputs and manifest hashes, the excluded comments (-0313, -0338), the threshold (0.10) and the minimums (150 propositions; 28 comments reviewed; 20 with a proposition or Missing mark).
- `labels.py`: Qwen's outputs as a `ReaderLabels` (Decision 2).
- `freeze.py`: the G1r freeze (Decision 4).
- `score.py`: D and run agreement (Decision 5).
- `cli.py`: `g1r freeze`, `g1r review`, `g1r score`, registered in `cli.py` as G0b's was.

**Why a package of its own, not more commands under `g0b`:** G0b is archived with its own freeze. Its constants file is hashed into `g0b/frozen.json`, so G1r's values can't live there. G1r copies the page wording into its own constants, so its freeze covers exactly what the lead saw.

**Alternative considered:** a one-off script in `spikes/`. Rejected: the result counts toward the gate, so it needs the freeze and the input checks.

### 2. Qwen's output becomes the review's labels through `ReaderLabels`

`labels.qwen_labels(outputs_path, comment_ids)` reads `g0-outputs.json` and returns `ReaderLabels`:
- `propositions`: for each of the 28 comments, the propositions of its valid calls, by `unit_id`, in output order. Units with none are left out, so the page shows "none", as it did for G0b.
- `files`: every comment maps to the outputs file's SHA-256, so the review is bound to that exact file.
- `failed`: always empty.

It refuses if any call for the 28 comments is invalid, if a comment has no call, or if a `unit_id` isn't in that comment's grid. Run 1 has none of these (33 valid calls), so a refusal means the inputs changed.

**Why:** the page, the review file and the scorer already take `ReaderLabels`, so the adapter is the only new input code. Building G0b-style labels files from Qwen's output was considered and rejected: it would add a copy of model output and an import step, with nothing gained.

### 3. Generalize G0b's review page in two small ways, and fix its navigation

- **Path:** `review_path`, `load_review`, `save_review`, `make_routes` and `review_server` take the review file's path as a parameter. G0b's CLI passes its current path, so its behavior doesn't change. G1r uses `data/work/g1r/review.json` (gitignored).
- **Help text:** `render_page` takes the help line (which names the instructions file) as a parameter, with G0b's text as the default. The definitions come from the caller's constants.
- **Navigation fix:**
  - The top-level "next" button behaves like "Next comment": it marks the current comment done, and it is disabled until every proposition on the screen has a mark.
  - "Previous" still moves freely.
  - The progress line lists the comments not yet done, each a link to that comment, and the first unmarked proposition is focused when a comment opens.
- **Why change shared code instead of copying it:** the page is about 650 lines. A copy would carry the flaw and double the upkeep. `review.py` isn't in G0b's freeze, and G0b's review is finished and scored, so the fix can't change G0b's results. G0b's tests must still pass, and the navigation fix gets its own test.

### 4. Freeze and input checks

- `g1r freeze` writes `data/manifests/g1r/frozen.json` by exclusive create, from a clean tree, as G0b does. It holds:
  - **files, with hashes:** run 1's outputs and manifest, runs 2 and 3's outputs (for run agreement), the dev30 grids, `docs/g1r/lead-review.md`, `docs/g0b/reader-u2m.md`, the rubric, and `g1r/constants.py`;
  - **settings:** the run IDs, the 28 comment IDs, the D definition, the bootstrap B and seed, the run-agreement formula, and the thresholds.
- `g1r review` and `g1r score` refuse when:
  - the current configuration differs from the freeze;
  - `frozen.json` isn't committed (`git ls-files --error-unmatch`, and no uncommitted change to it). That's stop criterion 2.
- **Stop criterion 1** is checked twice: the constants hold the outputs and manifest hashes from `gate.md`, and the freeze can't be written if they don't match.
- **Holdout guard:** the 28 IDs are checked against split1's index, which must place them in dev30 and none in the holdout. This reuses `g0b/guard.py`'s split lookup.

### 5. Scoring: reuse G0b's D, without strata

- `g1r/score.py` calls G0b's `comment_d` with one stratum named "short" for every comment, and pools with its own `disagree_g1r`.
  - It uses `comment_d`, `d_interval` and the ratio helpers unchanged.
  - It applies G1r's minimums: 150 in D's denominator, 28 comments reviewed, and at least 20 with a proposition or a Missing mark.
  - It sets `clears` at D ≤ 0.10 on the point estimate.
- **The Missing rate** is computed from the same per-comment counts.
- **Run agreement:** G0's `Σ min` over (sentence, kind), computed for run 1 against run 2 and run 1 against run 3 on the 28 comments, from the frozen outputs. No review is needed.
- `g1r score` needs a complete review: every proposition marked, and all 28 comments done. If the review isn't complete, it refuses and names each comment and the number of propositions left. It writes `data/manifests/g1r/scorecard.json` by exclusive create, from a clean tree, holding counts, ratios, hashes and minutes open. It never holds statements or text.
- **Why not reuse `disagree` as it is:** it requires two strata and G0b's minimums. A small wrapper is clearer than bending G0b's function.

### 6. The lead's instructions: `docs/g1r/lead-review.md`

This is G0b's `lead-review.md`, adapted:
- "reader A's labels" becomes "the model's propositions";
- the set is the 28 dev30 comments;
- the commands are `g1r review`;
- the time estimate is about 26 minutes;
- the new navigation is described.

It points to the same rules (`docs/g0b/reader-u2m.md` and the rubric v1.1 sections it names). It's hashed into the freeze.

### 7. Privacy and logging (SP-01, SP-02)

- Statements and comment text appear only on the local page and in the gitignored review file, as in G0b.
- Terminal output, the scorecard and the commit messages hold IDs, counts and hashes.
- The page escapes all text and runs under the existing CSP.

### 8. Tests

The feasibility pipeline doesn't require tests, but each new piece gets a small fixture test, matching the repo's practice for G0 and G0b:
- the label adapter, including its refusals;
- the freeze-committed check;
- the scorer: minimums, `clears`, an incomplete review refused, and run agreement on fixture counts;
- the navigation fix (the next button refuses until every proposition is marked, and marks the comment done).

CI runs as now.

## Risks / Trade-offs

- **[The shared page changes under G0b]** → G0b's existing review tests must pass unchanged. G0b's review is finished, so no G0b result depends on the new behavior.
- **[Qwen's statements are rougher than Claude's, and the lead judges wording]** → the instructions repeat `gate.md`: a statement is judged only as far as it identifies the proposition.
- **[The lead knows Qwen is being reviewed]** → it can't be hidden, since `gate.md` names it. The page shows no model name, and the standard is acceptance on review.
- **[Freeze written before the instructions are final]** → `g1r freeze` is the last task before the review. A change after it means a new freeze before the review starts, which is allowed until the first mark.
- **[One run reviewed]** → run agreement is reported next to D (`gate.md`, Known limits).

## Migration Plan

None. New commands and files only. Rolling back means deleting `evaluation/g1r/` and reverting the generalization in `g0b/review.py`.
