# 001: Claude annotators for the rubric pilot

**Question:** Can two independent Claude agents (on different models) do the task 10 pilot's annotator roles well enough to exercise the spec 006 pipeline and give a first reading of how consistently the rubric is applied?

**Status:** answered (2026-12-04)

**Decision:** [ADR 0018](../../docs/decisions/0018-claude-annotators-for-rubric-pilot.md). Development comments only; results never count toward the gate; the agreement measures Claude's consistency, not people's.

## How it works
1. `annotate tasks` builds the pass's task file in the gitignored `data/work/annotation/<set-id>/`, as for people.
2. Each annotator agent gets [`brief-pass1.md`](brief-pass1.md), the rubric and the task file, and writes its answers to `data/work/annotation/<set-id>/claude/<annotator>.pass1.answers.json`. It never sees the other agent's answers.
3. [`convert.py`](convert.py) turns the answers into a Label Studio-shaped export (`data/work/annotation/<set-id>/exports/<annotator>.pass1.json`). Each quote must occur exactly once in the task text (or the answer names which occurrence); otherwise conversion stops.
4. `evidence-mapper annotate import` checks every span exactly against the freeze and writes the records, as for any export. The rest of spec 006 (`agree1`, `adjudicate`, `groups`, `pairs`, `agreement`) runs unchanged.

Nothing here holds comment text; it is read from, and written to, gitignored folders only.

## Answer
**Yes, for exercising the pipeline and finding rubric gaps; no, as evidence that people would agree.** The whole spec 006 flow ran end to end on the five pilot comments with no manual step: two pass 1 imports, `agree1`, 60 adjudication decisions, groups with a sign-off, 177 pairs and two pass 3 imports. Every span passed the exact check against the freeze. Report: [`agreement.md`](../../data/manifests/annotation/EPA-HQ-OW-2023-0222.v1.task10/agreement.md).

**Measured (Claude Opus vs Claude Sonnet; never toward the gate):**
- Pass 1 span F1 86/99 = 0.869 (claims 0.838, recommendations 0.800), above the 0.70 bar. Kind agreement 41/43, primary issue 36/43.
- Evidence status: 40/43 raw, but κ 0.374 (CI −0.17 to 0.92): nearly every occurrence is `NO_EVIDENCE_IDENTIFIED`, so κ has almost nothing to work with.
- Pass 3 κ (six labels) 0.681 (CI 0.566 to 0.795, n = 177), above 0.6. **This says little about conflicts.** 171 of 177 pairs were labeled `RELATED_COMPATIBLE` or `UNRELATED`. There were 0 `EQUIVALENT` and 0 `PARTIAL_OR_QUALIFIED_CONFLICT`, and only 2 `DIRECT_CONFLICT`, on which both agreed. All 25 disagreements involve `RELATED_COMPATIBLE`: 22 against `UNRELATED`, 3 against `INDETERMINATE`.
- Pass 2: no merges. All 51 groups are singletons, and the reviewer approved.
- Timing (A-05): not measured, because agents have no `lead_time`.

**Why it can't stand in for people:** the two annotators are the same model family, so their shared blind spots don't show up as disagreement (ADR 0018).

**Findings for the rubric and the method** (findings 1 to 9 are addressed in rubric v0.2 and issue list v0.1, 2026-12-04; finding 10 needs a larger set):
1. **Pairing within a primary issue hides conflicts.** The pilot was chosen to produce supporter-against-opponent conflicts, but opposing recommendations landed under different issues (`ISS-OVERALL`, `ISS-CRITERIA`, `ISS-USE`), so they were never paired. Only 10 random cross-issue pairs are drawn. Candidate fixes: pair recommendations across issues, or tighten `ISS-OVERALL`.
2. **`RELATED_COMPATIBLE` vs `UNRELATED` needs a test** (rubric §4.2); this one boundary is the whole of the pass 3 disagreement.
3. **`INDETERMINATE` when every reading gives the same label** (§4.2 step 3): the two agents read this differently.
4. **Restatement vs separate claim** (§2.3): no rule for how much added detail makes a new claim. Proposed test: could one be true while the other is false?
5. **Span boundaries** (§2.4): whether attitude frames ("we are concerned that"), purpose clauses and hedges belong in the span (16 span items).
6. **Deontic "cannot" / "must not continue"** (§2.2): is it a claim or a recommendation?
7. **Evidence** (§2.10): is a firsthand statement of one's own experience itself evidence, and does a docket document the claim is *about* count as cited evidence?
8. **Issue list v0:** add a bar for setting a secondary issue (18 of 102 adjudication items); make `ISS-EJ` require explicitly overburdened communities; add tie-breaks for `ISS-JURIS` vs `ISS-LEGAL` and for `ISS-SPECIES` vs `ISS-USE` vs `ISS-ATTAIN`.
9. **Subtypes for claim pairs** (`refines`, `qualifies`) are defined mainly through recommendation examples.
10. **Pass 2 signal:** five comments yield no cross-commenter equivalences, so evaluating equivalence groups needs a larger set.
