# Contamination and deviation log: Argument Relationship Feasibility Spike

The gate report includes this log in full ([experiment design](experiment-design.md) §9). Entries are never edited after the fact; a correction is a new entry.

## Contamination

Every time holdout text or labels touched development (prompts, thresholds, the rubric or the issue list), with the date, the person and what changed (experiment design §3.3).

*None recorded.*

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
