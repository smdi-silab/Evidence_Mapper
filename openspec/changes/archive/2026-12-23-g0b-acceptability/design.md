# Design

## Context

`proposal.md` says why G0b exists, and `gate.md` says what is measured and how it is decided. This file covers how the measurement is built and run.

**G0's tooling is reused** (`pipeline/src/evidence_mapper/evaluation/g0/`, about 4,100 lines, `evidence-mapper g0 …`):
- grids (`grid.py`);
- reader task files (`tasks.py`);
- reader label import and its U2 schema (`reads.py`);
- Qwen3 32B validity runs with the shared spend guard (`validity.py`, `schemas.py`);
- the lead's local page, with its server, session token, CSP, saving every click and timing (`anchor.py`);
- U2 count matching, the bootstrap and the shuffle baseline (`score.py`);
- the freeze pattern (`freeze.py`);
- the set guard (`guard.py`).

**Constraints found while designing:**
- **Some G0 files are frozen.** G0's `data/manifests/g0/frozen.json` lists `evaluation/g0/grid.py`, `extraction/baseline.py`, `docs/g0/*.md`, the G0 prompts and schemas, and G0's grids and anchor files. `gate.md` forbids changing any of them. G0b uses them unchanged, and adds its own files beside them.
- **One G0 check needs a parameter.** `run_validity` refuses any prompt other than G0's fixed `PROMPTS[unit]` (`g0-u2@v1` for U2). G0b needs `g0-u2@v2`, which takes one backward-compatible parameter there (Decision 5). `validity.py` isn't in G0's freeze.
- **The anchor pool, from split1's metadata:** 144 dev clusters, of which 53 comments are already annotated (dev30 and task10 a to d), leaving **91 never-annotated dev clusters**. In split order they start at orders 32, 34, 36, 37, 39, 40, …. The first 10 are G0's unused fallback-2 fresh set.
- **The reader U2 output needs no new schema.** Memoryless U2 has the same shape as G0's U2: `{unit_id: [{kind, statement}]}`, and for the model `{"units": [...]}`. Only the instructions and the prompt change.

## Goals / Non-Goals

**Goals:**
- Measure A, V and D exactly as `gate.md` defines them, from committed manifests plus the gitignored work directory.
- The lead judges by the same rules text the readers follow.
- A review the lead can do in 30 to 45 minutes: one screen per comment, one click per proposition.
- Change no file that G0's or step 5's freeze lists, no frozen raw data, and nothing in the holdout.

**Non-Goals:**
- Implementing memoryless U2 in the pipeline (the unit-implementation item, after G0b).
- Blind labeling by the lead. It was replaced by the review (lead, 2026-12-18).
- U1, U3, U4 and resolution lost.
- Reviewing reader B, or judging statement wording (G3).
- Detecting reference-list fragments in the splitter (roadmap, unit implementation).
- Tests beyond the arithmetic the decision rests on (CLAUDE.md: pipeline spike code needs no tests). As in G0, D's computation, the review's completeness check, the anchor rule and the cut get small unit tests.

## Decisions

### 1. Package and commands: `evaluation/g0b/`, CLI group `evidence-mapper g0b`

The new subpackage imports from `evaluation/g0/` and doesn't edit G0's frozen files.

