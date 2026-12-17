# Contamination and deviation log: Argument Relationship Feasibility Spike

The gate report includes this log in full ([experiment design](experiment-design.md) §9). Entries are never edited after the fact; a correction is a new entry.

## Contamination

Every time holdout text or labels touched development (prompts, thresholds, the rubric or the issue list), with the date, the person and what changed (experiment design §3.3).

### 2026-12-10: lead's first holdout read

- **Who:** the lead (annotator `tony`). **Set:** `EPA-HQ-OW-2023-0222.v1.holdout`, pass 1, batch 1, about two hours.
- **From this date,** ADR 0022 item 9 applies: the lead doesn't review dev model output or dev scores, and doesn't suggest or judge prompt or threshold changes, until holdout annotation ends.
- **Before this date,** the step 5 configuration was already frozen (`frozen-step5.json`), so no development choice can depend on the holdout.

### 2026-12-10: Claude Code ran the holdout pass 1 import for batch 1, at the lead's instruction

- **Set:** `EPA-HQ-OW-2023-0222.v1.holdout`, pass 1, annotator `tony`.
- **Rule departed from:** annotation setup §7 and AM-06 say the lead runs every holdout command and Claude Code never runs one on the real split. The lead was told this and instructed Claude Code to go ahead.
- **What Claude Code did:** moved the lead's export file, without opening it, from `data/` into the set's gitignored `exports/` folder, then ran `annotate import ... --replace`. The import refused the file and wrote nothing.
- **What Claude Code saw:** file names and sizes, and the importer's error list: holdout comment IDs, Label Studio region IDs, and the reasons each region failed. It saw no comment text, statements, labels or field values.
- **Follow-up the same day:** to diagnose a missing field, Claude Code read only the project titles and labeling configurations from the lead's holdout Label Studio database (read-only), and compared the configuration with `pass1.issues-v1.xml` (it matched). It read no comment text or labels.
- **Later the same day: Claude Code labeled batch 1, at the lead's instruction.** The lead had drawn the spans in Label Studio but filled in no fields or relations. After being told the consequence below, the lead asked Claude Code to complete them outright.
  - Claude Code read the 10 batch 1 comments in full and wrote every field on the lead's 87 regions, following rubric v1.1: normalized statements, issues, evidence status, scope, recommendation structure, uncertainty and notes for 64 occurrences, plus the evidence fields and 23 evidence links for 22 evidence regions and one `restates` link. It changed the kind of 4 regions where the rubric is explicit. Spans were not changed.
  - The import (annotator `tony`) and `batch-log` (2.0 hours, the lead's time drawing spans) were run by Claude Code. The region IDs, kind changes and file hashes are in `data/manifests/annotation/EPA-HQ-OW-2023-0222.v1.holdout/claude-filled.batch-1.json`.
  - **Consequence for the gate:** for these 10 comments the reference labels are partly model-written, so results on them measure agreement with Claude, not with a person. Under MI-04 and ADR 0012 they don't count toward the gate. Report them separately, or relabel them by hand before scoring. Batch 1's hours cover span drawing only, so they understate the time a full pass 1 takes (A-05; the re-projection after order 20 should allow for this).
- **Follow-up (2026-12-10, ADR 0024 accepted):** batch 1 moves to the reviewed-draft method. The `tony` import was retired with `annotate retire-import` (its hashes stay in `annotations.json` under `retired`). Batch 1 was re-imported as `claude-draft` with the lead's spans and Claude Code's fields, plus one recommendation Claude Code added for `-0516` (an endorsement the lead had not marked). Once the lead has reviewed every item, batch 1 counts toward the gate like any later batch, reported as "Claude-drafted, lead-reviewed" (ADR 0024). Until then, the consequence stated above stands.
- **Effect on development:** none expected. The step 5 configuration was frozen before this (`frozen-step5.json`), and no prompt, threshold, rubric or issue-list change followed. No holdout text or labels reached any development artifact.

### 2026-12-16: holdout orders 1 to 30 retired before iteration 2 (G0)

- **Split:** `EPA-HQ-OW-2023-0222.v1.split1` (SHA-256 `0812daad…858ea`), 217 holdout clusters (286 comments). Orders 1 to 100 are marked for annotation and 117 are unmarked.
- **Decided by:** the lead, in the G0 explore session (`openspec/changes/g0-unit/proposal.md`, `gate.md` Data).
- **Orders 1 to 20 (20 clusters, 20 comments): retired as holdout, kept as a regression set.**
  - **Reason:** they were scored once in spike 1 (step 9), and their aggregate diagnostics shaped iteration 2 (ADR 0028, gate report §9). Any later result on them is no longer a blind test.
  - **From now on:** always reported separately, never counted toward a gate.
- **Orders 21 to 30 (10 clusters, 10 comments): retired.**
  - **Reason:** Claude Code read them in full to draft holdout pass 1 batch 3 (64 items), which was then withdrawn unreviewed (ADR 0025). They stay unannotated and are not used for any gate.
- **Still a valid holdout:** orders 31 to 100 (70 clusters, 83 comments) and the 117 unmarked clusters (orders 101 to 217, 173 comments): **187 clusters, 256 comments** in all.
- **G0 itself** reads no holdout text or labels. It runs on dev30 only.
- **Flag for later gates (not decided here):** G1 and G6 each plan a holdout check. Split the 187 remaining clusters into one slice per gate before G1, so repeated looks don't wear the holdout down.

## Protocol deviations

Departures from the experiment design or a spec's procedure that don't involve the holdout, but can affect how a result reads.

### 2026-12-03: DS-03 long-attachment sections partly chosen by content

- **Freeze:** `EPA-HQ-OW-2023-0222.v1`. **File:** `data/manifests/splits/EPA-HQ-OW-2023-0222.v1.sections.json`.
- **Rule:** spec 005 FR-10 (amended 2026-12-03) and experiment design §3.2 step 6 say sections are chosen by section title only, never by how much a section appears to say.
- **What happened:** the sections were chosen by Claude (chat) reading the PDFs (allowed by ADR 0012), before the split existed, at the lead's request. The notes in the sections file show that some choices were partly by content:
  - `-0317_attachment_1`: "text-heavy pages" kept; point 8's correlation tables skipped.
  - `-0310_attachment_1`: "main comments" kept; the long modeling and hydrodynamic comments left out.
  - `-0662_attachment_1`: the argument sections kept; legal background, rebuttals of other commenters and appendices left out.
  - Others also leave out technical appendices or modeling material (`-0334`, `-0662_attachment_2`).
- **Possible effect:** the annotated pages of long attachments lean toward argumentative prose and away from modeling, tables and technical material. Extraction recall on long attachments may read higher than it would on those attachments as a whole. Only long attachments whose clusters fall in an annotated prefix are affected (an assumption: about 2 to 4 of the 9).
- **Decision:** the lead kept the selections (2026-12-03) and recorded the deviation here, rather than re-choosing by title. The choice was fixed before the split, so it can't depend on which side a comment landed on.
- **Report:** read recall on long-attachment pages with this caveat, and report it separately from short comments where the counts allow.

### 2026-12-03: follow-up, measured once the split was locked

- **Split:** `EPA-HQ-OW-2023-0222.v1.split1` (commit `45c38a7`).
- **Long attachments in an annotated prefix:** 4 of 9, replacing the earlier estimate of 2 to 4.
  - Development: `-0313` (order 29).
  - Holdout: `-0332` (order 7), `-0446` (order 12), `-0334` (order 16).
- **Affected by the deviation:** among these, `-0334` leaves out its technical appendix (p16 to 21), and `-0446` is a set of separate pages chosen across the letter. `-0332` is the whole letter, and `-0313` is chosen by section. The three most content-driven choices (`-0310`, `-0317`, `-0662`) are not in an annotated prefix.

### 2026-12-10: holdout pass 3 labeled by Claude Code, not the lead (ADR 0026)

- **Rule departed from:** experiment design v1 §4 step 8 and §5.3.2 ("the lead labels the whole pool alone … Claude doesn't label holdout pairs"), and ADR 0022 items 10 and 12. The change is made after the lead's first holdout read, so it is logged here.
- **Why:** the lead doesn't have the 5 to 10 hours the pool would take. The lead chose option (b) of three put to them on 2026-12-10.
- **What changes:** a fresh Claude Code agent labels every holdout pair, blind to variant, stratum, rank and model output. The lead reviews every `DIRECT_CONFLICT`, `PARTIAL_OR_QUALIFIED_CONFLICT` and `EQUIVALENT` label. The 50 seeded pairs are labeled again by a second Claude Code agent. This is experiment design v1.1, recorded in ADR 0026; the design file isn't edited, because `frozen-step5.json` hash-locks it.
- **Possible effect:** errors in unreviewed negative labels stay in the reference. Relationship recall may read too high, and S1 precision too low. The labeler and the evaluated model are both language models, so agreement may read higher than it would against a person (assumption).
- **Report:** describe the pass 3 reference as "Claude-labeled; the lead reviewed the N positive labels (Agree / Disagree / Not sure); negative labels unreviewed".

### 2026-12-11: follow-up, holdout pass 3 done (spec 008)

- **Pool:** 258 pairs over 337 groups (seed 20261211), below the design's nominal size because the holdout stopped at 20 comments (ADR 0025).
- **Labeling:** four fresh Claude Code agents, three for the first reading (slices of 100, 100 and 58) and one for the 50-pair second reading (task seed 20261212). Blindness rested on instructions: the agents could have opened other files, and nothing technically prevented it. Each reported reading only its task file, the rubric and the issue list.
- **Lead review:** 4 positive labels in 0.17 h: 2 Agree, 1 Disagree, 1 Not sure. 254 negative labels unreviewed.
- **Second reading:** the same label on 48 of 50 pairs (Claude against Claude, not human agreement).
- **Effect on the gate:** 3 conflict labels in the adopted reference, against AM-05's minimum of 30. Relationship rates on the holdout are directional only.

### 2026-12-11: step 9 judgments drafted by Claude Code; Claude Code drafts the gate report (ADR 0027)

- **Rules departed from:** experiment design v1 §6.1 ("an annotator confirms meaning on 50 random matched pairs"), §6.2 source attribution ("a reviewer confirms"), §4 step 9 ("Claude (chat) + team") and D-04 for step 9. The change is made after the lead's first holdout read, so it is logged here. The lead approved it before any holdout score was computed. The committed step 7 and pool manifests already held some counts (per-variant matched and unmatched predictions, schema-valid calls), and the lead was told this when approving spec 009.
- **What changes (design v1.2, ADR 0027):** a fresh Claude Code agent drafts the semantic-check and attribution judgments, blind to variant, run, stratum and score. The lead reviews every "no" judgment; "yes" judgments stand unreviewed. Claude Code drafts the gate report and its recommendation; the lead decides.
- **Also decided (plan 009, decision 3):** extraction precision excludes both exact repeat predictions (spec 007's scorer, which built the pool) and predictions matching a gold restatement span (design §6.1), with each rule alone reported as a sensitivity line.
- **Possible effect:** wrong "yes" judgments stay, so attribution correctness and the semantic check can read too high. The judge and the evaluated system are both language models (assumption).
- **Report:** describe these judgments as "Claude-judged; the lead reviewed the N negative judgments (Agree / Disagree / Not sure); positive judgments unreviewed".

### 2026-12-16: lead's decision NARROW departs from the §8.3 rule outcome (ADR 0028)

- **Rule departed from:** experiment design v1 §8.3, "agreed in advance (2026-12-01): the rules above decide the outcome". Three rows FAIL (extraction recall 114/348, source attribution 178/208, canonical equivalence precision 3/5), which gives STOP / REFRAME. §8.3's NARROW needs extraction, canonicalization, attribution and retrieval to MEET; none did.
- **What was decided:** the lead decided NARROW after reading the gate report. The reason: the measured failure is in a stage (extraction), not in the whole idea. NARROW here means no web application and no conflict edges for now, with the work continuing as iteration 2's per-stage gates (ADR 0029, `docs/roadmap.md`). It is not §8.3's NARROW.
- **Possible effect:** none on the measured figures. The scorecard and the report's tables are unchanged, and the report states the rule outcome and the decision side by side.
