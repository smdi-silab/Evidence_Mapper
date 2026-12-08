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

**Measured (Claude Opus vs Claude Sonnet; never toward the gate).** The pass 3 figures in this list come from the original within-issue pairing (report as committed in `5f78d21`). The rerun with the FR-7 amendment is under [Pass 3 rerun](#pass-3-rerun-with-cross-issue-recommendation-pairs-fr-7-amendment).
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

## Round 2: rubric v0.2, issue list v0.1
Set `EPA-HQ-OW-2023-0222.v1.task10b`: five new dev comments ([selection](../../data/manifests/pilot/EPA-HQ-OW-2023-0222.v1.task10b.md)), run the same way on 2026-12-04. Report: [`agreement.md`](../../data/manifests/annotation/EPA-HQ-OW-2023-0222.v1.task10b/agreement.md).

**Measured (Claude Opus vs Claude Sonnet; never toward the gate):**
- Pass 1 span F1 52/57 = 0.912 (claims 0.914, recommendations 0.909); round 1 was 0.869. Kind agreement 26/26, primary issue 23/26, evidence status 26/26 (every occurrence `NO_EVIDENCE_IDENTIFIED`, so κ is undefined).
- Adjudication: 50 items, 24 decided. 5 unmatched occurrences dropped, 8 span items (6 to A), 11 issue items; no base record flipped.
- Pass 2: 19 groups, 7 with two members: six exact duplicates (the shared letter) and one cross-commenter pair of requests to finalize the rule. The reviewer approved.
- Pass 3 κ (six labels) 0.818 (CI 0.600 to 1.000, n = 20), raw 18/20, under the original pairing (see the rerun below). Labels: only `RELATED_COMPATIBLE` and `UNRELATED`, plus one pair that A called `INDETERMINATE` and B called `PARTIAL_OR_QUALIFIED_CONFLICT`. Two disagreements: one `RELATED_COMPATIBLE` vs `UNRELATED`, and that conflict-or-indeterminate pair.
- The higher numbers come from a smaller and easier set (26 occurrences, not 51; 20 pairs, not 177), so they don't show that v0.2 works. Measured on these five comments, they show only that v0.2 didn't make agreement worse.

**Findings:**
11. **Conflicts are still not tested, for two structural reasons that the v0.1 `ISS-OVERALL` rule can't fix.** (a) Pairs are drawn only within kind, so a supporter's claim that the rule is overdue is never paired with an opponent's request for more review time. (b) The opponents here don't ask for a decision on the rule. They ask EPA to reconsider costs and benefits and to work with utilities, which stays under `ISS-COST`, while the supporters' requests to finalize sit under `ISS-OVERALL`. Of 20 pairs, only one set a supporter against an opponent, and both labeled it `RELATED_COMPATIBLE`. **Proposal (spec 006 FR-7 change; adopted 2026-12-04, see below):** pair every recommendation group with every other recommendation group across issues (here 7 groups give 21 pairs, 18 of them across issues), and optionally draw stance-crossing claim pairs. The other route, choosing comments by stance, only works if the selection already knows where the conflicts are.
12. **Comment selection should check for shared text.** Two of the five comments carried the same letter. That inflated adjudication and made pass 2 look productive with exact duplicates only. Paraphrase merges remain untested.
13. **Rubric gaps that are still open** (reported by the annotators and the adjudicator):
    - trailing punctuation in spans (3 span items);
    - frames that carry a negation (a negated belief frame) or an addressee;
    - "X is required to Y" under the obligation test;
    - urgency claims (the rule is overdue) read as a claim or as a recommendation not to delay;
    - premise links with no cue word;
    - whether a first-person community reference counts as an EJ population when another sentence calls it overburdened;
    - a home for wastewater ammonia levels and the scientific basis for a limit (`ISS-DATA` vs `ISS-CRITERIA` vs `ISS-IMPL`);
    - an issue for a request for more review time;
    - duplicate pages from extraction;
    - in pass 3, the strength threshold for "related", presupposition, subtypes for recommendation pairs, and pairs of a prediction against a claim.

## Pass 3 rerun with cross-issue recommendation pairs (FR-7 amendment)
On 2026-12-04 the lead approved finding 11's proposal (spec 006 FR-7 and AC-10 amended, commit `0f4f74c`). Pass 3 was rebuilt for both rounds (seed 20261204) and labeled again from scratch by fresh agents. Round 1 was relabeled under rubric v0.1, the version its records carry (hash checked), so its change is the pairing alone. Round 2 used v0.2. The earlier pass 3 reports are in git history (`5f78d21`, `7bc4a59`).

| | Round 1 before | Round 1 now | Round 2 before | Round 2 now |
|---|---|---|---|---|
| Pairs (within issue / recommendations across issues / sampled) | 177 (167 / 0 / 10) | 251 (167 / 74 / 10) | 20 (10 / 0 / 10) | 38 (10 / 18 / 10) |
| κ, six labels | 0.681 | 0.639 (CI 0.545 to 0.732) | 0.818 | 0.598 (CI 0.363 to 0.833) |
| Raw agreement | n/a | 207/251 | 18/20 | 30/38 |
| Conflicts both labelers agree on | 2 direct | 6 direct | 0 | 1 partial |
| Conflicts only one labeler saw | 0 | 0 | 1 (vs `INDETERMINATE`) | 1 direct (vs `RELATED_COMPATIBLE`) |

Raw agreement by pair source (A vs B):

| Source | Round 1 | Round 2 |
|---|---|---|
| Within issue | 156/167 | 8/10 |
| Recommendations across issues | 43/74 | 13/18 |
| Random cross-issue sample | 8/10 | 9/10 |

**Findings:**
14. **The new pairs find conflicts.** In round 1, 4 of the 6 agreed direct conflicts are cross-issue recommendation pairs that the old pairing never drew. Six conflicts are still far below AM-05's 30, and none are `PARTIAL_OR_QUALIFIED_CONFLICT` or `EQUIVALENT`, so this checks whether conflicts can be found. It doesn't measure how well they are labeled.
15. **Cross-issue recommendation pairs are where the labelers disagree** (43/74 against 156/167 within issue). In round 1, 16 of their 31 disagreements are `RELATED_COMPATIBLE` vs `UNRELATED` and 13 are `INDETERMINATE` vs `RELATED_COMPATIBLE`. The recurring hard cases, in the labelers' own notes:
    - a process request (reconsider, take a closer look at the scientific basis, allow more review time) against finalize or don't delay;
    - finalize against strengthen;
    - an endorsement of another party's comments;
    - a request about the designated use against stronger criteria.

    The rubric needs a rule for recommendations that pull in opposite directions but could both be adopted.
16. **Each labeler is only about as consistent with itself as with the other.** Round 1 pairs labeled in both runs: Opus agrees with its own earlier label on 156/169 and Sonnet on 149/169 (round 2: 10/12 and 9/12). Between-labeler raw agreement on round 1's within-issue pairs is 156/167, about the same. So part of what κ counts as disagreement is a single model's run-to-run noise on borderline related-or-unrelated calls, not a difference between the two models. When people annotate, a test-retest subsample would separate the two.

## Round 3: rubric v0.3, issue list v0.2
Set `EPA-HQ-OW-2023-0222.v1.task10c`: five new dev comments, chosen after a shared-text check ([selection](../../data/manifests/pilot/EPA-HQ-OW-2023-0222.v1.task10c.md)), run on 2026-12-04 with the FR-7 pairing. Report: [`agreement.md`](../../data/manifests/annotation/EPA-HQ-OW-2023-0222.v1.task10c/agreement.md).

| | Round 1 (v0.1, rerun) | Round 2 (v0.2, rerun) | Round 3 (v0.3) |
|---|---|---|---|
| Pass 1 span F1 | 86/99 = 0.869 | 52/57 = 0.912 | 72/75 = 0.960 |
| Adjudicated occurrences | 51 | 26 | 37 |
| Pass 2 merges | 0 | 7 (6 exact duplicates) | 0 |
| Pass 3 pairs | 251 | 38 | 143 |
| κ, six labels | 0.639 | 0.598 | 0.802 (CI 0.716 to 0.888) |
| Raw agreement | 207/251 | 30/38 | 125/143 |
| Recommendations across issues, raw | 43/74 | 13/18 | 71/83 |
| Within issue, raw | 156/167 | 8/10 | 44/50 |
| Agreed conflicts | 6 direct | 1 partial | 9 direct |

**Findings:**
17. **Agreement rose under v0.3, but the comparison is confounded.** Each round has different comments; round 3's are short, with clear stances. 14 of the 125 agreements are endorsement pairs that v0.3 sends straight to `INDETERMINATE` (`missing_context`); both labelers applied that rule every time. Without them, raw agreement is 111/129. The related-or-unrelated boundary still causes most disagreements (15 of 18), but less often: on cross-issue recommendation pairs, 12/83 against 31/74 in round 1. Whether v0.3 helps can only be shown by relabeling earlier rounds under it, or with people.
18. **Conflicts are now found and mostly agreed.** There are 9 agreed `DIRECT_CONFLICT` pairs from five comments, more than rounds 1 and 2 together. All are recommendation pairs about the decision on the rule (adopt promptly, postpone, reconsider from the start). One pair disagrees on the dimension (`polarity` vs `timeframe`). Still none are `PARTIAL_OR_QUALIFIED_CONFLICT`, `EQUIVALENT` or claim conflicts.
19. **One gap explains every conflict disagreement (3 of 3): a plain "finalize" against "postpone" or "wait until X".** v0.3 says process requests conflict with "finalize" only on stated timing. A postponement isn't a process request, though; it is itself a decision about timing. One labeler applied the rule literally (compatible), the other read the postponement as timing (`DIRECT_CONFLICT`, `timeframe`). **Proposed for v0.4:** a request to postpone, delay or wait conflicts with "finalize" (`DIRECT_CONFLICT`, `timeframe`), because in a comment on a pending rule, "finalize" means finalizing this rulemaking. Also give a dimension for "reconsider from the start" against "finalize" (`polarity`).
20. **Pass 1 gaps still open** (annotators and adjudicator):
    - recommendations aimed at actors other than EPA (a utility's spending), and wishes with no addressee;
    - benefit claims with no issue (water quality, recreational health: 4 `UNMAPPED` claims);
    - which mention of a repeated recommendation anchors it;
    - claims stated only inside an "if" clause;
    - rhetorical-question and "based on X" frames in spans;
    - whether urgency wording (finalize with no more delay) is scope or emphasis. The pass 2 reviewer and both pass 3 labelers treated it as timing.
21. **Pass 2 still can't be evaluated** (finding 10 stands). Five varied comments give no equivalent pairs. Testing equivalence needs a set chosen for overlap, such as several comments from one campaign's paraphrased variants (not the exact duplicates that clustering already collapses).

## Round 4: overlap set, rubric v0.4, issue list v0.3
Set `EPA-HQ-OW-2023-0222.v1.task10d`: eight short dev comments chosen **for overlap**, written independently with no shared 8-word run ([selection](../../data/manifests/pilot/EPA-HQ-OW-2023-0222.v1.task10d.md)). This is the first run of v0.4, with every decision confirmed. Report: [`agreement.md`](../../data/manifests/annotation/EPA-HQ-OW-2023-0222.v1.task10d/agreement.md).

| | Round 3 (v0.3) | Round 4 (v0.4, overlap set) |
|---|---|---|
| Pass 1 span F1 | 72/75 = 0.960 | 54/58 = 0.931 |
| Adjudicated occurrences | 37 | 30 |
| Pass 2 merges | 0 | 1 (30 occurrences in 29 groups) |
| Pass 3 pairs | 143 | 103 |
| κ, six labels | 0.802 | 0.831 (CI 0.727 to 0.935) |
| Raw agreement | 125/143 | 94/103 |
| Agreed `EQUIVALENT` | 0 | 1 |
| Agreed conflicts | 9 direct | 0 |

**Findings:**
22. **The strict equivalence rule merges almost nothing, even in a set built for overlap.** Eight comments making the same few points gave one merge in pass 2. The reviewer sorted the 12 near misses by why §3.1 blocked them: 10 are real differences in meaning (different payers, conditions or hedges), and 2 come only from how pass 1 recorded scope. One of those two is the pair that both pass 3 labelers then called `EQUIVALENT` on their own (two requests to finalize, one carrying a purpose clause stored as `population`). So the measured cost of decision 1 (strict scope) is small on meaning and comes mostly from recording. **Proposed for v1:** a purpose clause (a "to …" or "so that …" clause giving the aim) is rationale, not scope, so it isn't recorded in `population` (this matches §4.2's attached-rationale rule). The scope fields say whom or where the action applies to, not why.
23. **Pass 3 on this set:** κ 0.831 (n = 103), with 94/103 raw. The 9 disagreements are 7 related-or-unrelated calls and 2 `EQUIVALENT`-or-`RELATED_COMPATIBLE` calls, both over support that the commenter hedged. There are no conflicts, which is right under decision 13: the opponents asked who should pay, which EPA could do while finalizing. The pilot now has agreed labels for `EQUIVALENT` (1), `DIRECT_CONFLICT` (15 across rounds) and `PARTIAL_OR_QUALIFIED_CONFLICT` (1), so each of the six labels has been used at least once with agreement.
24. **Pass 1 gaps still open:**
    - evaluative "it's unfair to" or "it makes no sense to": claim or recommendation;
    - a "they" with no clear referent as the actor;
    - claims that have nothing to do with the rule (foreign policy, value judgments): occurrences or not;
    - rhetorical questions that assert rather than request;
    - a verb shared by split conjuncts;
    - where a hedge on support goes;
    - "raise the standard": a decision on the rule or the criteria's value;
    - whether a reported source ("the utility told me X") covers claims split out of X.

**Status of the pilot (2026-12-04).** Four rounds, 23 dev comments, all by Claude. The spec 006 tooling ran end to end every time with no manual step. Rubric v0.4's decisions are confirmed. Before v1 is frozen: settle finding 22's purpose-clause rule and the finding 24 items, then freeze the rubric and issue list before any holdout annotation (§5). Agreement between people (A-05, timing) is still unmeasured; ADR 0018 leaves that to a later human round.

**Rubric v1 frozen (2026-12-08, lead; [ADR 0019](../../docs/decisions/0019-freeze-rubric-v1-without-human-agreement.md)).** Finding 22's purpose-clause rule was adopted (rubric §2.6). The finding 24 items are listed in rubric §5 as known open items. Agreement between people and annotation timing are not measured in the spike.

## Dev annotation: the 30 marked dev clusters (set `dev30`)
On 2026-12-08 the lead extended Claude annotation from the pilot to the 30 dev clusters the split marks for annotation (experiment design §4 step 4; [ADR 0020](../../docs/decisions/0020-claude-annotates-dev-clusters.md); register task 11). None of the 30 were pilot comments. The set ran under rubric v1 and issue list v1, with the same flow as the pilot. Pass 1 was split into three batches per annotator (the 28 shorter comments; -0338; -0313), and adjudication into three parts by comment, then merged. Report: [`agreement.md`](../../data/manifests/annotation/EPA-HQ-OW-2023-0222.v1.dev30/agreement.md). Its banner still says "register task 10" and its rubric line says v1, because the report template and the task manifest predate this set. -0313 was annotated again and adjudicated under v1.1 (below).

**Measured (Claude Opus vs Claude Sonnet; never toward the gate):**

| | First run (v1) | After -0313 under v1.1 |
|---|---|---|
| Occurrences, A / B | 495 / 329 | 387 / 307 |
| -0313, A / B | 203 / 58 | 95 / 36 |
| Span F1 | 616/824 = 0.748 | 578/694 = 0.833 |
| Claims / recommendations F1 | 0.685 / 0.884 | 0.791 / 0.894 |

- Kind agreement 284/289, evidence status 277/289 (κ 0.866), primary issue 228/289.
- Adjudication: 599 items, 310 decided by Claude, none `INDETERMINATE`; 73 unmatched occurrences kept, 43 dropped. 362 adjudicated occurrences: 266 claims, 96 recommendations. -0338 holds 138 and -0313 63.
- Pass 2: 6 merges covering 19 occurrences, giving 349 groups. The largest merge has 9 requests to finalize the rule, from 9 comments. The reviewer approved; of 27 near misses, 25 are real differences and 2 to 3 come from recording.
- Pass 3, capped at 400 pairs (FR-7 amendment, [ADR 0021](../../docs/decisions/0021-rubric-v1-1-and-pass-3-cap.md)). The full pairing was about 9,700, with 7,566 same-comment pairs dropped. The draw: recommendation pairs 195 of 2,351, within-issue claim pairs 195 of 3,140, cross-issue claim pairs 10 of 25,229. κ (six labels) 0.698 (CI 0.585 to 0.810), raw 376/400. Every disagreement (24) is `RELATED_COMPATIBLE` vs `UNRELATED`. Both labelers found the same 2 `DIRECT_CONFLICT` pairs (polarity), and there were no other conflicts and no `EQUIVALENT` pairs. By source, agreement was 207/217 within issue, 159/173 on cross-issue recommendation pairs and 10/10 on the random sample.

**Findings:**
25. **A submitted literature review is a different kind of comment, and v1 didn't say how to annotate it.** On -0313 the annotators split 203 to 58: one recorded every finding the review attributes to a cited study, the other only its conclusions. Lead's decision: rubric v1.1, under which cited findings are evidence, not occurrences (ADR 0021). Annotated again from scratch under v1.1, the split narrowed to 95 to 36. The cited-finding test itself was applied cleanly: neither annotator recorded a sentence whose subject is a cited author. What still separates them: (a) unattributed background (textbook facts, species ranges), which §2.1's "neutral description" covers only for the commission, states and EPA, so the adjudicator dropped 32 of the 59 extras as background; (b) the report restating its own tables as summaries, which have no bar between synthesis and restatement; (c) whether an extract like "the need for more testing exists" is a claim or a recommendation.
26. **The exhaustive FR-7 pairing doesn't scale past a few short comments.** The full pairing came to about 9,700 pairs, and to 6,000 even with same-comment pairs dropped, mostly from two long technical comments. Lead's decision: a recorded, stratified cap (ADR 0021). The cost shows here: 195 recommendation pairs out of 2,351 found 2 conflicts. Any conflict rate from a capped set has to be weighted by stratum, and experiment design §5.3's estimate (about 150 holdout occurrences in 100 clusters) is several times too low: these 30 dev clusters gave 362.
27. **Long technical comments drive both size and disagreement.** -0338 (a state agency's 12-page technical letter) gave 138 of the 362 occurrences, mostly requests to clarify or document things in EPA's technical support document. The annotators differ on how far to split joined requests, on `ISS-CRITERIA` vs `ISS-DATA` for modeling questions, and on when a description of the record counts as a reason. Its claims are specific to a season, species or station, so it merged with nothing in pass 2.
28. **Gaps the adjudicators met repeatedly** (candidates for a later version; v1.1 is frozen otherwise):
    - `ISS-EJ` vs `ISS-COST` for statements about the city's poverty and who pays;
    - frames §2.4 doesn't list: "the EPA should" and "we must" against frames that stress importance, and a purpose clause placed before a request frame;
    - whether a recommendation takes its evidence status from its premises (§2.10 says "usually");
    - information requests ("can EPA explain…") as recommendations;
    - general protection wishes ("protect the river") and their issue;
    - two related claims on different measurement bases (percent saturation vs mg/L) in pass 3.

**Status (2026-12-08).** Dev annotation for experiment design §4 step 4 is done for the 30 marked clusters, by Claude: 362 adjudicated occurrences, 349 signed-off groups, 400 labeled pairs. Step 5 (model shortlist, prompts and thresholds on dev) can use them. Holdout annotation (the lead, rubric v1.1) is unaffected.
