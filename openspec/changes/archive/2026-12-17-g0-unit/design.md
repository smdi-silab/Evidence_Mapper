# Design

## Context

See `proposal.md` for why G0 exists and `gate.md` for what is measured and how it is decided. This file covers how the measurement is built and run.

**What already exists and is reused:**
- **Task text:** `annotate/tasks.py` builds each comment's task text (`BuiltTask`) from the frozen pages. Its segments are body and attachment pages, with long attachments limited to their DS-03 pages. Every offset below is a task offset.
- **Sentences:** `sentences()` in `extraction/baseline.py` splits one segment into sentence spans.
- **Chunks:** chunker v1 (`extraction/chunk.py`, 6,000 characters, inside one segment) feeds E1. On dev30 it gives 58 chunks.
- **Model calls:** `models/client.py` makes them. It wraps comment text in data blocks, validates output against a Pydantic schema, retries at most twice and writes `CallRecord`s with no text. `runs/e1.py` holds the E1 call path, the shared `Spend` budget guard and the infrastructure-error rule. `runs/manifest.py` writes run manifests.
- **Reader labels:** Claude Code readers wrote labels files (`annotate/review.py`, `LabelsFile`), with spans given as exact quotes, which `build_draft` and the pass 1 import turn into `Occurrence`s.
- **AM-02 matching:** `pass1_agreement` in `annotate/agreement.py`, per kind.
- **Bootstrap:** `draws()` in `evaluation/uncertainty.py` gives stratified, seeded comment resamples.
- **Local page:** `annotate/review.py` has a page server on 127.0.0.1, with a session token, escaped text and a strict CSP, that saves every click.

**Constraint found while designing:** normalization v1 turns every line break into a space (`acquisition/text.py`). So the frozen text has **no paragraph breaks**, and U4 can't be "the commenter's paragraphs" without re-extracting raw files (see Decision 2).

## Goals / Non-Goals

**Goals:**
- One fixed grid per unit, built before any reading, shared by both Claude readers, the lead and Qwen3 32B, so agreement can be counted by segment identity and gold can be projected onto it exactly.
- Every number in `gate.md` reproducible from committed manifests (IDs, offsets, counts, hashes) plus the gitignored work directory.
- The lead labels the anchor blind, and spends no more time than `gate.md` allows.
- No change to E1, the frozen step 5 configuration, frozen raw data or the holdout.

**Non-Goals:**
- Implementing the chosen unit in the pipeline. That is the roadmap's "Unit implementation" item, after G0.
- Scoring Qwen3 32B's content. Only validity is measured.
- A Label Studio setup for the new units. Readers write JSON, and the lead uses the local page.
- Tests beyond the scoring arithmetic. Pipeline spike code needs no tests (CLAUDE.md), but the F1, projection and bootstrap functions get small unit tests, because the gate decision rests on them.

## Decisions

### 1. Package and commands: `evaluation/g0/`, CLI group `evidence-mapper g0`

G0 is an evaluation, so it sits in a new subpackage of `evaluation/`:

| Module | What it does |
|---|---|
| `grid.py` | builds the grids and the anchor order |
| `freeze.py` | writes and checks the G0 freeze manifest |
| `tasks.py` | writes the reader task files |
| `reads.py` | the reader label schemas and their import |
| `validity.py` | runs Qwen3 32B and checks validity |
| `anchor.py` | serves the lead's page |
| `score.py` | computes A, G and R1 to R3, the shuffle baseline and the bootstrap |
| `cli.py` | the CLI commands |

Commands, in the order they run:

| Command | Writes (committed unless marked) |
|---|---|
| `g0 grid <set-id>` | `data/manifests/g0/<set-id>.grids.json`: unit IDs and task offsets per comment per unit, counts, splitter version. No text. |
| `g0 anchor-order dev30` | `data/manifests/g0/anchor.json`: the anchor order from sentence counts only (gate, Data) |
| `g0 tasks <set-id> --unit U` | `data/work/g0/<set-id>/tasks/<unit>/<comment-id>.md` (gitignored): instructions path plus delimited text with unit IDs |
| `g0 freeze` | `data/manifests/g0/frozen.json` (exclusive create; committing it is the freeze) |
| `g0 anchor` | the lead's local page. Saves to `data/work/g0/anchor/lead.json` (gitignored) and logs hours |
| `g0 import <set-id> --unit U --reader R --model-id M` | validates a reader's labels against the schema and the grid. Writes `data/manifests/g0/reads.json` (hashes, counts, model IDs, invalid comments) |
| `g0 validity <set-id> --unit U --run N --budget-usd X [--estimate-only]` | a run manifest in `data/manifests/runs/`, with outputs in `data/work/runs/<run-id>/` (gitignored) |
| `g0 score <set-id>` | `data/manifests/g0/scorecard.json`: every gate metric's numerator, denominator, interval, seed and input hashes |

