# Label Studio setup for annotators (spec 006, FR-11; ADR 0017)

Each annotator runs their own copy of Label Studio on their own machine. Nothing is hosted, and nothing is shared over the network. The lead gives you a task file, and you send back an export file. Comment text stays on your machine.

- **Pinned version:** `label-studio==1.23.2`. Every setting below was checked against that version's source code (plan 006, "Label Studio facts"). Don't upgrade without a plan change.
- **Prerequisites:** `uv` (already used by the pipeline) and a clone of this repository.

## 1. Install (once)

```bash
uv tool install label-studio==1.23.2
uv tool list                  # must show: label-studio v1.23.2
```

`uv tool` installs Label Studio in its own environment, separate from the pipeline's dependencies. It needs no Docker.

**Don't run `label-studio` directly, not even `label-studio --version`.** In 1.23.2:
- `--version` doesn't just print the version: it then starts the full server on every network interface and opens a browser;
- with the current `sentry-sdk` (3.x), any `label-studio` command crashes at startup (`TypeError: Unknown option 'send_default_pii'`) unless error reporting is turned off first. The crash happens before any report is sent.

The start script in §2 sets everything first.

## 2. Start (every session)

From the repository root, with your annotator name (the same name the lead uses with `annotate import --annotator`):

```bash
docs/annotation-setup/start-label-studio.sh alice
```

Then open <http://127.0.0.1:8080> and create a local account. The account exists only in your data folder. The **first** start sets up the database and can take several minutes before the page loads. Stop Label Studio with Ctrl+C.

The script checks that 1.23.2 is installed, then sets these before Label Studio loads. Each one is needed:

| Setting | Default in 1.23.2 | Why we set it |
|---|---|---|
| `LABEL_STUDIO_BASE_DATA_DIR=data/work/label-studio/<you>` | your OS user-data folder | Keeps Label Studio's database, which holds comment text and your labels, under `data/work/`, which git ignores. The environment variable takes precedence over `--data-dir`. |
| `--internal-host 127.0.0.1` | `0.0.0.0` (every network interface) | Only your own machine can reach the server. |
| `--no-browser` | opens a browser | You open the page yourself. |
| `COLLECT_ANALYTICS=false` | on | Turns off usage analytics: the backend's event log, the browser's `/__lsa` beacons, and the tracking iframe and Google Tag Manager on the login pages. |
| `SENTRY_DSN=` and `FRONTEND_SENTRY_DSN=` (empty) | Heartex's Sentry project | Turns off error reports. They're on by default and aren't covered by the analytics switch, and a report can include request data, which could include comment text. Also avoids the startup crash above. |
| `LATEST_VERSION_CHECK=false` | on | Stops the startup request to PyPI. It sends no data, but with it off Label Studio makes no outbound calls at all. |

Checked on 2026-12-04 with the script: the server listened on `127.0.0.1:8080` only, served the login page, and the process had no connections off the machine.

## 3. Create the project (once per pass)

1. **Create Project**, named after the set and pass, for example `EPA-HQ-OW-2023-0222.v1.task10 pass 1`.
2. **Labeling Setup → Custom template → Code:** paste the committed configuration.
   - Pass 1: `data/manifests/annotation/configs/pass1.issues-<version>.xml`
   - Pass 3: `data/manifests/annotation/configs/pass3.xml`

   Don't edit it. The pipeline rejects values the configuration doesn't offer.
3. **Data Import:** the task file from the lead (`data/work/annotation/<set-id>/pass1.tasks.json` or `pass3.tasks.json`). Don't add any other data.
4. Leave machine learning, cloud storage and webhooks unset.

## 4. Labeling rules the tool can't enforce

Follow [the rubric](annotation-rubric.md). In addition:

