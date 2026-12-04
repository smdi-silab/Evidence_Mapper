# ADR 0018: Claude annotators for the rubric pilot (task 10)

- **Status:** Accepted
- **Date:** 2026-12-04
- **Register:** AM-03, task 10; related to D-04, MI-04, ADR 0012, SP-01, SP-02

## Context
The rubric pilot (register task 10, spec 006) needs two independent annotators to label five development comments, an adjudicator, a pass 2 grouping with a reviewer, and two pass 3 pair labelers. The lead has no time to annotate now and doesn't want the pilot to hold up the spike. The lead may run a human annotation later.

## Decision
For the task 10 pilot only, Claude does the human roles, as "AI as a judge":

- **Annotators A and B:** two independent Claude agents, each started fresh with only the rubric, issue list v0 and the pass's task file, and no view of the other's work. They run on **different models** (A: Claude Opus, B: Claude Sonnet) so that their errors are less correlated. Their names in the records are `claude-opus` and `claude-sonnet`.
- **Adjudication, pass 2 proposal and sign-off:** Claude Code, which orchestrates the run, decides adjudication items and proposes groups; the reviewer agent signs off. Each decision is recorded as made by Claude.
- **The spec 006 pipeline is unchanged.** The agents' answers are turned into Label Studio-shaped exports by a small converter in `spikes/001-claude-pilot-annotation/`, and go through `annotate import` with its exact span checks like any export. Every quoted span is checked against the frozen text (SP-02).

Limits that stay in force:

- **Dev comments only.** The five pilot comments are on the development side; no holdout comment is read (AM-06).
- **Never toward the gate.** These annotations and their agreement figures are Claude results (MI-04, ADR 0012, SiLab §7.8). The agreement report says so.
- **Holdout gold is unchanged.** This ADR doesn't decide who annotates the holdout. Gold labels from Claude would conflict with MI-04, so that needs its own decision.
- **Data handling.** Comment text goes only to Claude (ADR 0012) and to the gitignored `data/work/` and `data/annotations/`. Nothing with comment text is committed or logged (SP-01).

## Consequences
- The pilot runs end to end now: import, agreement, adjudication, groups, pairs and the report get exercised on real comments, and the rubric gets a first test.
- **Agreement measures something different.** It shows whether two Claude models apply the rubric the same way, not whether two people would. Same-family models probably agree more than people do, so κ ≥ 0.6 here doesn't show the rubric is reliable for people; κ below it is still a useful warning. The report must say this next to the figures.
- **No timing.** Agents have no `lead_time`, so assumption A-05 (annotation time per page) stays unmeasured. The report shows timing as missing.
- **SP-02 departure.** The annotator agents have tools (file reading), not a tool-free model call. They're told to treat comment text as data, their output is validated against the schema, and every span is checked exactly against the freeze.
- **A later human pass** can be added as new annotators on the same set; the pipeline compares any two annotators.

## Alternatives considered
- **Wait for people:** holds up the spike; the lead declined.
- **One Claude model for both annotators:** simpler, but errors would be even more correlated.
- **Skip the pilot:** the rubric would go untested before scaling.