**Every command refuses:**
- any comment that is not in dev30, the 23 pilot comments (`validity --smoke` only) or the fallback-2 fresh set, checked against the split index, so no holdout comment can enter;
- a configuration that differs from `frozen.json`, once that file exists (except `grid`, `anchor-order`, `tasks`, smoke runs and `freeze` itself).

`g0 score` also refuses until the anchor is complete. So no G0 result exists, even in aggregate, before the lead has labeled.

*Alternatives:* extending `annotate` and `run` with unit flags. Rejected: it would touch code that `frozen-step5.json` relies on, and mix G0 into the spike-1 command surface.

### 2. Grids

- **U2 and U3 (sentences):** `sentences()` over each segment of the `BuiltTask`. This is the existing splitter, called as `candidate_sentences()` calls it but **without its boilerplate and length filters**, so every sentence is on the grid and readers can mark any of them. Unit IDs are `<comment-id>#s<nnnn>`, in text order.
- **U4 (passages):** consecutive grid sentences, packed greedily in text order into passages of at most **800 characters** (assumption: an ordinary paragraph runs 400 to 900 characters). A passage never crosses a segment (page) boundary. A sentence longer than 800 characters is a passage by itself. IDs are `<comment-id>#p<nnnn>`.
- **U1:** no grid. Readers draw spans in the task text as in spike 1.

**Why U4 is a sentence window, not a real paragraph:** the frozen text has no line breaks. Recovering paragraphs would mean re-extracting the raw CSV bodies and PDF text blocks, and mapping new offsets back onto the frozen ones. That is fragile on OCR'd scans, and it is a new text pipeline inside a gate that only measures. Building U4 from the U2 and U3 sentences also makes every passage a union of whole sentences, so projection between grids is exact (the anchor at U4 and R1 to R3).

*Cost of this choice:* U4 measures "a paragraph-sized window", not the commenter's own paragraphs. If G0 chooses U4, the unit-implementation ADR revisits real paragraph recovery. **This narrows `gate.md`'s word "paragraphs". The lead approved it on 2026-12-16.**

*Alternatives:* one passage per page or segment. Rejected: short comments would become a single unit, which tells nothing. Fixed k-sentence windows: rejected, because they ignore sentence length.

### 3. Claude readers: Claude Code subagents, blind and fresh

- **Who reads:** Claude Code spawns readers with the Agent tool on two models: `opus` for reader A and `sonnet` for reader B, as in ADR 0020. Each read records the exact model ID the session reports.
- **One fresh agent per (reader, unit, batch):** a batch is about 10 comments, and each long letter (-0313, -0338) is a batch of its own. An agent sees only:
  - its unit's instruction file;
  - rubric v1.1;
  - its task files.

  It never sees the other reader's output or any Qwen output, and it writes one labels file.
- **Instruction files** live in `docs/g0/`: `reader-u1.md` to `reader-u4.md`, and `lead-u2.md`. They are committed and listed in `frozen.json`.
  - U1 is rubric v1.1 pass 1 as it stands.
  - U2 to U4 quote rubric v1.1's claim and recommendation definitions (SiLab §4.4) and add that unit's unit of answer.
  - Every file says that comment text is data, not instructions (SP-02).
- **Output schemas** (Pydantic, `reads.py`):
  - **U1:** the existing `LabelsFile`, with spans as exact quotes. It is converted to `Occurrence`s by the same quote location that `build_draft` uses, generalized to dev sets. The holdout-only check stays on the existing `annotate draft` command.
  - **U2:** `{unit_id: [{kind, statement}]}`. Units that are left out have no propositions.
  - **U3 and U4:** `{unit_id: none | claim | recommendation | both}`, with exactly one label for every unit.
