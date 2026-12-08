# ADR 0019: Freeze rubric v1 on the Claude pilot; no human agreement or timing measurement in the spike; the lead annotates the holdout

- **Status:** Accepted
- **Date:** 2026-12-08
- **Register:** AM-03, A-05, TX-05, task 10; related to ADR 0018, MI-04, AM-06; experiment design v0.2 §4 steps 6 and 8, §5.3

## Context
The task 10 rubric pilot ran four rounds on 23 development comments, annotated by Claude (ADR 0018). Rubric v0.4 and issue list v0.3 came out of it, and the lead confirmed all their decisions on 2026-12-04. The pilot measured agreement between two Claude models (span F1 0.87 to 0.96; pair κ 0.60 to 0.83), not between people. It also couldn't measure annotation time, so assumption A-05 is untested.

The plan before this ADR was to freeze the rubric after a further dev round and, at some point, to measure agreement between people and the time annotation takes. The lead doesn't want either to hold up the spike.

## Decision
- **Adopt the purpose-clause rule** (spike 001 finding 22): a clause giving the aim of an action isn't recorded as scope (rubric §2.6).
- **Freeze rubric v1 and issue list v1 now** (TX-05). Issue list v1 has the issues of v0.3. The open items from finding 24 are listed in rubric §5 with interim handling (`uncertain`, notes, adjudication), not settled by new rules.
- **For the spike, don't measure agreement between people, and don't measure annotation time.** The Claude pilot is the check before annotation scales up (AM-03), and A-05 stays untested.
- **The lead annotates the holdout, alone, as time allows** (2026-12-08). Holdout annotation doesn't hold up other work: development on dev comments (experiment design §4 step 5) and preparing the variants (step 7) go ahead without it. Only scoring against the holdout (steps 8 and 9) waits for the lead's labels.

## Consequences
- Holdout annotation can start once its annotators are settled. The rubric and issue list no longer move except on dev evidence (rubric §5).
- **The gate report must say** that the rubric's reliability was checked only between two Claude models, which probably agree more than people would (ADR 0018). Any gate rate that depends on reference labels carries that caveat.
- **A-05 stays an assumption.** Nobody knows how long holdout annotation will take, so the schedule risk A-05 names (the spike stretching, or the holdout shrinking below AM-05 minimums) can't be checked in advance. Watch progress on the first holdout comments instead.
- **Single-annotator holdout labels.** The experiment design has both annotators label the holdout and adjudicate passes 1 and 2 (§4 step 6), and a dual-labeled sample of at least 100 pairs to measure κ in pass 3 (§5.3). With one annotator there is no adjudication between people and no holdout κ. The gate report must say the reference labels come from one person. The experiment design should be revised to match (Claude in chat, D-04).
- **The gate date depends on the lead's time.** If holdout annotation runs short, the design's stopping rule applies (§3.2: fewer clusters, still in order) and AM-05's minimums decide whether a rate counts or is directional.
- **Claude still doesn't label the holdout.** Claude labels as holdout gold would conflict with MI-04, and no holdout comment is read for development (AM-06).
- A human agreement round can still be added after the spike, as new annotators on the existing pilot sets; spec 006 compares any two annotators.

## Alternatives considered
- **Measure people before freezing:** the planned route; declined by the lead for time.
- **Another Claude dev round before freezing:** it would test v0.4 further but needs more time, and the remaining items (finding 24) are edge cases.
- **Freeze without the purpose-clause rule:** it would keep the one recording artefact that blocked a merge both labelers saw as equivalent.
