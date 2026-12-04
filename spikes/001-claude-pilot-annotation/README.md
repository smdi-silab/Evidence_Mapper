# 001: Claude annotators for the rubric pilot

**Question:** Can two independent Claude agents (on different models) do the task 10 pilot's annotator roles well enough to exercise the spec 006 pipeline and give a first reading of how consistently the rubric is applied?

**Status:** in progress

**Decision:** [ADR 0018](../../docs/decisions/0018-claude-annotators-for-rubric-pilot.md). Development comments only; results never count toward the gate; the agreement measures Claude's consistency, not people's.

## How it works
1. `annotate tasks` builds the pass's task file in the gitignored `data/work/annotation/<set-id>/`, as for people.
2. Each annotator agent gets [`brief-pass1.md`](brief-pass1.md), the rubric and the task file, and writes its answers to `data/work/annotation/<set-id>/claude/<annotator>.pass1.answers.json`. It never sees the other agent's answers.
3. [`convert.py`](convert.py) turns the answers into a Label Studio-shaped export (`data/work/annotation/<set-id>/exports/<annotator>.pass1.json`). Each quote must occur exactly once in the task text (or the answer names which occurrence); otherwise conversion stops.
4. `evidence-mapper annotate import` checks every span exactly against the freeze and writes the records, as for any export. The rest of spec 006 (`agree1`, `adjudicate`, `groups`, `pairs`, `agreement`) runs unchanged.

Nothing here holds comment text; it is read from, and written to, gitignored folders only.

## Answer
(to come, after the pilot)
