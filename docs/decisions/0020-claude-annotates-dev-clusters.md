# ADR 0020: Claude annotates the development clusters

- **Status:** Accepted
- **Date:** 2026-12-08
- **Register:** AM-03, AM-06, task 11; extends ADR 0018; related to ADR 0019, D-04, MI-04, ADR 0012, SP-01, SP-02

## Context
Experiment design §4 step 4 has both annotators label the development clusters in the split's annotation order (target 25 to 30 clusters; the split marks 30). Step 5 (model shortlist and choice, prompts, thresholds and K) is developed on those annotations. ADR 0018 let Claude do the annotator roles for the task 10 pilot only. Under ADR 0019 the lead annotates the holdout alone, as time allows, and development must not wait for people.

## Decision
The pilot arrangement of ADR 0018 extends to the 30 development clusters marked for annotation in `EPA-HQ-OW-2023-0222.v1.split1`:

- **Annotators A and B:** two independent Claude agents on different models (`claude-opus`, `claude-sonnet`), each given only the brief, the rubric and its task file.
- **Adjudication and the pass 2 proposal:** Claude Code. **Pass 2 sign-off:** a Claude reviewer agent (`claude-sonnet`).
- **Pass 3:** two independent Claude labelers on the FR-7 pairing.
- **Same pipeline:** spec 006 commands unchanged, with the converters in `spikes/001-claude-pilot-annotation/`. Every span is checked exactly against the freeze.
- **Fixed inputs:** rubric v1 and issue list v1, both frozen (ADR 0019). Gaps found during this run are recorded as findings for a later version; the rubric isn't changed mid-set.
- **Set:** `EPA-HQ-OW-2023-0222.v1.dev30`, the 30 marked clusters in split order. None of them were used in the pilot.

Limits that stay in force:

- **Dev only.** No holdout comment is read (AM-06).
- **Never toward the gate.** These are Claude results (MI-04, ADR 0012, SiLab §7.8). They're used to develop prompts and thresholds and to choose the model; they aren't gold labels, and no gate metric is computed on them.
- **Holdout gold stays with the lead** (ADR 0019). Claude never labels the holdout.
- **Data handling** as in ADR 0018: comment text goes only to Claude and to the gitignored `data/work/` and `data/annotations/`; nothing with comment text is committed or logged (SP-01).

## Consequences
- Step 5 can start now, on adjudicated dev annotations, without waiting for people.
- **Development targets are Claude's reading of the rubric.** Prompts and thresholds tuned on them may fit Claude's habits; holdout scoring against the lead's labels is where any gap shows. The gate report says the dev annotations came from Claude.
- **Dev agreement figures measure Claude's consistency** (as in ADR 0018), on a larger and more varied set than the pilot, including two long attachments.
- **SP-02 departure** as in ADR 0018: the annotator agents have file-reading tools.
- **The experiment design** (§4 step 4, "both annotators") needs revising to match, by Claude (chat) per D-04, alongside the ADR 0019 revisions.

## Alternatives considered
- **The lead annotates dev:** competes with the holdout for the lead's limited time; the lead declined to hold up development.
- **One Claude annotator, no adjudication:** cheaper, but loses the disagreement signal that found most of the rubric gaps in the pilot.
- **Use only the 23 pilot comments for development:** they were labeled under four different rubric versions and chosen by hand, not in split order.