- **Work alone.** Don't look at the other annotator's work, or at any model output, before you submit (rubric §5).
- **Submit each task once.** Don't reopen a submitted task to edit it. The time you spend on each task (`lead_time`) is measured (assumption A-05), and editing after submission muddies it. If you must fix something, tell the lead; the report flags edited annotations.
- **Header lines** such as `[Attachment 1, page 3]` aren't comment text. A span must not start or end on one. A span **may** run across a page boundary: select from the end of one page into the next. The import splits it into one locator per page.
- **Region labels (pass 1):**
  - `CLAIM` or `RECOMMENDATION`: one region per occurrence. Fill in its fields in the panel.
  - `EVIDENCE`: the evidence passage. Set `source_type`, `included` and `link_basis` on the region, then draw an `evidence_for` relation **from** the evidence **to** each occurrence it supports. If one passage is an *explicit* link for one occurrence and an *inferred* link for another, draw **two overlapping EVIDENCE regions**, one for each link basis.
  - `RESTATEMENT`: a restatement of an occurrence (rubric §2.3), related to it with `restates`.
  - `SCOPE_SPAN`: a qualifier located elsewhere in the text (rubric §2.4, §2.6), related to its occurrence with `scope:<field>`.
  - `CUE`: the cue words ("because", "therefore") of a stated premise. Draw `justified_by` **from** the recommendation **to** the claim, and `cue` from the cue region to that claim.
- **Notes** may quote the comment. They stay local, but keep them short.

## 5. Export and hand over

1. **Export → JSON** (not "JSON-MIN", CSV or any other format).
2. Save it as `data/work/annotation/<set-id>/exports/<you>.pass<k>.json` on the lead's machine. Send it to the lead over the team's approved internal channel, never by email to outside addresses.
3. The lead runs `evidence-mapper annotate import <file> --set <set-id> --pass <k> --annotator <you>`.

## 6. Setup check (once, before the pilot; tasks T1b)

**Done on 2026-12-04,** driven by a headless browser, which is no substitute for a person's eyes but exercised the same UI. All 1,400 browser requests went to `127.0.0.1`; field blocks showed only for their region label; `lead_time` grew from 54.6 to 88.5 seconds on a reopen (so: submit each task once); the export is committed as the test fixture. Repeat the steps below only after a Label Studio upgrade.

This confirms that the pinned version behaves as the plan says, using made-up text only.

1. Start Label Studio as in §2: `docs/annotation-setup/start-label-studio.sh setupcheck`.
2. Open the browser's developer tools on the **Network** tab, and keep it open the whole time.
3. Create a project with the pass 1 configuration made from the fixture issue list: `docs/annotation-setup/check-pass1.xml`. Import `docs/annotation-setup/check-task.json`.
4. Label the regions listed in `docs/annotation-setup/check-steps.md`. They include a span across the page boundary and one containing the non-ASCII character.
5. Submit. Reopen the task, wait 30 seconds, add an evidence note (Update stays disabled until something changes), then update it. This tests whether `lead_time` grows on a reopen.
6. Export as JSON and send the file to Claude Code. It's committed as `pipeline/tests/fixtures/ls_1_23_2_export.json` (made-up text only), and `annotate import` must accept it.
7. Report:
   - any network request to a host other than `127.0.0.1`;
   - whether each per-region field block appeared only for its region label;
   - the `lead_time` values before and after the reopen (shown in the export).

Delete `data/work/label-studio/setupcheck` afterwards.

## 7. Holdout annotation: Claude drafts, the lead reviews (spec 006 FR-12 to FR-25; ADR 0024)

From 2026-12-10, Claude Code drafts the holdout and the lead reviews every item (ADR 0024). The lead no longer labels in Label Studio. The earlier workflow (the lead labels alone, ADRs 0019 and 0022) is in this file's git history.

**Rules that still apply:**
- The lead doesn't review dev model output or dev scores, and doesn't suggest or judge prompt changes, until holdout annotation ends (ADR 0022 item 9).
- Claude Code reads holdout text for drafting only. It never changes a file `frozen-step5.json` lists, and never passes holdout text to Claude (chat).
- Holdout pairs (pass 3) are labeled by a Claude Code agent, blind to variant and stratum, and the lead reviews the positive labels (ADR 0026, replacing ADR 0022 item 12). The tooling is spec 008; see "Pass 3" below.

### For the lead: reviewing a batch
When Claude Code says a batch is ready:

1. In a terminal, from the `pipeline/` folder, run:
   ```bash
   uv run evidence-mapper annotate review EPA-HQ-OW-2023-0222.v1.holdout --batch N
   ```
   A page opens in your browser. If it doesn't, open the link the terminal prints. It works only on your machine.