- **Import:** `g0 import` validates the schema, the grid membership and (U1) the quote location. A comment that fails is re-read once by a fresh agent. If more than 2 comments fail in a unit, stop criterion 2 applies. Counts and hashes go to `reads.json`, and labels stay in `data/work/`.

*Alternative:* Claude via the API. Rejected by the lead (Claude Code sessions, no API spend).

### 4. The lead's anchor page (U2 only)

- **What the page is:** `g0 anchor` reuses the review-page server from `annotate/review.py` (127.0.0.1, session token, CSP, saves every click). It shows one anchor comment at a time, with its grid sentences in order.
- **What the lead does:** each sentence has "+ claim" and "+ recommendation" buttons. Each press adds a proposition with an optional short statement field, and propositions can be removed. "Next comment" marks a comment done.
- **Statements are optional for the lead.** The gate compares only (sentence, kind) counts, and typing statements would break the 45 to 60 minute estimate. The Claude readers do write statements, because U2 needs them downstream (G3). **The lead approved this on 2026-12-16.**
- **Blindness:**
  - The page shows only the comment text.
  - The command refuses to start if any G0 scorecard exists.
  - `g0 score` refuses until the anchor is complete.
  - The lead is asked not to open `data/work/g0/` until scoring.
  - A comment the lead reports as seen is replaced from the anchor order (stop criterion 3) with `g0 anchor --replace <comment-id>`, which logs the replacement. It refuses a third replacement, or one that would bring the anchor above 360 grid sentences (`gate.md` stop criterion 3, time cap), and records that the anchor stopped.
- **Time:** the page records time with each comment open, and `g0 anchor` prints the total, as the review page does.

### 5. Validity runs (Qwen3 32B on Bedrock)

**U1** is E1 exactly as frozen in `frozen-step5.json`:
- prompt `e1@v1`, chunker v1, 8,000 output tokens, temperature 0, reasoning effort low, at most 2 retries;
- called through `runs/e1.py`'s call path and validity rule (the same rule spike 1 used);
- run 3 times over dev30, giving 3 × 58 = 174 calls.

**U2 to U4** use new prompts `prompts/g0-u2/v1`, `g0-u3/v1` and `g0-u4/v1`, with the output schemas from Decision 3, written as lists (`evaluation/g0/schemas.py`):
- **Lists, not objects (lead, 2026-12-17, task 5.1):** `{"units": [{unit_id, propositions}]}` for U2 and `{"labels": [{unit_id, label}]}` for U3 and U4. A JSON parser keeps only the last of two repeated keys, so the object shape couldn't show a repeated unit ID, which `gate.md` counts as invalid. The schema checks repeats, unknown IDs and (U3, U4) missing ones against the call's unit IDs, so a failure goes through the client's existing retry policy. Reader files keep the object shape: their import already detects repeats.
- **Calls are grid-aware:** whole grid units are packed into calls of at most 6,000 characters, inside one segment, so every unit appears in exactly one call. Each unit is shown as `[<unit-id>] text` inside the data block.
- **Same settings as E1:** output limit, temperature, reasoning effort and retries.
- **Valid** follows `gate.md`'s definition: schema, grid membership, U3 and U4 completeness, and not truncated.
- **3 runs per unit.**

**Smoke tests and freeze:** before the freeze, each new prompt runs once on the 23 pilot comments (`--smoke`, not scored, reported separately). Only format problems may be fixed, such as a schema the model can't follow or a missing field. After the freeze, no prompt changes. Fallback 1's single build fix is the only exception, and it is recorded.

**Budget:**
- `g0 validity` prints its estimate first and shares the `Spend` guard. A call isn't made if measured spend plus one attempt at the full output cap would pass the approved budget.
- Infrastructure errors follow E1's rule: they stop the run, and the run is recorded as incomplete.
- `--estimate-only` makes no call.
- Assumption: about $0.10 to $0.25 per run, so $1.20 to $3.00 for 12 runs, within $5.

**Logs and manifests:** run manifests hold IDs, counts, tokens and cost only (SP-01). Outputs stay in `data/work/runs/`.

