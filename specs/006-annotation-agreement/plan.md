# Plan 006: Annotation in Label Studio and agreement measurement

- **Spec:** [spec.md](spec.md) (approved 2026-12-03)
- **Status:** Approved by the lead, 2026-12-03 (with decisions 1–4: Sentry and version check off in setup; same-span ID suffix; `agree1`; cross-page spans allowed, header-touching spans refused)
- **Holdout amendment plan (FR-12 to FR-18):** Approved by the lead, 2026-12-08, with decisions 1–4 (holdout groups file gitignored; `agreement` refused on the holdout; a stop never below what is built; `flag` in every regenerated pass 1 config). See [Holdout amendment](#holdout-amendment-fr-12-to-fr-18) at the end.

## Approach
A new pipeline package, `evidence_mapper.annotate`, with a Typer sub-app `evidence-mapper annotate …` next to `split`. Everything runs offline, from files. Label Studio is a separate program, installed and run by each annotator. The pipeline doesn't import it and never talks to it over the network. Exchange happens only through the task files the pipeline writes and the JSON exports the annotators send back (ADR 0017).

The work runs in this order:
1. Set up Label Studio and check it against a synthetic task. Its export becomes the test fixture for the real export format.
2. Build tasks.
3. Generate the configurations.
4. Import.
5. Measure pass 1 agreement.
6. Adjudicate.
7. Build groups (pass 2).
8. Build pairs (pass 3).
9. Measure pass 3 agreement.
10. Measure timing and write the report.

Each step reads and writes files and refuses bad input, naming what's wrong. Steps 1 to 6 can be built and tested with a fixture issue list. **Running the real pilot needs issue list v0** (spec Q2: Claude (chat) drafts it from the preamble of -0001, and the lead approves it).

### Label Studio facts, checked against the pinned version
**Pin: `label-studio==1.23.2`** (PyPI, 2026-09-29, the latest release; wheel SHA-256 `c575b255…651137`).

I checked each item below in **that wheel's own source**: the Python settings and the bundled frontend `web/dist/apps/labelstudio/358.js`. I also read the docs at labelstud.io, but no docs page names the version it describes, and several items aren't in the docs at all. So the source is the authority here. The setup check in task 1 confirms the format end to end.

| Fact | 1.23.2 behaviour (where) | How the plan uses it |
|---|---|---|
| **Span result** | `{id, from_name, to_name, type: "labels", value: {start, end, text, labels[]}}`. **Setup check (T1b):** `text` writes a line break as a literal backslash and `n`, and adds one where a selection touches a line end, so it can differ from the slice at its offsets. | Import reads `start`, `end`, `text` and `labels`, and compares `text` after reading escaped line breaks as line breaks and ignoring whitespace at either end. |
| **Offset units** | **Corrected by the setup check (T1b, 2026-12-04).** Reading the source suggested UTF-16 code units (JS `substring`), but a real 1.23.2 export counts **code points**: spans after a non-BMP character match only as code points. Docs: every space counts. | Import reads offsets as Python code points; the offsets are the source of truth. Tested with a non-BMP character, and a UTF-16 export is refused. The real freeze has **0** non-BMP characters, so this is a guard. |
| **Per-region fields** | Results for one region **share its `id`**: docs ("Each result ID is the same as the region ID that it applies to"). No `parent_id` for per-region controls (`parentID` is only for region hierarchy). | Import groups results by `id`. |
| **Relations** | `serialize: {from_id, to_id, type: "relation", direction, labels?}` (`358.js`). **Relations carry only labels**: no choices, no text. | This confirms option (a). Evidence fields sit on the evidence region, and each relation label names the link type. |
| **Annotation fields** | `lead_time` is a float, nullable: "How much time it took to annotate the task" (`tasks/models.py`). Docs: "Time in seconds". Also `id`, `completed_by`, `created_at`, `updated_at`, `was_cancelled`. | FR-9 timing uses `lead_time`. Cancelled annotations are refused. |
| **Text tag escaping** | For a `Text` tag the view does `htmlEscape(value)`, splits it on newlines, and joins the lines with `<br/>` before rendering (`358.js`, render). Only `HyperText` renders HTML. The stored value stays raw when the flag `fflag_fix_leap_466_text_sanitization` is on. That flag is **on** in the bundled `feature_flags.json`, and Community reads flags from that file (`FEATURE_FLAGS_FROM_FILE`, `send_events=False`). | Configs use `Text`, never `HyperText`, with `valueType="text"`. Comment text is shown as text, not markup (SP-02). Even so, import checks every span exactly against the freeze, so a value that changed would be caught. |
| **Data folder** | `LABEL_STUDIO_BASE_DATA_DIR` (`settings/base.py`). `--data-dir` only does `os.environ.setdefault`, so the env var wins. | Setup sets the env var to `<repo>/data/work/label-studio/<annotator>`. |
| **Bind address** | `--internal-host` (default **`0.0.0.0`**, which means every interface). `--host` only builds links. | Setup passes `--internal-host 127.0.0.1`. |
| **Usage analytics** | `COLLECT_ANALYTICS` (default true) gates the backend context log and the frontend `/__lsa` beacons, plus the `labelstud.io/track` iframe and Google Tag Manager on the login pages. | Setup sets `COLLECT_ANALYTICS=false`. |
| **Error reporting (Sentry)** | **Not covered by the analytics switch.** `settings/label_studio.py` sets default `SENTRY_DSN` and `FRONTEND_SENTRY_DSN` to Heartex's Sentry, and error reports can carry request data. An empty value turns each off (`init_sentry` and `base.html` check truthiness). | Setup sets `SENTRY_DSN=` and `FRONTEND_SENTRY_DSN=`. **Not in the spec**: see Security and privacy. |
| **Version check** | At startup it calls `pypi.org/pypi/label-studio/json` unless `LATEST_VERSION_CHECK=false`. It sends no data. | Setup turns it off anyway, so Label Studio makes no outbound calls. |
| **Per-region visibility** | `visibleWhen="region-selected"` and `whenLabelValue` exist in the bundle. **Setup check (T1b):** confirmed in the UI; the recommendation fields showed only for RECOMMENDATION regions and the evidence fields only for EVIDENCE regions. | The pass 1 config shows each block of fields only for the matching region label. |

**Setup check (T1b, 2026-12-04): `lead_time` keeps growing on a reopen.** Submitted at 54.6 s; reopened, left for 30 s, edited and updated: 88.5 s. So an annotation edited after submission overstates the time. The report flags every annotation whose `updated_at` is later than its `created_at`, and the setup guide tells annotators to submit each task once. Label Studio also keeps **Update** disabled until something actually changes.

### Module layout (`pipeline/src/evidence_mapper/annotate/`)
| Module | Role | Reuses from spec 005 |
|---|---|---|
| `models.py` | Pydantic records from rubric §6, plus the enums: `Kind`, `ScopeField`, `ScopeStatus`, `EvidenceStatus`, `SourceType`, `LinkBasis`, `PairLabel` (the six labels, ADR 0010), `Subtype`, `Dimension`, `IndeterminateReason`, `PairSource`. Every record carries `rubric_version`. | |
| `inputs.py` | Loads the issue list: `data/manifests/issues/issues.v<N>.json` holds `{version, source, issues: [{id, label, definition}]}`. `UNMAPPED` is always added and may not be redefined. Also reads the rubric version (from the `Status:` line of `docs/annotation-rubric.md`) and its SHA-256. | |
| `tasks.py` | FR-1: task text, offset map, refusals. | `load_freeze`, `_read_jsonl` (pages), `SplitIndex.assignment`, `ClusterRecord.sections` |
| `config.py` | FR-2: pass 1 and pass 3 XML, built from the enums and the issue list. | |
| `ls_import.py` | FR-3: parse an export, read code-point offsets, map spans to locators, check them exactly, build records. | |
| `match.py` | AM-02 candidates, plus one-to-one assignment (Hungarian). | |
| `agreement.py` | FR-4 and FR-8: span F1, error counts, field agreement, Cohen's κ with an FCE-1969 standard error, the collapsed labels. | |
| `adjudicate.py` | FR-5: the disagreement list, the adjudication file, and the adjudicated set. | `review.py`'s escaped-page pattern and CSP |
| `groups.py` | FR-6: the groups file, its validation, the reviewer's sign-off, the local page. | the same |
| `pairs.py` | FR-7: pair building, seeded sampling and shuffling, pass 3 tasks. | |
| `timing.py` | FR-9. | |
| `report.py` | FR-10: the Markdown report. | |

### Commands
All run as `evidence-mapper annotate …`. A **set** names one batch of annotated comments, written as `<freeze-id>.<name>`. The pilot's set is `EPA-HQ-OW-2023-0222.v1.task10`, which matches its selection file.

| Command | Does |
|---|---|
| `tasks <split-id> <comment-id>... --set NAME --issues PATH` | FR-1 |
| `config --issues PATH` | FR-2: writes both XML files |
| `import <export> --set ID --pass {1,3} --annotator NAME` | FR-3 |
| `agree1 <set-id> --a NAME --b NAME` | FR-4: writes the gitignored disagreement page and the adjudication template |
| `adjudicate <set-id>` | FR-5: validates the adjudication file and builds the adjudicated set |
| `groups <set-id>` | FR-6: writes the groups file and page, or validates them |
| `groups-signoff <set-id> --reviewer NAME` | FR-6: records the review |
| `pairs <set-id> --seed N --cross-issue 10 [--max-pairs N]` | FR-7 |
| `agreement <set-id>` | FR-8, FR-9 and FR-10: the report |

The two agreement commands keep the spec's `annotate agreement <set-id>` as the reporting entry point. `agree1` exists because adjudication has to happen between pass 1 and pass 2, before any pass 3 data exists. `agreement` then writes the full report from everything present: pass 1 always, and pass 3 once it's imported.

### FR-1: task text and offsets
- **Blocks:** one block per page, in clustering-text order (spec 005, `clustering_texts`): first the body (`doc_id` = the comment ID, page 1), then each attachment by `n`, page by page. Each block is a header line, `[Comment body]` or `[Attachment n, page p]`, then `\n`, then the page text exactly as frozen. Blocks are separated by `\n\n`.
  - Normalized text contains no newlines (I checked this as a count on the pilot rows), so header and separator characters can't be mistaken for comment text.
  - Pages without a text layer are absent (`excluded_pages`).
  - For attachments with a `sections` entry in the split manifest, only pages inside `sections[…].pages` appear (DS-03).
  - An empty body (cover-only comments) gets no block.
- **Offset map:** a list of segments `{task_start, task_end, doc_id, page}`, one per page text. Locator offsets are **page-relative**, matching `pages.jsonl` (`char_start` is 0 and `char_end` is the length).
- **Refusals** go through `SplitIndex.assignment`:
  - `NotInSplit`;
  - `side == holdout`;
  - `representative != comment_id`.

  All of these are checked before anything is written. The command exits with code 2 and names every refused ID.
- **Files:**
  - `data/work/annotation/<set-id>/pass1.tasks.json`: the Label Studio import list `[{"data": {"text": …, "comment_id": …}}]`. Gitignored.
  - `…/pass1.offsets.json`: gitignored.
  - `data/manifests/annotation/<set-id>/tasks.json`: committed. It holds the comment IDs and the SHA-256 of each task text, the segment list (`doc_id`, page and lengths: numbers only), the split ID, the freeze manifest SHA-256, the rubric version and SHA-256, and the issue-list version and SHA-256.

### FR-2: configurations (committed)
- `data/manifests/annotation/configs/pass1.issues-<version>.xml` and `pass3.xml`. They are generated, never edited by hand. A test regenerates them and compares the result with the committed files.
- **Pass 1 config:**
  - `<Text name="text" value="$text" valueType="text" granularity="symbol"/>`, plus `<Style>.htx-text{white-space:pre-wrap}</Style>` so that the header lines show as lines.
  - **Region labels:** `CLAIM`, `RECOMMENDATION` (kind), `EVIDENCE`, `RESTATEMENT`, `SCOPE_SPAN`, `CUE`.
  - **Per-region fields** (`perRegion="true"`, shown with `visibleWhen="region-selected"` plus `whenLabelValue`):
    - *Claims and recommendations:* `statement` (TextArea); the six scope fields, each with a value (TextArea) and a status (Choices); `action`, `target` and `actor` (each a value and a status; recommendations only); `issue_primary` and `issue_secondary` (Choices from the issue list plus `UNMAPPED`); `evidence_status`; `uncertain`; `notes`.
    - *Evidence regions:* `source_type`, `included` and `link_basis` (option (a)), plus `notes`.
  - **Relation labels:** `evidence_for` (evidence → occurrence), `justified_by` (recommendation → claim), `restates` (restatement → occurrence), `scope:<field>` (scope span → occurrence, one label per field), `cue` (cue → the claim in a `justified_by` link).
- **Pass 3 config:**
  - two Text tags, `a` and `b`;
  - Choices for `label` (6), `subtype` (including `none`), `dimension` (including `none`), `indeterminate_reason`;
  - `uncertain`;
  - `notes`.
- **Evidence links:**
  - One evidence region can serve several occurrences, but `link_basis` is set per region. When the same passage is an explicit link for one occurrence and an inferred link for another, the annotator draws **two overlapping regions**. The setup guide says so.
  - For `external_citation`, `citation_text` is the region's text, and the locator is kept too. `included` comes from the region's field.

### FR-3: import
- **Pairing:** each export task is matched to the set's task by `data.comment_id`. Its `data.text` must hash to the manifest SHA-256; otherwise the import is refused (AC-5).
- **Annotations:** each task needs exactly one annotation with `was_cancelled == false`. Anything else is refused, naming the task.
- **Span checks** (offsets are code points; see the facts table):
  - **Touching a header.** A span whose start or end falls outside the page-text segments (in a header or separator) is refused (AC-5). A span may *cross* a boundary: it is cut into one locator per page, and the header and separator characters between are dropped (AC-4).
  - **Text equality.** `value.text` must equal the task-text slice after `span_text_key` (escaped line breaks read as line breaks, whitespace at either end ignored; any other difference refused). Each locator's slice of the frozen page row must equal the matching piece, exactly.
- **Records:**
  - **Kind:** comes from the region label.
  - **Scope:** a field's `span` comes from a `scope:<field>` relation.
  - **Restatements:** `restatement_spans` come from `restates` relations.
  - **Evidence links:** one per `evidence_for` relation.
  - **Premise links:** one per `justified_by` relation, with `cue_span` taken from a `cue` relation that points at the claim. With several cue regions for one claim, the first by offset is used.
  - A relation with an unknown label, or between the wrong kinds of region, is refused.
- **Occurrence IDs** (TX-06): `occ_` plus the first 16 hex characters of the SHA-256 of `comment_id` and the sorted locators. Two annotators marking the same span get the same ID; their records are told apart by `annotator`.
  - **Decision for you:** one annotator can split a statement into two occurrences over the *same* span (rubric A6: multi-parameter statements). For that case only, I append `-<first 6 hex of SHA-256(normalized statement)>`. That keeps the ID deterministic and still free of text.
- **Atomic:** every record is validated before anything is written. Output goes to `data/annotations/dev/<set-id>/raw/<annotator>.pass<k>.{occurrences,evidence_links,premise_links,pair_labels}.jsonl`. The committed `data/manifests/annotation/<set-id>/annotations.json` gets, per annotator and pass: the export SHA-256, the record files' SHA-256s, counts, and the timing inputs (per task: `lead_time`, the number of page-text characters, `created_at` and `updated_at`).
- **Dev only:** the import refuses to write under `data/annotations/holdout/` (the spec's non-goal).

### FR-4: pass 1 agreement
- **Tokens:** `\w+` matches over the task text. A span's token set is the set of token *indices* whose first character lies inside one of its locators. Using indices keeps repeated words apart.
- **Candidate pairs:** same comment, and either Jaccard ≥ 0.5 or containment. Containment means one token set is a subset of the other and covers at least 30% of the larger set (design §6.1).
- **Assignment:** one-to-one, maximizing total Jaccard. I'll use a small pure-Python Hungarian algorithm (O(n³), fine for hundreds of occurrences per comment), tested against brute force on random small matrices. This avoids adding SciPy for one function.
- **Span F1:** 2·matched / (|A| + |B|), overall and per kind. Per-kind F1 runs the matching within that kind's occurrences only.
- **Field agreement on matched pairs:**
  - kind: raw;
  - evidence status: raw, plus four-way κ;
  - primary issue: raw.
- **Errors:**
  - **A-only and B-only:** unmatched occurrences.
  - **Merges by A:** an A occurrence that is a candidate for two or more B occurrences.
  - **Merges by B:** the reverse.

  Each is listed by comment and occurrence ID. From A's point of view, a merge by B is a split.

### FR-5: adjudication
- **Template:** `agree1` writes the gitignored adjudication template `data/annotations/dev/<set-id>/adjudication.json`. It's gitignored because reasons are free text and may quote a comment. It holds one item per disagreement:
  - an unmatched occurrence: keep or drop;
  - a matched pair with different spans: final span `a` or `b`;
  - each differing field (`kind`, `evidence_status`, `issue_primary`, `issue_secondary`): the final value.
  - a matched pair also gets a `base` item that names whose record supplies the rest (statement, scope, links). The default is `a`.

  The item IDs are deterministic.
- **Disagreement page:** escaped, with the CSP copied from spec 005 (`default-src 'none'; style-src 'unsafe-inline'`). It sits in `data/work/annotation/<set-id>/`.
- **Building the set:** `adjudicate` refuses an item without `final_value`, `reason` or `decided_by`. `INDETERMINATE` is allowed for any field.
  - It writes `adjudicated/*.jsonl`. Raw files are opened read-only and their hashes are checked before and after (AC-13).
  - It drops links to occurrences that were dropped, and counts them.
  - The adjudication file's hash goes in the committed manifest.

### FR-6 and FR-7: groups and pairs
- **Groups file:** `data/manifests/annotation/<set-id>/groups.json` is **committed**, because it holds IDs only. It contains `{groups: [{group_id, issue, kind, members}], proposer, reviewer, reviewed_at, occurrences_sha256}`.
  - `annotate groups` creates it with every occurrence as its own group, and writes a gitignored page with the statements grouped by issue.
  - On later runs it validates the file: exactly-once membership, a single kind and a single primary issue per group, and a matching hash of the adjudicated occurrences.
  - `group_id` = `grp_` plus a hash of the sorted members, filled in on validation.
- **Pairs:**
  - **Within each issue:** all same-kind pairs.
  - **Recommendations across issues (FR-7 amendment, 2026-12-04):** every pair of recommendation groups with different primary issues, `pair_source` `cross_issue_recommendation`. On by default; `--no-cross-issue-recommendations` gives the original pairing, so a set can be rebuilt as it was.
  - **Cross-issue sample:** `--cross-issue` same-kind pairs (default 10; all of them if fewer exist), drawn with `random.Random(seed)` from the cross-issue pairs not already included. `cross_issue_available` counts that pool.
  - **Cap (FR-7 amendment, 2026-12-08):** `--max-pairs N`. Only when the full pairing exceeds N: drop pairs whose groups' members all come from one comment (`group_comments` maps each group to its comments); draw `--cross-issue` cross-issue claim pairs; split the rest of N between recommendation pairs and within-issue claim pairs (half each, rounded up for recommendations, an unfilled share passed to the other), all with `random.Random(f"{seed}:cap")`. `pairs.json` then also records `max_pairs`, `same_comment_dropped` and `strata` (pool and drawn per stratum); files built without a cap keep their earlier shape byte for byte.
  - **IDs and order:** `pair_id` = `pair_` plus a hash of the sorted `(a, b)`. The task order is shuffled with the same seed.
  - **Refusals:** a missing sign-off or an invalid groups file (AC-9).
  - **Files:**
    - `pairs.json`, committed: IDs, `pair_source`, seed and order.
    - `pass3.tasks.json`, gitignored: each side's normalized statements and span texts. No proposer or source is shown.
  - **Unordered:** I store `a < b` and never shuffle within a pair. Showing them in a random order isn't needed because the labels are symmetric (TX-07).

### FR-8: κ and its interval
- **κ:** Cohen's κ = (p_o − p_e)/(1 − p_e).
- **Standard error:** the large-sample SE of Fleiss, Cohen and Everitt (1969):
  - Var(κ̂) = [Σᵢ pᵢᵢ(1 − (pᵢ· + p·ᵢ)(1 − κ))² + (1 − κ)² Σᵢ≠ⱼ pᵢⱼ(p·ᵢ + pⱼ·)² − (κ − p_e(1 − κ))²] / (n(1 − p_e)²);
  - the 95% interval is κ ± 1.96·SE, clipped to [−1, 1].
- **Undefined:** when p_e = 1 (one category only), κ is reported as *undefined*.
- **Report notes:** the method is named, with a note that the interval is too narrow because pairs share groups (AM-11). The report also gives n pairs and the number of distinct groups touched. Below 50 pairs, the verdict is *check only*.
- **Collapsed labels:**
  - conflict = `DIRECT_CONFLICT` and `PARTIAL_OR_QUALIFIED_CONFLICT`;
  - compatible = `EQUIVALENT` and `RELATED_COMPATIBLE`;
  - other = `UNRELATED` and `INDETERMINATE`.

### FR-9 and FR-10: timing and the report
- **Pass 1 timing:**
  - per annotator: Σ`lead_time` / 60 divided by Σ(page-text characters / 2,900), using page text only, without headers;
  - projected onto 125 page-equivalents, in hours, labeled **projection (assumption A-05)**.
- **Pass 3 timing:** minutes per pair, with page-equivalents shown for reference.
- **Pass 2:** not timed. It's file-based.
- **Report:** `data/manifests/annotation/<set-id>/agreement.md`. It's built only from IDs, counts and numbers, and every figure appears as x / n. It includes:
  - each threshold's status: *at or above*, *below* or *check only*;
  - the rubric and issue-list versions and SHA-256s;
  - the banner "Development pilot. Never counts toward the gate (MI-04, SiLab §7.8)".

  No function in `report.py` takes a text field. The input type is a summary model with no `str` fields except IDs and enum values, so a test can check the summary's schema.

### FR-11: setup (`docs/annotation-setup.md`, committed)
```bash
uv tool install label-studio==1.23.2
export LABEL_STUDIO_BASE_DATA_DIR="$REPO/data/work/label-studio/$ANNOTATOR"
export COLLECT_ANALYTICS=false            # usage analytics (backend log, /__lsa beacons, tracking iframe, GTM)
export SENTRY_DSN= FRONTEND_SENTRY_DSN=   # error reports to Heartex's Sentry, on by default
export LATEST_VERSION_CHECK=false         # PyPI check at startup
label-studio start --internal-host 127.0.0.1 --port 8080 --no-browser
```
The guide also covers:
- creating the project and pasting the committed config;
- importing `pass1.tasks.json`;
- the labeling rules that the tool can't enforce;
- exporting as **JSON** (not JSON-MIN) into `data/work/annotation/<set-id>/exports/`.

The setup check (task 1) runs the synthetic task `docs/annotation-setup/check-task.json` (made-up text, with a non-BMP character and a page boundary). The lead labels the listed regions and exports. The export is committed as `pipeline/tests/fixtures/ls_1_23_2_export.json`, and `annotate import` must accept it. The check also looks at the browser's network panel for requests that don't go to 127.0.0.1.

## Components affected
- [ ] Backend
- [ ] Database
- [ ] Frontend
- [ ] Infrastructure (AWS)
- [x] Pipeline (`pipeline/src/evidence_mapper/annotate/`, `cli.py`), docs (`docs/annotation-setup.md`), committed manifests under `data/manifests/annotation/` and `data/manifests/issues/`.

## Data model changes
No database. The Pydantic models in `annotate/models.py` are the schema (ADR 0009, proposed), following rubric §6 field for field. No field is added to or removed from rubric §6. `pair_source` uses the rubric's five values.

## API changes
None.

## Frontend changes
None. Label Studio is used as distributed, configured by the committed XML.

## Infrastructure changes
None. No AWS, no cost.

## Security and privacy
- **SP-01:**
  - Comment text, spans, statements, notes, adjudication reasons and Label Studio exports go only to `data/work/` and `data/annotations/`. Both are already ignored by `data/*` (I checked this with `git check-ignore`).
  - Committed files hold IDs, hashes, counts, offsets and timings only.
  - Logs follow `log.py`: IDs and counts at INFO; DEBUG never formats a record.
- **SP-02:**
  - Label Studio's `Text` tag escapes its value (verified in source).
  - The local pages escape everything and set the spec 005 CSP, with no scripts and no remote resources.
  - Comment text never reaches a model in this spec.
- **Label Studio's outbound traffic (finding beyond the spec):** spec FR-11 asks only for analytics off. In 1.23.2, error reports go to Heartex's Sentry **by default and separately from analytics**, and a Sentry event can include request data, which could hold comment text. The setup turns off Sentry and the version check as well. That's stricter than the spec, not a change to it. Confirmed by the lead (2026-12-03) and added to FR-11.
- **Holdout:**
  - `tasks` refuses holdout comments and non-representatives.
  - `import` refuses `holdout/` output.
  - No command reads holdout text: `tasks` loads pages only for the requested IDs, after the side check.
- **No network:** every `annotate` command test runs with `httpx` sends refused, as in `split_env`.

## Testing strategy
Feasibility-spike code doesn't strictly need tests (CLAUDE.md), but the spec has ACs, so each gets at least one, with the AC ID in the test name. A new fixture module `tests/fake_annotation.py` provides:
- a freeze with a body, one attachment that has a no-text page, and one 18-page attachment, all made-up text with sentinels;
- a split manifest built with the `SplitManifest` models (dev and holdout sides, one cluster of two, and registered sections for the long attachment);
- a fixture issue list;
- a builder that turns `(start, end, label, fields)` lists into Label Studio export JSON, shaped like the committed real export.

| Acceptance criterion | Test(s) | Type |
|---|---|---|
| AC-1 | `test_annotate_tasks.py::test_ac1_task_text_order_headers_and_offset_map` (every non-header character maps back to the right page character; the no-text page is absent) | unit + CLI |
| AC-2 | `test_annotate_tasks.py::test_ac2_refuses_holdout_nonrepresentative_unknown` (parametrized; exit 2, the ID named, no files written) | CLI |
| AC-3 | `test_annotate_tasks.py::test_ac3_long_attachment_only_registered_pages` | unit |
| AC-4 | `test_annotate_import.py::test_ac4_cross_page_span_two_locators_exact_and_stable_id`; `::test_ac4_code_point_offsets` (non-BMP character); `::test_ac4_escaped_line_end_in_span_text`; `::test_real_ls_1_23_2_export_imports` (the committed setup-check export) | unit + CLI |
| AC-5 | `test_annotate_import.py::test_ac5_span_touching_header_refused`; `::test_ac5_task_text_hash_mismatch_refused` (exit non-zero, task and region named, no record files) | CLI |
| AC-6 | `test_annotate_config.py::test_ac6_every_choice_accepted_by_enums`; `::test_ac6_every_issue_and_unmapped_offered`; `::test_committed_configs_match_generated` | unit |
| AC-7 | `test_annotate_agreement.py::test_ac7_pass1_hand_worked` (one exact match, one containment, one merge, one split and one only-A, with F1, error counts and kind and evidence-status agreement worked out in the docstring); `test_annotate_match.py::test_hungarian_matches_brute_force` | unit |
| AC-8 | `test_annotate_agreement.py::test_ac8_kappa_hand_worked` (six-label and collapsed κ, raw agreement, SE worked by hand); `::test_ac8_perfect_kappa_is_one`; `::test_ac8_under_50_pairs_check_only` | unit |
| AC-9 | `test_annotate_pairs.py::test_ac9_groups_rejected` (parametrized: mixed kind, mixed issue, missing occurrence, not reviewed) | CLI |
| AC-10 | `test_annotate_pairs.py::test_ac10_deterministic_same_kind_unique_complete`; `::test_ac10_all_cross_issue_recommendation_pairs` (FR-7 amendment); `::test_ac10_cross_issue_recommendations_can_be_left_out`; `::test_ac10_cap_cli` and `::test_ac10_cap_stratified_sample` (cap, 2026-12-08) | unit + CLI |
| AC-11 | `test_annotate_privacy.py::test_ac11_no_sentinel_in_committed_files_or_logs` (every command at DEBUG; sentinels in page text, statements and notes; scans everything outside `data/work/` and `data/annotations/`, plus stdout and stderr); `::test_report_summary_has_no_text_fields` | CLI |
| AC-12 | `test_annotate_timing.py::test_ac12_minutes_per_page_hand_worked` | unit |
| AC-13 | `test_annotate_adjudicate.py::test_ac13_raw_unchanged_final_from_adjudication`; `::test_incomplete_adjudication_refused` | unit + CLI |

Every command is checked with `ruff check`, `ruff format --check` and the full `pytest` suite (CI, spec 002).

## Alternatives considered
- **Label Studio's API or SDK:** ruled out by ADR 0017 and the spec (no tokens, no network).
- **Evidence fields encoded as combined relation labels (option b):** rejected by the lead in favour of fields on the evidence region.
- **SciPy's `linear_sum_assignment`:** correct and fast, but a large dependency for one call. Pure Python is enough at these sizes, and it's tested against brute force.
- **One task per page instead of per comment:** spans across pages (rubric §2.4) and `JUSTIFIED_BY` links across pages would be impossible.
- **Using the clustering text as-is (pages joined with spaces):** it has no visible page boundaries, and annotators need them to read attachments.
- **Bootstrapping κ:** not at pilot size (spec Q4).

## Risks
- **Issue list v0 blocks the real pilot.** The code doesn't wait for it (it's tested with a fixture), but `tasks`, `config` and pass 1 annotation do. Claude (chat) should draft it now.
- **The pass 1 config has many fields.** About 30 per-region controls could slow annotators and bias the A-05 timing upward. The report states the config version, and task 1's setup check is a chance to drop or merge fields before the pilot. Dropping fields would change rubric §6, so it would come to you as a proposal.
- **`lead_time` semantics.** It grows on a reopen (setup check); idle time with the task open is still counted. The report flags edited annotations and labels timing as an estimate.
- **Label Studio behaviour that differs from the source reading.** The setup check found one such difference (offsets are code points, not UTF-16 units) and the span text's escaped line breaks; both are handled in import. `whenLabelValue` behaved as read.
- **Text normalization drift:** if a later freeze kept newlines, the headers would still work, since segments are defined by offsets, not by searching for `\n`. The AC-1 test includes a page with a newline.
- **Occurrence-ID suffix for same-span splits** goes slightly beyond TX-06's wording (source ID and offsets). Approved by the lead, 2026-12-03.

---

## Holdout amendment (FR-12 to FR-18)

- **Spec:** FR-12 to FR-18 and AC-14 to AC-22, approved 2026-12-08 with open questions 7 to 10 answered as recommended.
- **Status:** Approved by the lead, 2026-12-08, with decisions 1–4 below.

### Approach
Holdout support is a mode of the existing commands, switched on by the set's name: a set named `holdout` (`<freeze-id>.holdout`) is a holdout set, and every other set is a dev set. One helper, `inputs.is_holdout(set_id)`, decides it, and every command checks it first. Dev sets keep their behaviour and their files byte for byte. Each existing test still passes unchanged.

The workflow for the lead, once built:

1. **Batch:** `annotate tasks <split-id> --holdout --set holdout --next N`. This writes `pass1.batch-<n>.tasks.json` to `data/work/annotation/<freeze-id>.holdout/`.
2. **Label:** add the batch's task file to the **same** Label Studio project (a new project used only for the holdout, with the pass 1 configuration) and label it.
3. **Import:** export the whole project and run `annotate import <export> --set <freeze-id>.holdout --pass 1 --annotator <name> --replace`. Import already requires every task in the manifest, so each import covers every batch so far.
4. **Log:** `annotate batch-log <set-id> --batch <n> --hours H`.
5. **Stop:** after the batch that reaches order 20, `annotate stop <set-id> --at {floor,target,ceiling}`.
6. **Pass 2,** once pass 1 has reached the stop:
   - `annotate adopt` makes the lead's labels the reference.
   - `annotate groups` writes the groups file. The lead edits it, records flagged pairs in the flags file, and reruns `annotate groups` to validate.
   - `annotate groups-review` records the positive review.
7. **Timing:** `annotate timing <set-id>` at any point.

### Module changes (`pipeline/src/evidence_mapper/annotate/`)
| Module | Change |
|---|---|
| `inputs.py` | `HOLDOUT_SET_NAME = "holdout"`, `is_holdout(set_id)`. `annotations_dir` returns `data/annotations/holdout/<set-id>/` for a holdout set. A `refuse_holdout(set_id, command)` guard for the dev-only commands, and `require_holdout` for the holdout-only ones. |
| `tasks.py` | `build_holdout_batch(...)`: the next N marked holdout clusters after the highest order in the set. Adds an optional `batches` list to `TaskManifest`, left out of the JSON when absent so dev manifests don't change. The rubric and issue list lock is checked here (FR-13). |
| `models.py` | Optional `rubric_sha256` on every record, and optional `flagged` on `Occurrence`. Both are left out of the JSON when unset (`model_serializer` wrapper), so dev records re-import byte for byte. |
| `config.py` | Pass 1 gains a per-region `flag` choice ("relates to another comment"), built like `uncertain`. The committed pass 1 XML files are regenerated. |
| `ls_import.py` | Reads `flag`. On a holdout set it stamps `rubric_sha256`, checks the lock before writing, and treats the raw records as locked once the groups file exists (where dev uses the adjudication file). |
| `adjudicate.py` | `adopt(...)`: copies one annotator's raw pass 1 records into the adjudicated location, marked `reference`, so `load_adjudicated_occurrences` and pass 2 work unchanged. |
| `groups.py` | On a holdout set the groups file lives in the gitignored annotations folder (below), the flags file is validated, and `groups-review` replaces `groups-signoff`. |
| `holdout.py` (new) | The holdout log: batch hours, stops and the hashes of gitignored holdout files (FR-15). The timing report (FR-16). |
| `cli.py` | New commands `adopt`, `groups-review`, `batch-log`, `stop`, `timing`, and the `--holdout --next` options on `tasks`. Guards on the rest. |

### Commands
| Command | Set | Does |
|---|---|---|
| `tasks <split-id> --holdout --set holdout --next N` | holdout only | FR-12, FR-13 |
| `import <export> --set ID --pass 1 --annotator NAME [--replace]` | both | FR-3; on holdout also FR-13, and locked once groups exist |
| `adopt <set-id> --annotator NAME` | holdout only | FR-14 |
| `groups <set-id> --proposer NAME` | both | FR-6; on holdout, also validates the flags file and writes the review template |
| `groups-review <set-id> --reviewer NAME` | holdout only | FR-17 |
| `batch-log <set-id> --batch N --hours H` | holdout only | FR-15 |
| `stop <set-id> --at {floor,target,ceiling}` | holdout only | FR-15 |
| `timing <set-id>` | holdout only | FR-16 |
| `agree1`, `adjudicate`, `groups-signoff`, `pairs`, `agreement` | dev only | refused on holdout (FR-17) |

### FR-12: batches
- **Which clusters:** holdout clusters with `annotate: true`, sorted by `order`. The batch is the first N whose order is above the highest order already in the set. In `split1` these are orders 1 to 100.
- **Task text:** built from each cluster's representative with the existing `build_task`, so offsets, DS-03 sections and headers are exactly as on dev. The comment-ID argument is refused in holdout mode.
- **Manifest:** `tasks.json` gains `batches: [{batch, created_at, first_order, last_order, comment_ids}]`. Its `tasks` list grows by appending, and earlier entries are checked byte-equal before writing.
- **Limits:** refused if `last_order` would pass the recorded stop (in clusters: 30, 75 or 100) or the last marked order.
- **First-batch requirements:** the rubric version must be `v1.1` and the issue list `v1` (design v1 §4 step 6). These are constants in the code, not options.
- **Output:** one task file per batch; the earlier batch files are left as they are.

### FR-13: the lock
- The first batch's `rubric_sha256` and `issue_list_sha256` in `tasks.json` are the lock. Every later batch and every holdout import compares them with `rubric_info()` and the issue list file, and refuses on any difference, naming the file.
- A later rubric change therefore can't reach the holdout silently. Changing it would need a new set and re-annotation (design v1 §10).

### FR-14: adopt
- Refused when `annotations.json` has pass 1 imports from more than one annotator, when any task in the manifest has no records in the import, or once the groups file exists (pass 2 has started; the raw records are locked).
- Writes the adjudicated files with `annotator = "reference"`. A committed `adoption.json` records the raw and reference hashes, so the reference set's origin can be checked.

### FR-15: holdout log (`data/manifests/annotation/<set-id>/holdout-log.json`, committed)
- **Batches:** `{batch, first_order, last_order, hours, logged_at, page_equivalents, claims, recommendations, lead_time_seconds, lead_time_tasks}`.
  - `page_equivalents` comes from the batch's task `page_chars` ÷ 2,900.
  - The claim and recommendation counts come from the raw records of the batch's comments.
  - `lead_time_seconds` is Label Studio's time-open total from the import manifest, kept as a secondary figure (Q8).
  - Re-logging a batch replaces its hours and keeps the earlier value in a `history` list.
- **Stops:** `[{at, clusters, recorded_at}]`. Refused until a logged batch has `last_order ≥ 20`. Refused if the new stop is above the last recorded one (never raised). Also refused if it's below the highest order already built, because annotated clusters can't be un-annotated, and the lead picks again.
- **Hashes:** the hashes of the gitignored groups, flags and review files, written by `groups` and `groups-review`.
- **What it holds:** IDs, orders, counts by kind, hours and dates only.

### FR-16: timing
`timing` writes `data/manifests/annotation/<set-id>/timing.md` (committed). It holds:
- per batch and in total: hours, page-equivalents, occurrences, minutes per page-equivalent and minutes per occurrence;
- the page-equivalents still to annotate up to each stopping point (30, 75, 100).

Page-equivalents for unbuilt clusters come from the **freeze and split metadata**: body characters ÷ 2,900, plus attachment pages with text limited to the DS-03 sections. That is the method of design v1 §4 (97% of the measured figure on dev30). No holdout text is opened for them, and the report labels them estimates. The report gives no projected hours; Claude (chat) does that re-projection (design v1 §4).

### FR-17: pass 2 on the holdout
- **Groups file:** on a holdout set it is `data/annotations/holdout/<set-id>/groups.json` (**gitignored**), not under `data/manifests/`. Its hash goes to the holdout log. *This reads FR-18 strictly:* group membership is a holdout label, and on dev the groups file is committed. The lead may prefer it committed (IDs only); see the decision below.
- **Starting pass 2:** `groups` is refused until the built batches reach the recorded stop and `adopt` has run on every batch.
- **Flags file (Q9):** `data/annotations/holdout/<set-id>/flags.json` (gitignored), shaped `{pairs: [{a, b, note}], dismissed: [occurrence_id, …]}`.
  - `groups` writes it empty on the first run, then validates it: both groups exist and differ, and each flagged occurrence's group is in at least one pair or its occurrence is listed in `dismissed`. That way no flag is lost.
  - Kinds aren't checked here. The pool spec filters to same-kind pairs (design v1 §5.3).
- **Review template:** `groups` also writes `groups-review.json` (gitignored) with one entry per multi-member group: `{group_id, decision: null, reason: null}`.
- **Recording the review:** `groups-review` requires a valid groups file and flags file, and a decision (`kept` or `changed`) and a non-empty reason for every multi-member group. It records the reviewer, the time and the review hash in the groups file and the holdout log. The reviewer may be the proposer.
- **After the review:** any later change to the groups file clears the review, as with dev sign-off.

### FR-18: privacy and roles
- **Where text goes:** everything with text, labels or notes stays under `data/work/` and `data/annotations/` (already gitignored by `data/*`). Committed: `tasks.json` (IDs, hashes, offsets), `annotations.json` (hashes, counts, timing), `adoption.json`, `holdout-log.json` and `timing.md`.
- **Messages:** commands print counts and IDs only.
- **Setup doc:** `docs/annotation-setup.md` gains a holdout section: a separate Label Studio project, the batch workflow above, and the rule that the annotator runs every holdout command and Claude Code doesn't read the holdout folders.
- **CLAUDE.md:** the Commands entry gains the holdout commands.
- **Claude Code's own role:** builds and tests the code with the fake fixture only. It never runs a holdout command on the real split.

### Decisions for the lead (beyond the spec's wording)
1. **The groups file stays gitignored on the holdout** (FR-17 above). *Recommendation:* gitignored. Group membership is a holdout label, and committing it would put it in front of Claude Code in every diff. The cost is that the pool spec reads it from the annotations folder, checked against the hash in the log.
2. **`agreement` is refused on the holdout as well.** It isn't in FR-17's list, but it needs two annotators and `timing` replaces its timing part.
3. **A stop can't go below what's already built** (FR-15 above). The spec only says it can't be raised.
4. **Pass 1 configuration change:** the regenerated pass 1 XML files all gain the `flag` field, the dev-era ones included. Dev records don't use it (`flagged` is absent and means false).

### Testing strategy (amendment)
The fixture `tests/fake_annotation.py` gains a holdout of 25 tiny made-up clusters (orders 1 to 25, all marked, one with a long attachment and registered sections), so the order-20 rule can be tested.

| Acceptance criterion | Test(s) | Type |
|---|---|---|
| AC-14 | `test_annotate_holdout.py::test_ac14_batches_in_split_order_from_representatives`; `::test_ac14_refusals` (parametrized: comment IDs given, set not named `holdout`, the holdout set without `--holdout`; exit non-zero, nothing written); `::test_ac14_records_under_holdout_folder` | CLI |
| AC-15 | `::test_ac15_batch_past_stop_refused`; `::test_ac15_batch_past_last_marked_refused` | CLI |
| AC-16 | `::test_ac16_rubric_or_issue_list_change_refused` (parametrized: tasks and import); `::test_ac16_records_carry_rubric_hash`; `::test_ac16_first_batch_requires_v1_1_and_issues_v1` | CLI |
| AC-17 | `::test_ac17_adopt_reference_equals_raw_and_raw_unchanged`; `::test_ac17_adopt_refusals` (two annotators, missing task, after groups) | unit + CLI |
| AC-18 | `::test_ac18_review_must_cover_every_multi_member_group`; `::test_ac18_proposer_may_review_on_holdout`; `::test_ac18_unresolved_flag_refused`; the existing AC-9 test unchanged | CLI |
| AC-19 | `::test_ac19_stop_before_order_20_refused`; `::test_ac19_stop_lowered_not_raised_and_logged`; `::test_ac19_stop_below_built_refused` | CLI |
| AC-20 | `::test_ac20_dev_only_commands_refuse_holdout` (parametrized: `agree1`, `adjudicate`, `groups-signoff`, `pairs`, `agreement`) | CLI |
| AC-21 | `test_annotate_timing.py::test_ac21_holdout_rates_and_remaining_hand_worked` | unit |
| AC-22 | `test_annotate_privacy.py::test_ac22_holdout_commands_no_sentinel` (every holdout command at DEBUG; scans committed files, stdout and stderr) | CLI |
| (dev unchanged) | the full existing suite, plus `::test_dev_records_and_manifests_byte_identical` (a dev set rebuilt and re-imported gives the committed bytes) | CLI |

### Risks (amendment)
- **Label Studio exports with many batches.** Each import re-reads the whole export. At 100 tasks that is small, but the setup check only covered 1.23.2 with one task. The first real batch is the check.
- **The flag field arrives with batch 1.** It must be in the configuration before the first holdout read, so T18 comes before the docs task, and the setup doc says to load the regenerated XML.
- **Page-equivalent estimates for unbuilt clusters** rest on the design's metadata method (97% on dev30). They are labeled estimates and are replaced by measured task sizes as batches are built.
- **The lead runs everything alone,** so a wrong command can't be caught by a second person. Every command refuses rather than guesses, and names what's wrong.

## Reviewed-draft holdout amendment (FR-19 to FR-25)

- **Spec:** FR-19 to FR-25 and AC-23 to AC-30, approved 2026-12-10 (ADR 0024), with open questions 11 to 13 answered as recommended.
- **Status:** Approved by the lead, 2026-12-10.

### Approach
Claude Code drafts, the existing import checks the drafts, and the lead reviews them on a local page. The new code goes in one new module, `review.py`. The existing holdout commands gain options rather than being replaced. Dev sets and the dev commands don't change.

The workflow for each batch, once built:
1. **Batch (Claude Code):** `annotate tasks <split-id> --holdout --set holdout --next N`, as today.
2. **Draft (Claude Code):**
   - Claude Code writes the batch's items to a gitignored labels file, with each span given as its exact text, and runs `annotate draft <set-id> --labels <file>`.
   - That command finds each span's offsets in the task text and writes one Label Studio-format draft holding every batch.
   - Claude Code then runs `annotate import <draft> --set <set-id> --pass 1 --annotator claude-draft --replace`, so every FR-3 check applies.
3. **Review (the lead):** `annotate review <set-id> --batch N` prints a link and opens the page. Every click is saved. Ctrl+C stops it.
4. **Apply (Claude Code):** `annotate review-apply <set-id>` writes the reviewed set and the redraft list. Claude Code redrafts from the list, re-imports, and the lead reviews the changed items. This repeats until nothing is left.
5. **Log (either):** `annotate batch-log <set-id> --batch N --hours H`, with the lead's review hours.
6. **Adopt (either):** `annotate adopt <set-id> --reviewed`.

### Module changes
| Module | Change |
|---|---|
| `review.py` (new) | **Labels file** model and `build_draft` (quote → offsets; refuses a quote not found, or found more than once without `nth`). **Item content hash**: the occurrence record without `annotator`, plus its evidence links, canonical JSON, SHA-256. **Review file** model, `apply_review`, the **redraft list**, the **handled file**. **Local server** (stdlib `http.server`) and the page renderer. |
| `ls_import.py` | `retire_import(data_dir, set_id, annotator)`: removes that annotator's raw files (local) and moves their manifest entry to a `retired` list in `annotations.json` (committed, hashes and counts kept). Holdout only; refused once groups exist. |
| `adjudicate.py` | `adopt(..., reviewed=True)` reads the reviewed set from `review-apply`'s logic, rerun at adopt time so it is never stale. Refuses while any item is unreviewed or stale, naming the first. `adoption.json` records `source: "reviewed"` and the review file hashes. |
| `holdout.py` | `BatchLog` gains optional `review` counts `{drafted, agree, disagree, not_sure, missed_notes, redrafted, review_sha256}`, and an optional `note`. They're left out of the JSON when unset, so batch 1's existing entry is unchanged until it is re-logged. |
| `groups.py` | `FlagsFile` pairs gain optional `decision` (`kept`/`changed`) and `reason`. On a holdout set `groups-review` also refuses a flagged pair with no decision. |
| `cli.py` | New `draft`, `review`, `review-apply`, `retire-import`; `adopt --reviewed`; `batch-log --note`. |

### FR-19: drafts
- **Labels file** (gitignored, `data/work/annotation/<set-id>/drafts/labels.json`):
  - one entry per region: `comment_id`, `label`, `quote` (exact task text) or `start`/`end`, optional `nth`, and the same field names the Label Studio config uses;
  - evidence entries name their targets by a local key;
  - region IDs are kept when given (batch 1 keeps the lead's IDs), otherwise derived from a hash.
- **Draft file:** `data/work/annotation/<set-id>/drafts/draft.json`, in the exact Label Studio export shape the import already reads (the fixture from T1b is the reference).
- **Retiring `tony`:** `annotate retire-import <set-id> --annotator tony` runs once before the first `claude-draft` import. `adopt` and `batch-log` then see one annotator again.

### FR-20: the review page
- **Server:** `ThreadingHTTPServer` on `127.0.0.1`, port given or free, and a `secrets.token_urlsafe(32)` session token. Every request must carry the token (`?t=` on the page, a header on saves). Otherwise the answer is 403.
- **Page:**
  - The HTML is rendered on the server, with all text escaped, and a CSP of `default-src 'none'; script-src 'nonce-…'; style-src 'nonce-…'; connect-src 'self'`.
  - One comment at a time, with **Previous** and **Next** buttons. Items are colored by kind, evidence passages are shaded, and clicking an item scrolls to its card.
  - **Each card:** kind, statement, issue(s), evidence status, scope that isn't `unknown`, the recommendation fields, and its evidence passages. Then **Agree**, **Disagree** and **Not sure** buttons and a note box.
  - **At the end of each comment:** a **Missed** box and **Done with this comment**.
  - **Header:** a progress line ("12 of 64 answered").
- **Saving:** each click is a `POST` that rewrites `data/annotations/holdout/<set-id>/review/batch-<n>.json` atomically: `{items: {occurrence_id: {answer, note, item_sha256, answered_at}}, comments: {comment_id: {missed, done}}}`. The terminal shows counts only.

### FR-21: applying the review
- **Answers:** an answer counts only if its `item_sha256` matches the current draft item. Otherwise the item is stale and counts as unreviewed. Answers for items no longer in the draft are ignored, and counted as "superseded".
- **Output:**
  - `data/annotations/holdout/<set-id>/reviewed/{occurrences,evidence_links,premise_links}.jsonl`;
  - the redraft list `data/work/annotation/<set-id>/drafts/redraft.json`: Disagree answers with a note and Missed notes, each with a key;
  - Claude Code lists the keys it has dealt with in `drafts/handled.json`, and handled keys drop off the list.
- **Not sure:** adds `uncertain: true` and appends `review: <note>` to `notes`.
- **Committed:** nothing new. `batch-log` carries the counts.

### FR-22 to FR-25
- **FR-22:** `adopt --reviewed` as above. Without `--reviewed`, `adopt` keeps its FR-14 behaviour.
- **FR-23:** `batch-log` fills `review` from the batch's review file and the draft. The `note` option records, for example, that batch 1's 2.0 hours were span drawing. Re-logging keeps history, as today.
- **FR-24:**
  - `annotate review <set-id> --groups` shows each multi-member group (members' statements and passages) and each flagged pair, with **Keep** or **Change** and a reason.
  - Answers go into `groups-review.json` and the `decision` and `reason` fields of `flags.json`, the files `groups-review` already checks.
  - A Change goes onto the redraft list.
- **FR-25:** docs only. Rewrite `docs/annotation-setup.md` §7 for the reviewed-draft workflow, in plain steps for the lead. Update CLAUDE.md (the holdout rules and Commands) and `docs/architecture.md`.

### Testing strategy (reviewed-draft amendment)
The fixture's 25 made-up holdout clusters are reused. `tests/holdout_flow.py` gains a helper that writes a labels file for the fake batches.

| Acceptance criterion | Test(s) | Type |
|---|---|---|
| AC-23 | `test_annotate_review.py::test_ac23_draft_import_equals_export_import`; `::test_ac23_retired_import_kept_in_log`; `::test_draft_quote_not_found_or_ambiguous_refused` | CLI |
| AC-24 | `::test_ac24_answer_saved_with_hash` (server on a free port in a thread, urllib); `::test_ac24_no_token_refused`; `::test_ac24_bound_to_localhost` | integration |
| AC-25 | `::test_ac25_redrafted_item_is_unreviewed` | unit |
| AC-26 | `::test_ac26_apply_agree_unsure_disagree_missed`; `::test_ac26_drafts_unchanged` | unit + CLI |
| AC-27 | `::test_ac27_adopt_reviewed_refuses_unanswered_then_succeeds` | CLI |
| AC-28 | `::test_ac28_batch_log_review_counts_and_hash` | CLI |
| AC-29 | `::test_ac29_groups_page_answers_pass_groups_review`; `::test_ac29_unanswered_group_named` | integration |
| AC-30 | `test_annotate_privacy.py::test_ac30_review_commands_no_sentinel`; `test_annotate_review.py::test_ac30_page_escapes_script_sentinel` | CLI |
| (unchanged) | the full existing suite, including AC-14 to AC-22 | all |

### Risks (reviewed-draft amendment)
- **Quote matching:** a quote that appears twice in a comment needs `nth`. The draft command refuses rather than guesses.
- **A running page and a re-import at once:** the page reads the draft when it starts, so answers given after a re-import may carry old hashes. They become stale and are shown again, so nothing is lost or mislabeled. The page says to restart after a redraft.
- **Anchoring** (ADR 0024) is a method risk, not a code risk. The page puts the passage before the draft's statement, so the lead reads the text first.

## Early stop amendment (FR-26; ADR 0025; approved 2026-12-10)

### Approach
- **Task manifest (`tasks.py`):** `Batch.withdrawn_at` (omitted when unset, so earlier manifests keep their bytes). `load_task_manifest` returns the active view, without withdrawn batches or their tasks, unless `include_withdrawn=True`. So import, draft, review, adopt, groups and timing all leave withdrawn batches out with no change of their own. The batch builder still reads the full manifest, and its stop check refuses any batch past the stop. `withdraw_batches_after` marks every batch that starts after the stop.
- **Holdout log (`holdout.py`):** the `adopted` stop, with `StopRecord.adr` and `withdrawn_batches` (both omitted when unset). `adopted_prefix` finds the batch boundary that matches the adoption's task count. It refuses without an ADR number in `NNNN` form, before order 20 is logged, when no logged batch ends at the prefix, when a logged batch lies past it, or when the stop would rise.
- **CLI (`stop`):** `--adr`. For `--at adopted`, it reads `adoption.json`, checks that the review files are as adopted, records the stop, withdraws the batches past it, and says to re-import and adopt again before pass 2.

### Testing strategy (early stop amendment)
| AC | Test | Kind |
|---|---|---|
| AC-31 | `test_annotate_holdout.py::test_ac31_early_stop_at_adopted_prefix`; `::test_ac31_withdrawn_mark_keeps_earlier_manifest_bytes` | CLI |
| (unchanged) | the full existing suite, including AC-19 | all |