2. **For each comment:** read the highlighted passage, then the draft under it. Click one button:
   - **Agree:** the item is right.
   - **Disagree:** the item is wrong. Say what's wrong in the note box, and Claude Code will redraft it. With no note, the item is simply dropped.
   - **Not sure:** you can't tell. It is kept and flagged. A note helps.

   Blue highlights are claims, orange are recommendations, and underlined passages are evidence. Click a highlight to jump to its card.
3. **At the end of each comment:** if something was missed, describe it in the box and click **Save**. Tick **Done with this comment**. Then click **Next →**.
4. Every click is saved as you go. When you finish, or want a break, press **Ctrl+C** in the terminal. Run the same command again to carry on where you left off.
5. Tell Claude Code how long the review took (in hours). Claude Code redrafts anything you disagreed with or noted as missed, and those items come back for another look.

### For Claude Code: each batch
1. `annotate tasks <split-id> --holdout --set holdout --next N --issues ../data/manifests/issues/issues.v1.json`.
2. Write the batch's items into `data/work/annotation/<set-id>/drafts/labels.json`, keeping earlier batches as they are. Follow rubric v1.1 and issue list v1. Give each span as its exact text (`quote`, with `nth` when it repeats) and every field the pass 1 configuration has.
3. `annotate draft <set-id>`, then `annotate import <draft.json> --set <set-id> --pass 1 --annotator claude-draft --replace`.
4. Ask the lead to review. Then `annotate review-apply <set-id>`, and redraft from `drafts/redraft.json`. List each handled key in `drafts/handled.json`, re-import, and ask the lead to review again until no item is unreviewed.
5. `annotate batch-log <set-id> --batch N --hours H` (the lead's review hours), then `annotate adopt <set-id> --reviewed`.
6. **After the batch that reaches order 20:** `annotate timing`. Claude (chat) re-projects from `timing.md`, and the lead picks a stop from time alone (`annotate stop`).
   - **Early stop (FR-26, ADR 0025):** to stop at the comments already adopted, below the floor, run `annotate stop <set-id> --at adopted --adr NNNN` with the ADR that allows it. Batches built past the stop are marked withdrawn. Then take them out of `drafts/labels.json`, run `annotate draft`, re-import with `--replace`, and check that `adopt` doesn't need re-running (or re-run `adopt --reviewed`) before pass 2.

### Pass 2
Once pass 1 reaches the stop:
1. Claude Code runs `annotate groups <set-id> --proposer claude-draft`, merges `EQUIVALENT` members in `groups.json`, and pairs each flag in `flags.json`.
2. The lead runs `annotate review <set-id> --groups` and answers **Keep** or **Change**, with a reason, for each group and flagged pair.
3. Claude Code redrafts the changes, and then `annotate groups-review <set-id> --reviewer <lead>`.

**Committed:** `tasks.json`, `annotations.json` (with retired imports), `adoption.json`, `holdout-log.json` (hours and review counts) and `timing.md`. These hold IDs, hashes and counts, never text. Drafts, review files, groups and flags stay local.

### Pass 3 (spec 008, ADR 0026)
Done once, after step 7. Commands run from `pipeline/`.

**For Claude Code:**
1. `annotate pool <split-id> --seed N` draws the stratified pool from the step 7 outputs and writes `pool.json` (commit it). Tell the lead only the total size until the review is done (plan 008 §6).
2. `run holdout b-p1 <split-id> --budget-usd X` runs B's P1 on every pool pair.
3. `annotate pass3-tasks <split-id> --seed N` writes blind task slices of 100 to `data/work/annotation/<set-id>/pass3/{first,second}/` and the committed `pass3.json`.
4. Start one fresh agent per slice, and a separate fresh agent for the second reading. Give each only its task file, `docs/pass3-labeling-agent.md`, the rubric and the issue list, and the path of its labels file.
5. `annotate pass3-import <set-id> --labels <files> --annotator claude-draft` (first reading) and `--annotator claude-draft-2` (second reading).

**For the lead:** `annotate review-pairs <set-id>` opens a local page with only the positive labels. Click Agree, Not sure or "It's actually…" for each; every click is saved. Press Ctrl+C when done and tell Claude Code roughly how long it took.

**Then Claude Code:** `annotate pass3-log <set-id> --hours H` and `annotate pass3-adopt <set-id>` (writes the reference and the committed `pass3-adoption.json`).
