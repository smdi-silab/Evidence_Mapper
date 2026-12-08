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

## 7. Holdout annotation (spec 006 FR-12 to FR-18; experiment design v1 §4 step 6)

The lead annotates the holdout alone, in split order, under rubric v1.1 and issue list v1 (ADRs 0019, 0022). **The lead runs every holdout command.** Claude Code doesn't open `data/work/annotation/<freeze-id>.holdout/` or `data/annotations/holdout/`, and never runs a holdout command on the real split (AM-06). Once you have read a holdout comment, don't review dev model output or dev scores, and don't suggest or judge prompt changes (ADR 0022 item 9). Note the date of your first holdout read in `docs/contamination-log.md`.

**Once:** start Label Studio as in §2 with a holdout data folder, `docs/annotation-setup/start-label-studio.sh holdout`, and create **one** project, `EPA-HQ-OW-2023-0222.v1.holdout pass 1`, with `data/manifests/annotation/configs/pass1.issues-v1.xml`. Use the regenerated file: it has the `flag` choice.

**Each batch** (stop only at the end of a batch, never by choosing comments; design v1 §3.2 step 4):

1. Build it: `uv run evidence-mapper annotate tasks EPA-HQ-OW-2023-0222.v1.split1 --holdout --set holdout --next N --issues ../data/manifests/issues/issues.v1.json`. The first batch locks the rubric and issue list hashes; any later change to either file is refused.
2. **Data Import** `data/work/annotation/EPA-HQ-OW-2023-0222.v1.holdout/pass1.batch-<n>.tasks.json` into the same project, and label it. Tick **flag** on an occurrence that relates to one in another comment; you'll turn flags into pairs in pass 2.
3. Export the **whole project** as JSON (§5) and import it, replacing the earlier import: `uv run evidence-mapper annotate import <export> --set EPA-HQ-OW-2023-0222.v1.holdout --pass 1 --annotator <you> --replace`.
4. Log your hours for the batch: `uv run evidence-mapper annotate batch-log EPA-HQ-OW-2023-0222.v1.holdout --batch <n> --hours H`.

**After the batch that reaches order 20** (it includes the first two long letters): run `annotate timing EPA-HQ-OW-2023-0222.v1.holdout`, share `timing.md` with Claude (chat) for the re-projection, then record the stop from time alone: `annotate stop EPA-HQ-OW-2023-0222.v1.holdout --at {floor,target,ceiling}` (30, 75 or 100 clusters). You can lower it later at the end of a batch, never raise it.

**Pass 2,** once the built clusters reach the stop:

1. `annotate adopt <set-id> --annotator <you>`: your labels become the reference (no adjudication).
2. `annotate groups <set-id> --proposer <you>`, then edit `data/annotations/holdout/<set-id>/groups.json` (merge `EQUIVALENT` members; same issue and kind) using the local page `data/work/annotation/<set-id>/groups.html` (flagged occurrences are marked). Rerun `annotate groups` to validate.
3. In `data/annotations/holdout/<set-id>/flags.json`, add a pair `{"a": <group ID>, "b": <group ID>, "note": …}` for each flag, or list the occurrence under `dismissed`.
4. Positive review: in `groups-review.json`, give every group with two or more members a `decision` (`kept` or `changed`) and a `reason`. Then `annotate groups-review <set-id> --reviewer <you>`.

The groups, flags and review files stay local; their hashes go to the committed `holdout-log.json`. Commit `tasks.json`, `annotations.json`, `adoption.json`, `holdout-log.json` and `timing.md` from `data/manifests/annotation/<set-id>/`. Holdout pass 3 waits for its own spec (design v1 §5.3.2).