| Module | What it does |
|---|---|
| `guard.py` | the G0b scopes: dev30 (A, V), pilot (smoke runs only), anchor pool (the 91 clusters). The holdout is refused by name. |
| `anchor_set.py` | sentence counts for the pool, the anchor rule (strata and cuts) and the cut grid |
| `constants.py` | the review wording, the reason list, the seeds (frozen) |
| `freeze.py` | writes and checks `data/manifests/g0b/frozen.json` (G0's pattern) |
| `validity.py` | G0b's run naming, its $1 and 300-attempt ledger, and the repeat-run check (added in apply; Decision 5) |
| `review.py` | the lead's review page and its file (Decision 6) |
| `score.py` | A, V and D, and the reported metrics; writes the scorecard |
| `cli.py` | the commands |

Commands, in the order they run:

| Command | Writes (committed unless marked) |
|---|---|
| `g0b anchor-order` | `data/manifests/g0b/anchor.json`: per pool comment, grid sentence count and stratum; the chosen anchor, and each long comment's cut. No text. |
| `g0b grid` | `data/manifests/g0b/anchor.grids.json`: G0's `comment_grid()` output for the anchor, keeping only the first 60 sentences for a long comment. Unit IDs and offsets only. |
| `g0b tasks --set {dev30,anchor}` | reader task files in `data/work/g0b/<set>/tasks/` (gitignored), in G0's task format: `<comment_data>` blocks, one `[<unit-id>] text` line per grid sentence |
| `g0b freeze` | `data/manifests/g0b/frozen.json` (exclusive create; committing it is the freeze) |
| `g0b import --set {dev30,anchor} --reader {a,b} --model-id M --labels F` | validates against G0's U2 reader schema and the grid. Refuses reader B on the anchor. Appends to `data/manifests/g0b/reads.json`. |
| `g0b validity --run N --budget-usd X [--estimate-only] [--smoke]` | a run manifest in `data/manifests/runs/`, outputs in `data/work/runs/<run-id>/` |
| `g0b review` | the lead's page. Saves to `data/work/g0b/anchor/review.json` (gitignored), bound to the hash of reader A's anchor labels. |
| `g0b score` | `data/manifests/g0b/scorecard.json`: every gate metric's numerator, denominator, interval, seed and input hashes |

**Every command refuses:**
- a comment outside its scope (the guard);
- a configuration that differs from `frozen.json`, once that file exists (except `anchor-order`, `grid`, `tasks`, smoke runs and `freeze`);
- a dirty tree, for scored runs and `score`.

*Alternative:* add a `u2m` unit to G0's `Unit` enum and `g0` commands. Rejected: it would put G0b's scopes and freeze into G0's code, and every G0 command would have to tell the two gates apart.

### 2. The anchor (gate.md, Data)

- **Counts:** `anchor-order` builds each pool comment's `BuiltTask` (DS-03 page limits applied, as for dev30) and runs G0's `comment_grid()` on it, recording only sentence counts. A person doesn't read the text, and the counts only use it to compute sentence numbers, as in G0's `anchor-order`.
- **Excluded:** comments with fewer than 5 sentences.
- **Short stratum:** comments with 5 to 40 sentences, in split order, until the stratum holds at least 150 sentences.
- **Long stratum:** comments with more than 40 sentences, in split order, the first 2. Each is cut to its first 60 grid sentences, in text order across its segments.
- **IDs:** the cut grid keeps G0's IDs (`<comment-id>#s0001` to `#s0060`), so reads and the review join on IDs alone.
- **Cap:** `anchor.json` records the total and refuses an anchor above 330 sentences. If the strata as defined would go above it, `anchor-order` stops and reports, and the lead decides. Nothing is adjusted silently.
- **No spares:** the review has no blindness to protect, so there is no replacement rule.

*Alternative:* a random sample of sentences from long comments. Rejected: memoryless U2 makes a contiguous cut valid, and both the reader and the lead need surrounding context.

### 3. Instructions: one rules text for both

- **The readers' file:** `docs/g0b/reader-u2m.md` is G0's `reader-u2.md` with two changes:
  - **"Which sentence"** says: list a proposition under every sentence that states it, and within one sentence list it once. Then: "A copy of a page or letter pasted again (rubric §1.1, duplicate text) is read only in its first copy."
  - The rubric §2.3 restatement rule and the fuller-mention rule are named as **not applying**.

  Everything else is G0's wording: §1.1, §1.2, §2.1 to §2.3 and §2.5, SP-02, and the output format.
- **The lead's file:** `docs/g0b/lead-review.md` contains no rules of its own.
  - It says: read `reader-u2m.md`'s "What counts" and "Which sentence" sections, and the rubric sections they name.
  - It then gives `gate.md`'s definitions of Agree, Disagree and Missing, including the splitting cases, word for word, and explains the page.

*Alternative:* a short summary for the lead. Rejected: that repeats G0's unequal setup.

### 4. Reads

- **Agents:** fresh Claude Code agents, `opus` for reader A and `sonnet` for reader B (ADR 0020), as in G0. The exact model IDs are recorded.
- **Batches:**
  - dev30, both readers: G0's 5 batches (the 28 shorter comments in 3 batches, then -0313 and -0338 alone);
  - the anchor, reader A only: one batch per stratum.
  - That's 12 agents, plus any re-reads.
- **What an agent reads:** only `reader-u2m.md`, the rubric and its own task files. Each writes one labels file with the Write tool.
- **The task message,** from the start, carries the wording G0 had to tighten during its runs: read the rubric first, no scripts, Write tool only.
- **Audit:** every read is checked against the agent's tool calls (tool names and paths only) before import. G0's rejection rule applies unchanged.
- **-0313:** the instruction file says from the start to apply only the rubric sections it names, so G0's re-read decision isn't needed.

### 5. Validity (`g0b validity`)

- **The prompt:** `pipeline/prompts/g0-u2/v2.md` is `v1.md` with its "Once per block" rule replaced by the memoryless rule, the duplicate-text rule kept. Nothing else changes: schema `g0_u2_output.v1`, call packing (6,000 characters, whole sentences, one segment), output limits, temperature 0, reasoning effort low, at most 2 retries, and Bedrock `qwen.qwen3-32b-v1:0`.
- **Parameters added to `run_validity`:** `expected_prompt: str | None = None`. When it's `None` the check is G0's, so G0's behavior and tests are unchanged.
  - **Added in apply (2026-12-18):** `run_validity` also hardcoded G0's run-ID stage, phase and notes, so G0b runs would have been filed as G0's, counted in G0's ledger and seen by its repeat check. A second keyword parameter, `naming: RunNaming = G0_NAMING`, carries the run-ID stage and unit tag, phase, variant and the ceiling named in the notes. Its default is G0's, so G0's behavior and tests are unchanged. G0b's ledger, ceilings and repeat check are in `evaluation/g0b/validity.py`.
- **Run identity:** run IDs are `run-<ts>-g0b-qwen3-32b-u2m-run<n>`, with phase `g0b`.
- **Budget:** one spend guard over every G0b run: $1 and 300 attempts, smoke runs included.
- **Infrastructure errors** follow G0's rule.
- **Smoke run:** once on the 23 pilot comments, before the freeze. Only format fixes are allowed.

### 6. The review page (`g0b review`)

It builds on G0's anchor page server (`anchor.py`: 127.0.0.1, session token, CSP, escaped text, saving every click, timing):
- **One comment per screen,** every grid sentence in order, so context is on the page.
- **Under each sentence:** reader A's propositions, each with its kind and statement, and two buttons, **Agree** and **Disagree**.
  - After Disagree, an optional reason appears: one click from the frozen list (not a proposition, wrong kind, wrong sentence, repeat on this sentence, other).
- **Every sentence,** including ones showing "none", has **+ Missing claim** and **+ Missing recommendation**. Each press adds one Missing mark, and a mark can be removed.
- **Definitions:** the header of every screen shows `gate.md`'s definitions of Agree, Disagree and Missing, word for word.
- **Next comment** is enabled only when every proposition on the screen has a mark. The comment is then done, and it can be reopened.
- **Keyboard:** A for Agree and D for Disagree on the focused proposition, and J and K to move.
- **No reader or model name** is shown.

**Saving:** `review.json` holds:
- per proposition: its index in reader A's list and its mark;
- per sentence: the Missing marks with their kind;
- the time open per comment, and the SHA-256 of the reader A labels file it reviews.

**Refusals:** the page refuses to start unless reader A's anchor reads are imported and valid, or limited as stop criterion 2 allows. If reader A's labels change after the review begins, the hash binding refuses the old review.

*Alternative:* Agree or Disagree on whole sentences. Rejected by the lead (2026-12-18): too coarse, since one wrong proposition out of three would count as one disagreement.

### 7. Scoring (`g0b score`)

- **A:** G0's `grid_agreement` and `pooled` on dev30, with G0's bootstrap (one stratum, B = 10,000, comment draws) and shuffle baseline. New seeds, frozen.
- **V:** G0's `_validity` logic over G0b's runs (phase `g0b`). Plain and adjusted Wilson, as in G0.
- **D:**
  - (Disagree marks + Missing marks) ÷ (reader A's anchor propositions + Missing marks), pooled over the anchor.
  - Its interval comes from the comment-clustered bootstrap over the anchor comments, reported but not the bar.
  - Reported alongside: D by kind and by stratum, the split between Disagree and Missing, and the reason counts.
- **Refusals and states:**
  - `score` refuses unless every proposition has a mark and `review.json` is bound to the imported labels' hash.
  - Floors, DIRECTIONAL and NOT_MEASURED states follow `gate.md`, with G0's `Status` values.
- **Output:** the scorecard records `clears` for A, V and D and the decision rule's result. The GO or STOP mapping is left to `results.md`.

### 8. Freeze (`data/manifests/g0b/frozen.json`)

It holds the code commit and the SHA-256 of:
- G0's `grid.py` and `extraction/baseline.py` (reused, and unchanged by G0b);
- `anchor.json` and `anchor.grids.json`, and the dev30 grids file by its G0 hash;
- `docs/g0b/reader-u2m.md` and `lead-review.md`;
- `evaluation/g0b/constants.py`;
- rubric v1.1 and issue list v1;
- prompt `g0-u2/v2`, schema `g0_u2_output.v1` and `output-limits.v1.json`.

It also holds:
- the model IDs (Bedrock, and the Claude readers);
- the U2 matching rule's name, the D definition's version, B and the seeds;
- `gate.md`'s thresholds.

It refuses to overwrite. Scored commands recompute it and refuse on any difference.

### 9. Documents

- `docs/architecture.md` gains a short G0b section, with the first code task.
- `docs/contamination-log.md` gains no entry: G0b doesn't touch the holdout.

## Risks / Trade-offs

- **[Seeing Claude's labels first pushes the lead toward Agree]** → The lead accepts this (`proposal.md`, known limits). What is measured is acceptance on review, which is how G1's gold would be made. The Missing marks and reasons are reported, so a reader can see whether the review found anything.
- **[Misses are harder to see than errors]** → Every sentence has Missing buttons, including those showing "none". The split between Disagree and Missing is reported.
- **[Only Opus is reviewed]** → G1 would use one drafting model. Reader B's acceptance stays unmeasured, a known limit.
- **[Memoryless raises counts where commenters repeat themselves, so A isn't comparable with G0]** → Reported as a known limit. G0 is only context here.
- **[The cut of a long comment may start mid-argument]** → Reader A and the lead see the same cut.
- **[Scanned or garbled pages in the pool]** → The rule is fixed before reading. Their effect shows in D by stratum and per comment.
- **[The Claude Code usage limit may interrupt the reads]** → Batches are small and independent. A read that doesn't finish is re-run by a fresh agent, and counted under stop criterion 2's re-read rule only if its import failed.
- **[`run_validity` gets a parameter]** → It's backward-compatible, and G0's test suite must pass unchanged, which is part of task acceptance.
- **[The anchor uses up to about 15 of the 91 reserved clusters]** → They're recorded in `anchor.json`. G1's dev planning starts from the rest.

## Open Questions

None that change the approach or the tasks. The exact format of `review.json` is an implementation detail, bound by hashes.