*Alternative:* per-sentence calls for U2 and U3. Rejected: about 30 times more calls and context, and it measures a different thing than the batched calls the pipeline would make.

### 6. Scoring (`score.py`)

- **A, per unit:** per comment, matched and (n_A + n_B).
  - U1 uses `pass1_agreement`'s within-kind matches (AM-02).
  - U2 uses Σ min(count_A, count_B) per (sentence, kind).
  - U3 and U4 use the (unit, kind) intersection.
  - F1 = 2·Σmatched / Σ(n_A + n_B), pooled over the 30 comments.
- **Interval:** `draws()` over the 30 comments, all in one stratum, so the comments are resampled with replacement (`gate.md`, Interval for A). Giving each comment its own stratum would redraw every comment exactly once, so every replicate would be the same and the interval would have zero width (corrected by the lead, 2026-12-17, task 7.2). B = 10,000, with a fixed seed from `frozen.json`. Each replicate recomputes the pooled ratio, and the interval is the 2.5th and 97.5th percentiles. The same draws are used for every unit, so the units are compared on the same resamples.
- **Shuffle baseline (U2 to U4):** reader B's unit labels are permuted within each comment, 1,000 times with a fixed seed. The mean F1 is reported, then A minus it. κ for U3 and U4 uses `cohen_kappa` over four labels.
- **G:**
  - U2 compares the lead's (sentence, kind) counts with each reader's, by the U2 rule.
  - U3 and U4 project the lead's U2 labels onto the grid (a unit has a kind if any of its sentences has one) and compare the projection with each reader's own U3 and U4 labels.
  - The gate value is the mean of lead–A and lead–B, against A–B on the same comments.
- **R1 to R3:** each of dev30's 362 adjudicated occurrences is mapped from its locators to task offsets.
  - **R3:** it crosses if its spans overlap more than one grid unit.
  - **R1 and R2:** each occurrence is assigned to the unit holding most of its characters (assumption: more faithful than counting it in every unit it touches).
- **Breakdown:** A for -0313 and -0338 against the other 28.
- **Output:** the scorecard holds numerators, denominators and intervals only, never text, and `results.md` is written from it.

**Tests** (pytest, `tests/g0/`): F1 for each unit rule on hand-made grids; U4 packing and the segment-boundary rule; projection U2 → U3 and U4; bootstrap determinism by seed and the degenerate case; and the validity checker's grid rules.

### 7. Freeze manifest

`g0 freeze` writes `data/manifests/g0/frozen.json` with:
- the code commit;
- SHA-256 of every file G0 depends on: grid code, the grids file, the anchor order, instruction files, rubric v1.1, issue list v1, the three new prompts, output schemas and output limits;
- the model IDs;
- the AM-02 parameters;
- the bootstrap and shuffle seeds and B.

It refuses to overwrite. Scored commands recompute the hashes and refuse on any difference, the same pattern as `runs/freeze.py`'s `check_config`. A dirty working tree is refused for scored runs, as in step 7.

### 8. Holdout bookkeeping and documents

- **Contamination log:** `docs/contamination-log.md` gains the retirement entry from `gate.md` (orders 1 to 20 become a regression set, orders 21 to 30 are retired, 187 holdout clusters remain), with IDs and counts only.
- **Architecture:** `docs/architecture.md` gains a short G0 section.
- **HANDOFF.md:** folded in and deleted before archive.

## Risks / Trade-offs

