# Spec 006: Annotation in Label Studio and agreement measurement

- **Status:** Implemented, 2026-12-04 (the pilot's inputs ran through in four rounds, spike 001). Approved by the lead, 2026-12-03 (open questions answered as recommended; evidence-link fields on the evidence region, option (a)); FR-7 amended 2026-12-04 and 2026-12-08
- **Owner:** Tony Lizza
- **Created:** 2026-12-03
- **Branch:** feat/006-annotation-agreement

## Problem
Register task 10 pilots rubric v0.1 on five development comments. Two annotators label the comments independently, their agreement is measured (AM-03), and the rubric is revised before any more annotation. The pilot comments are chosen and committed in [`data/manifests/pilot/EPA-HQ-OW-2023-0222.v1.task10.md`](../../data/manifests/pilot/EPA-HQ-OW-2023-0222.v1.task10.md): -0589, -0519, -0362, -0337 and -0378, all dev-side representatives in split `EPA-HQ-OW-2023-0222.v1.split1`.

Three things are missing:
1. **The text and the tool.** Nothing yet turns the frozen normalized text into tasks an annotator can label, or turns the tool's output back into the record formats in rubric §6. The lead chose Label Studio on 2026-12-03 (AM-10, ADR 0017).
2. **Offsets.** Spans must carry offsets into the frozen normalized text, so that every span can be checked against the source (AM-09). That only works if the annotators label exactly that text.
3. **Agreement measurement.** No code yet computes span F1 (using the AM-02 matching rule), Cohen's κ on pair labels, or the minutes per page that test assumption A-05.

The same tooling will serve the dev annotation that follows (design §4, step 4). This spec covers dev comments only. Holdout annotation waits for rubric v1 and a frozen issue list, and lifting that restriction is a later change (see Non-goals).

## Users and context
- **The two annotators** label in Label Studio on their own machines. They never see each other's work or any model output before submitting (rubric §5).
- **The project lead** runs the commands:
  - builds and exports task files;
  - imports each annotator's export;
  - reads the agreement report;
  - records adjudication.
- **Claude (chat)** reads the committed agreement report, which holds counts only. With the lead, it uses the disagreements to revise the rubric (D-04).

## Goals
- Build Label Studio tasks from the frozen normalized text for named dev comments. The offsets must map exactly back to page locators.
- Supply committed Label Studio labeling configurations:
  - pass 1: occurrences;
  - pass 3: pair labels.
  Both are generated from the rubric's fields and the issue list.
- Import Label Studio exports into the record formats in rubric §6 as Pydantic models. Every span is verified against the frozen text, and the records are written only to the gitignored annotations folder.
- Support pass 2 (equivalence groups) and build the pass 3 pairs from those groups.
- Measure agreement:
  - pass 1: span F1, plus agreement on kind and on evidence status;
  - pass 3: Cohen's κ on the six labels and on the three collapsed labels, with intervals.
  Also report the annotators' minutes per page, which tests assumption A-05.
- Record adjudication, and keep the raw annotations alongside the adjudicated set (SiLab §7.9).

## Non-goals
- **Holdout annotation.** Task building refuses holdout comments. Allowing them needs rubric v1 and a frozen issue list. It will be a small change to this spec, made when that time comes.
- **Writing or revising the rubric, or seeding the issue list.** That is design work for Claude (chat) and the lead (D-04). This spec only *loads* an issue list file.
- **Hosting Label Studio** on a server or in AWS, accounts, SSO. Label Studio runs only on each annotator's own machine.
- **Label Studio's API.** Exchange is by file import and export only, so no tokens and no network calls from the pipeline.
- **Model extraction, pooled pairs (§5.3) and gate metrics.** Pilot agreement is a check before scaling. It never counts toward the gate.
- The 50-pair semantic check of AM-02 (design §6.1). It applies to model-versus-gold matching, not to agreement between annotators.

## User stories
- As an annotator, I want to label the exact text the pipeline uses, page by page, so that my spans check out against the source.
- As the lead, I want one command that turns two exports into an agreement report I can commit and share, without any comment text in it.
- As the lead, I want the pilot's minutes per page, to check that the holdout budget fits the spike window (A-05).
- As Claude (chat), I want the disagreements listed by ID and type, so that rubric changes trace back to dev comments (rubric §5).

## Functional requirements
- **FR-1: Task building.** `annotate tasks <split-id> <comment-id>...` builds one Label Studio task per comment.
  - **Text:** the task text is the comment's normalized text from the freeze, as the split's clustering text uses it: the body, then each attachment's text pages in order. A header line marks each page boundary, for example `[Attachment 1, page 3]`.
  - **Long attachments:** for attachments over 15 pages, only the sections registered in the split manifest are included (DS-03).
  - **Pages left out:** pages without a text layer are left out.
  - **Offset map:** each task carries a map from task offsets to `{doc_id, page, start, end}` locators.
  - **What it refuses:** it exits non-zero and names the comment for
    - a comment that isn't in the split;
    - a comment on the holdout side;
    - a comment that isn't its cluster's representative.
  - **Output:** the task file goes to the gitignored `data/work/annotation/`. A committed task manifest records:
    - the comment IDs and the task text SHA-256s;
    - the split ID;
    - the rubric file's SHA-256 and version;
    - the issue-list version.
- **FR-2: Labeling configurations.** The pipeline generates and commits Label Studio XML configurations. They contain no comment text.
  - **Pass 1** covers the rubric §6 occurrence fields:
    - kind (claim or recommendation) as span labels;
    - per region: normalized statement, the six scope fields (value and status), action, target and actor, primary and secondary issue (from the issue list, always including `UNMAPPED`), evidence status, uncertain, and notes;
    - evidence regions, each with per-region source type, included and link basis (Label Studio relations carry only labels, so these fields can't sit on the link itself; decided by the lead 2026-12-03);
    - relations for evidence links (evidence region to occurrence), `JUSTIFIED_BY` premises, restatements, and scope spans found elsewhere in the text.
  - **Pass 3** covers the pair-label fields: the six labels, subtype, dimension, indeterminate reason, uncertain and notes.
  - **Stays in step:** the configurations are built from the Pydantic enums, so the tool can't offer a value the models reject.
- **FR-3: Import.** `annotate import <export-file> --pass {1,3} --annotator <name>` turns a Label Studio JSON export into rubric §6 records, each stamped with the rubric version.
  - **Span check:** each span is mapped to page locators. A span that crosses a page boundary gets one locator per page (rubric §2.4). Every span's text must equal the frozen text at its locators (AM-09); this is an exact match, never fuzzy.
  - **Rejections:** the import names the task and region and imports nothing when
    - a span touches a header line;
    - a task's text no longer matches its manifest hash;
    - any record fails validation.
  - **Occurrence IDs:** deterministic, from the source ID and span offsets (TX-06).
  - **Output:** records go to the gitignored `data/annotations/dev/`, raw and per annotator. Their hashes go to a committed manifest.
- **FR-4: Pass 1 agreement.** Agreement between the two annotators' pass 1 occurrences, comment by comment:
  - **Matching:** candidate pairs come from the AM-02 rule in design §6.1, within the same comment: token Jaccard ≥ 0.5, or containment covering ≥ 30% of the larger span's tokens. Pairs are then assigned one-to-one, maximizing total Jaccard.
  - **Span F1:** 2 × matched ÷ (occurrences of A + occurrences of B), overall and for claims and recommendations separately.
  - **On matched pairs:** agreement on kind, on evidence status (four-way, with κ), and on primary issue.
  - **Counts:** occurrences only one annotator marked, merges and splits (design §6.1 error types), each with comment and occurrence IDs.
- **FR-5: Adjudication.** After pass 1 agreement, a local page (gitignored, escaped, with a CSP as in spec 005) shows each disagreement side by side.
  - **Record:** an adjudication file holds one record per disagreement, with the rubric §6 fields: item ID, the two raw values, final value, reason and who decided.
  - **Adjudicated set:** built from the raw records plus the adjudication file. Raw records are never changed.
  - **Who decides:** when the annotators can't agree, the lead decides, or the item becomes `INDETERMINATE` (rubric §5).
- **FR-6: Pass 2 groups.** From the adjudicated occurrences, `annotate groups` writes a groups file for the proposer to edit, plus a local page showing the statements.
  - **Starting point:** every occurrence starts as its own group.
  - **Validation:** each occurrence is in exactly one group, and a group never mixes kinds or primary issues (rubric §3).
  - **Review:** the reviewer's sign-off is recorded in the file, and the next pass refuses an unreviewed file.
- **FR-7: Pass 3 pairs.** `annotate pairs` builds pair-label tasks from the reviewed groups.
  - **Which pairs:** every same-kind pair of groups within each primary issue; *(amended 2026-12-04, lead)* every pair of recommendation groups across issues; and a random sample of the remaining same-kind pairs across issues (claims, unless recommendations are left out). The sample uses a recorded seed, and its size is set in the plan.
  - **Why recommendations across issues (2026-12-04):** in both pilot rounds, opposing recommendations landed under different primary issues and were never paired, so conflict labeling went untested (spike 001 findings 1 and 11). Recommendation groups are few, so pairing them all is cheap. Claims are many, and stay sampled.
  - **Cap for large sets** *(amended 2026-12-08, lead)*: with a pair cap N, a set whose full pairing is larger than N is sampled instead. Pairs whose two groups come from a single comment are dropped (within one comment, equivalence is a restatement, settled in pass 1). The cross-issue claim sample is drawn as before. The rest of N is split evenly between recommendation pairs (within and across issues) and within-issue claim pairs, and any share a stratum can't fill goes to the other. The draw uses the recorded seed, and each stratum's pool and draw are recorded so that rates can be weighted back. Without a cap, or when the full pairing fits under it, pairing is unchanged.
  - **Why the cap (2026-12-08):** on the 30 dev clusters (set `dev30`, ADR 0020) the full pairing gives about 5,800 to 24,000 pairs, and every cross-comment recommendation pair alone about 2,600, against the 400 to 600 pairs experiment design §5.3 plans for a whole pass 3 (spike 001 finding 26). Most come from two long comments paired with themselves.
  - **Pair IDs and order:** pair IDs are deterministic, each unordered pair appears once (labels are symmetric, TX-07), and the task order is shuffled with the recorded seed.
  - **Task content:** each task shows both groups' normalized statements and their spans' text. It never shows who proposed the pair.
  - **Records:** pair-label records carry `pair_source` (`within_issue`, `cross_issue_recommendation` or `random_cross_issue`).
- **FR-8: Pass 3 agreement.** On the pairs both annotators labeled:
  - Cohen's κ on the six labels, and on three collapsed labels: conflict (direct or partial), compatible (equivalent or related), and other.
  - Raw agreement, the confusion matrix, and a 95% interval for each κ, with the method stated.
  - The number of pairs, and the number of distinct groups those pairs touch (AM-11: pairs share groups, so they aren't independent).
  - Below 50 pairs, the report says that κ is a check, not a verdict (design §7).
- **FR-9: Timing.** From Label Studio's per-annotation lead time, report minutes per page-equivalent for each annotator and each pass, at 2,900 characters per page. Project it onto the design §4 budget of about 125 page-equivalents for pass 1. Label the projection as a projection.
- **FR-10: Agreement report.** `annotate agreement <pilot-id>` writes a committed Markdown report to `data/manifests/annotation/`. It holds:
  - every figure with its numerator and denominator;
  - the thresholds (κ ≥ 0.6, span F1 ≥ 0.70) and, for each, *at or above*, *below*, or *check only*;
  - the disagreement counts by type and comment ID;
  - the timing;
  - the rubric and issue-list versions and hashes.
  It contains IDs and numbers only, never comment text, normalized statements or notes. It says the pilot is development work and never counts toward the gate.
- **FR-11: Label Studio setup.** A documented setup that every annotator follows:
  - Label Studio installed at a pinned version, separate from the pipeline's dependencies;
  - started bound to localhost, with its data folder under the gitignored `data/work/label-studio/`;
  - usage analytics turned off;
  - error reporting (Sentry) and the startup version check turned off as well. In 1.23.2 they are on by default and separate from analytics, and an error report can carry request data (added with the lead's approval, 2026-12-03, plan 006).
  The setup names the setting for each of these, checked against the pinned version.

## Acceptance criteria
- **AC-1:** Given a dev representative with a body and two attachments (one page without a text layer), when tasks are built, then the task text holds the body and every text page in order, with headers. Every character outside the headers maps to the right `{doc_id, page, offset}`, and the page without text is absent.
- **AC-2:** Given a holdout comment, a non-representative cluster member, or an unknown ID, when tasks are built, then the command exits non-zero, names the comment, and writes no task file.
- **AC-3:** Given an attachment over 15 pages with registered sections, when tasks are built, then only the registered pages appear.
- **AC-4:** Given a Label Studio export with a span across a page boundary, when it is imported, then the occurrence has two locators, each locator's text equals the frozen text exactly, and the occurrence ID is the same on every rerun.
- **AC-5:** Given an export with a span that touches a header, or a task whose text differs from its manifest hash, when it is imported, then the import exits non-zero, names the task and region, and writes no records.
- **AC-6:** Given the generated configurations, then every choice in them is a value the Pydantic enums accept, and every issue in the issue list (plus `UNMAPPED`) appears as a choice.
- **AC-7:** Given two hand-built annotation sets with one exact match, one containment match, one merge, one split and one occurrence only one annotator marked, when pass 1 agreement runs, then span F1, the error counts, and kind and evidence-status agreement equal the values worked out by hand in the test.
- **AC-8:** Given hand-built pair labels, when pass 3 agreement runs, then six-label κ, collapsed κ and raw agreement equal the hand-worked values. When labeling is perfect, κ is 1. When there are fewer than 50 pairs, the report says *check only*.
- **AC-9:** Given a groups file that mixes kinds or primary issues, leaves out an occurrence, or isn't reviewed, when pairs are built, then the command exits non-zero and names the problem.
- **AC-10:** Given reviewed groups, when pairs are built twice with the same seed, then the pair IDs and order are identical. Every pair is same-kind, each unordered pair appears once, every within-issue pair is present, and every cross-issue pair of recommendation groups is present *(amended 2026-12-04)*. With a cap below the full pairing, no pair joins two groups from a single comment, the sample has the cap's size (or the whole pool, if smaller), each stratum's pool and draw are recorded, the same seed gives the same sample, and a cap at or above the full pairing changes nothing *(amended 2026-12-08)*.
- **AC-11:** Given annotations containing a sentinel string in spans, normalized statements and notes, when every command runs, then no committed file and no log line contains the sentinel (SP-01).
- **AC-12:** Given annotations with known lead times and task lengths, when the report runs, then the minutes per page-equivalent equal the hand-worked values.
- **AC-13:** Given adjudication records, when the adjudicated set is built, then the raw records are byte-for-byte unchanged, and each final value comes from its adjudication record.

## Non-functional requirements
- **Privacy (SP-01, ADR 0012):**
  - Comment text, spans, normalized statements and notes go only to `data/work/` and `data/annotations/`, both gitignored.
  - Logs and committed files carry IDs, hashes, counts and timings only.
  - Label Studio is a local application, not a model host. It runs on localhost with analytics turned off, so comment text never leaves the annotator's machine through it.
- **Untrusted text (SP-02):** local review pages escape all text and set a strict CSP, as in spec 005. Label Studio's Text tag shows text, not HTML. The plan checks this for the pinned version.
- **No network:** the pipeline commands make no network calls and need no keys.
- **Reproducibility:** deterministic IDs and recorded seeds. A rerun on the same inputs gives byte-identical committed files.
- **Cost:** none. No models, no AWS.

## Data
- **Inputs:**
  - the freeze `EPA-HQ-OW-2023-0222.v1` (normalized pages);
  - the split manifest `EPA-HQ-OW-2023-0222.v1.split1`;
  - the pilot selection;
  - `docs/annotation-rubric.md` (v0.1, read for its version and hash only);
  - an issue-list file (see open question 2).
- **Gitignored outputs:**
  - Label Studio task files, its data folder and its exports;
  - raw and adjudicated annotation records;
  - adjudication files;
  - local review pages.
- **Committed outputs:**
  - the labeling configurations;
  - task and annotation manifests (IDs and hashes);
  - the groups and pairs manifests (IDs only);
  - the agreement report.

## Open questions
All answered by the lead on 2026-12-03: every recommendation accepted.
- [x] **1. One Label Studio per annotator, or one shared instance?** *Recommendation:* one per annotator, each on their own machine, importing the same task file, with the exports merged by annotator name. A shared instance means hosting a server, and that is out of scope.
- [x] **2. Issue list v0 (TX-05). It's a prerequisite, and it doesn't exist yet.**
  - Pass 1 needs it for `issue_primary`, and passes 2 and 3 need it for grouping.
  - *Recommendation:*
    - Claude (chat) drafts it from the proposed rule's preamble headings (-0001). That is a docket document, not a comment, so no AM-06 concern.
    - The lead approves it.
    - It's committed as `data/manifests/issues/issues.v0.json` (IDs, labels, short definitions).
    - It's refined on dev and frozen before holdout annotation.
- [x] **3. Pass 2 in a file or in Label Studio?** *Recommendation:* a JSON file plus a local page, like spec 005's review flow. Label Studio has no natural way to group regions across tasks.
- [x] **4. Interval for κ.** *Recommendation:*
  - the large-sample standard error of Fleiss, Cohen and Everitt (1969);
  - a note that it's too narrow, because pairs share groups;
  - no bootstrap at pilot size.
- [x] **5. Cross-issue sample size for pass 3.** *Recommendation:* 10 random same-kind cross-issue pairs in the pilot, so that `UNRELATED` gets exercised. *(Amended 2026-12-04, lead: all cross-issue recommendation pairs are included as well; the 10 are drawn from the remaining cross-issue pairs. See FR-7.)*
- [x] **6. Install method.** *Recommendation:* `uv tool install label-studio==<pinned>`, which needs no Docker. Docker Compose arrives only after the gate (ADR 0001).

## Related
- Register: AM-02, AM-03, AM-06, AM-09, AM-10 (decided, ADR 0017), AM-11, TX-01 to TX-07, DS-03, A-05; task 10.
- [ADR 0017](../../docs/decisions/0017-label-studio-annotation-tool.md) (Label Studio), ADR 0009 (Pydantic), ADR 0010 (taxonomy), ADR 0011 (data handling), ADR 0012 (permitted hosts).
- [Annotation rubric v0.1](../../docs/annotation-rubric.md) §1, §5 and §6; [experiment design v0.2](../../docs/experiment-design.md) §4, §6.1 and §7.
- Spec 005 (split manifest, `SplitIndex`, review-page pattern).