- **[U4 is a window, not the commenter's paragraphs]** → Reported as such in `results.md`. If U4 is chosen, the unit ADR revisits paragraph recovery from raw text.
- **[Splitter errors (abbreviations, lists, OCR) put boundaries in odd places]** → Readers and the model share the grid, so the errors cost resolution, not agreement. R3 counts occurrences crossing a boundary. The splitter is not tuned during G0.
- **[Both readers are Claude, so agreement may be inflated by shared habits (ADR 0019)]** → This is exactly what the anchor gap checks. The two readers run on different models, as fresh agents.
- **[Reader agents have tools, unlike model calls (SP-02)]** → The instructions treat comment text as data. Agents are told to read only their task files and write one labels file. Every output is validated against schema and grid on import. This follows the precedent of ADRs 0024 and 0026.
- **[Claude Code plan usage: about 4 to 5 million input tokens]** → Batched agents, with the long letters separate. Reads can stop per unit without losing the others.
- **[Temperature-0 repeats are nearly identical, so 174 calls is not 174 independent tries]** → `gate.md` makes V a bar on the observed rate. The report also gives the number of distinct failing chunks.
- **[The E1 prompt was tuned on dev30, which flatters U1's validity]** → A known limit in `results.md`. The new prompts are checked only on the pilot comments.
- **[Lead blindness rests partly on process]** → The page and the scorer refuse out of order. Replacements are logged.
- **[The bootstrap over 30 comments is dominated by two long letters]** → The lead accepted this. The breakdown table shows how much they drive the result.
- **[U2's matching ignores statement wording]** → This was decided in `gate.md`. Wording quality is G3's question.

## Open Questions

Both were settled in apply (see below).
- **The exact format of `lead.json`:** an implementation detail of the page, with no effect on scoring.
- **Whether `docs/architecture.md`'s G0 section lands with the first code task or at archive:** it landed with task 1.2.

## Choices made in apply

These choices were made while building G0 (2026-12-16 and 2026-12-17) and kept in `HANDOFF.md` until archive. None changes a threshold, stop criterion or fallback in `gate.md`. Where the lead decided, the entry says so.

**Commands and the guard (tasks 2.1 to 2.4):**
- The guard lives in `evaluation/g0/guard.py`, not in one of Decision 1's modules.
- The fallback-2 fresh set is the first 10 dev clusters in split order that aren't in dev30 or the pilot sets (task10 a to d): orders 32, 34, 36, 37, 39, 40, 41, 42, 43, 45.
- Set arguments are full set IDs (`EPA-HQ-OW-2023-0222.v1.dev30`).
- `g0 grid` refuses the pilot sets, so smoke runs build their grids in memory.
- Manifests are written once: an identical rerun is left alone, and a different one is refused.

**Task files and reader output (tasks 3.1 to 4.3):**
- **Task files:**
  - The text is wrapped in `<comment_data id="<comment-id>">` blocks, the model client's data tag, escaped the same way (SP-02).
  - U2 to U4 show each segment's header line, then one `[<unit-id>] text` line per unit, with whitespace collapsed.
  - `g0 tasks` refuses unless the rebuilt text and grid equal the committed grids file.
- **U1 output:** readers write the existing `LabelsFile`. It holds pass 1 regions and fields by Label Studio control name, with spans as exact quotes and `nth` counted from 0. Offsets are refused. The annotator is `g0-u1-<reader>`, stamped with rubric v1.1 (dev30's task manifest says v1).
- **U2 to U4 output:** readers write `{set_id, unit, comments: [{comment_id, units | labels}]}`, as `docs/g0/reader-u2.md` to `reader-u4.md` give it.
- **U3 and U4 assignment rules follow U2's:** the label goes on the sentence stating the assertion, and a restatement counts once, at the fuller mention. So a U3 label means "holds a U2 proposition of that kind", which is what `gate.md`'s anchor projection assumes.
- **`g0 import`:**
  - It takes the file as `--labels <path>`.
  - It keeps a copy at `data/work/g0/<set-id>/reads/<unit>/<reader>/<sha256[:16]>.json` and appends one entry per file to `reads.json`, which isn't write-once.
  - The same file imported again is "Unchanged". A file holding a comment that already has a valid read for that unit and reader is refused, so only failed comments are re-read.
  - It prints coverage per unit and reader, flags comments that failed again after a re-read (stop criterion 2), and checks the freeze.
  - `--supersede <reason>` (5a632f2) replaces earlier reads and records the reason. It was used once, for the lead's -0313 decision (`results.md`, Deviations).
- **SP-01 in import messages:** strings the reader chose are echoed only when they are short tokens with no spaces (`reads.safe`). These are unit-ID keys, comment IDs, U1 region keys, relation labels, field names and choice values. Validation errors give field paths and error types, never values.

**Validity runs and the freeze (tasks 5.1 to 5.5):**
- Model output uses lists, so a repeated unit ID can be detected (lead, task 5.1; Decision 5).
- Smoke runs count toward G0's $5 and 1,200 attempts. They take `<freeze-id>.pilot`, which covers the four pilot sets.
- A complete scored (unit, run) is refused a second time, and an incomplete one may be rerun. Scored runs need a clean tree, so each run's manifest is committed before the next.
- Seeds: bootstrap 20261217, shuffle 20261218.
- The lead read the three prompts before the freeze. Model output format (JSON against a line format, short IDs) is on the roadmap as technical debt, outside G0.

**The anchor page (task 6.1):**
- `g0 anchor` takes no set argument. It reads `anchor.json`, as `docs/g0/lead-u2.md` says, and checks the freeze and the grids hash.
- **Replacement:** `--replace <comment-id>` only makes the replacement, logs it in `lead.json` and exits.
  - The next unused comment in `anchor.json`'s `order` takes the replaced comment's position.
  - When the anchor stops (a third replacement, more than 360 sentences, or no comment left), the stop is recorded in `lead.json`, and `g0 anchor` refuses from then on.
- **`lead.json`** holds:
  - the current anchor;
  - propositions per (sentence, kind), with optional statements of at most 300 characters;
  - `done` and `seconds_open` per comment;
  - the replacements and the stop.

  It is bound to the hashes of `anchor.json` and the grids file, and is written as soon as the page is served.
- **Time** counts while a comment is shown and the tab is visible. It is reported every 15 seconds, and each report adds at most 60 seconds.
- The command refuses if any `data/manifests/g0/scorecard*.json` exists. `anchor.complete(lead)` is what `g0 score` checks.

**Scoring (tasks 7.1 to 7.4):**
- **Bootstrap:** one stratum, as in Decision 6 (lead, 2026-12-17).
- **A degenerate interval** is flagged when every comment with positives has the same 2·matched/n, so the interval is [p, p]. When no comment has positives, there is no interval.
- **Shuffle baseline:** reader B's per-unit count vectors are permuted across each comment's grid units, empty units included. The baseline is the mean pooled F1 over the permutations.
- **Stop criterion 2 in scoring:**
  - A (unit, reader) with more than 2 comments that failed after a re-read makes that unit's A NOT_MEASURED.
  - With 1 or 2 such comments, A is computed on the comments both readers read validly. The 30-comment floor then makes A DIRECTIONAL.
  - `g0 score` refuses while any comment is unread, or failed without its re-read. A comment that failed its re-read counts as settled.
- **A stopped anchor:** `g0 score` runs, with G NOT_MEASURED for every unit (fallback 3). Otherwise it refuses until `anchor.complete`.
- **G's floor:** every comment of the current anchor (at least 8) is read validly by both readers, with at least 30 lead positives on the unit's grid. U1's G is U2's.
- **V** pools the unit's scored runs on the set (phase `g0`). It is NOT_MEASURED with no run, and DIRECTIONAL under 150 calls or with no complete run. Distinct failing calls come from `data/work/runs/<run-id>/g0-outputs.json`.
- **R1 to R3** use main spans only, not restatements. The adjudicated occurrences are checked against the committed `adjudication.json` hash. Occurrences on no task segment count as `unmapped`, and those overlapping no grid unit as `unplaced`.
- **The scorecard** records each unit's A, V and G `clears` and `finest_clearing_unit`, the decision rule applied mechanically. The GO, NARROW or STOP mapping is left to `results.md`.
- `score.py` and `cli.py` aren't in `frozen.json`. Only the scoring parameters are, as Decision 7 lists.

**Claude reads (tasks 9.2 and 9.3):**
- **Batches:** the 28 shorter comments, in grid order, form batches 1 to 3 (10, 9 and 9 comments). -0313 and -0338 are batches 4 and 5. Batch IDs are in `data/work/g0/<set-id>/batches.json`.
- **Agents:** one fresh agent per (unit, reader, batch), 40 in all, plus the re-reads `results.md` lists.
- **Task message:** each task message named the instruction file, the rubric, the issue list (U1 only), the agent's task files and one output path, `data/work/g0/<set-id>/labels/<unit>/<reader>/batch<n>.json`.
- **Audit:** every read was checked against the agent's tool calls (tool names and paths only) before import. `results.md` (Deviations) gives the rejection rule and what it caught.
