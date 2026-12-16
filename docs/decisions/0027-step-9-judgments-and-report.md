# ADR 0027: Step 9 reviewer judgments are Claude-drafted with the lead reviewing negatives; Claude Code drafts the gate report

- **Status:** Accepted (lead, 2026-12-11)
- **Date:** 2026-12-11
- **Register:** AM-02, AM-09, AM-12, D-04, MI-04; amends experiment design v1.1 to v1.2 (§4 step 9, §6.1 semantic check, §6.2 source attribution, §8.3 reviews); spec 009 Open questions 2, 3 and 7; related to ADRs 0024, 0025, 0026

## Context
Scoring the holdout (spec 009) needs three kinds of human judgment that experiment design v1 assigns to "an annotator" or "a reviewer":
- **§6.1 semantic check:** confirm the meaning on 50 random matched pairs.
- **§6.2 source attribution:** confirm that each reviewed prediction's span expresses its normalized statement, for all predictions or a random 200. C run 1 made 199.
- **§8.3 reviews:** every false merge, false conflict, wrongly attributed evidence link and missed significant issue, plus the comment unit behind every concentrated metric.

Design §4 step 9 gives the gate report to "Claude (chat) + team", following D-04. But Claude (chat) may not see holdout text (ADR 0024 item 7), and the error taxonomy and the §8.3 reviews need it.

The lead is the only team member and is short on time. Judging every item would take about 45 to 90 minutes. ADRs 0024 and 0026 set the precedent: Claude Code drafts, and the lead reviews the items that decide the result.

With 20 holdout comments (ADR 0025), source attribution can't be gate-counting, because its floor is 30 comments. It can still FAIL, and a FAILS on attribution means STOP (§8.3). The judgments that can cause a FAILS are the "no" judgments.

## Decision
1. **A fresh Claude Code agent drafts the semantic-check and attribution judgments.**
   - The agent is blind to variant, run, stratum and any score. It gets only a shuffled task file, an instructions file (`docs/gate-judging-agent.md`, committed and hashed), rubric v1.1 and issue list v1.
   - Comment text is given inside delimited data blocks (SP-02).
2. **The lead reviews every "no" judgment:** Agree, Disagree or Not sure. A Disagree turns it into "yes"; a Not sure keeps the "no" and flags it. "Yes" judgments are not reviewed.
   - The report describes these judgments as: "Claude-judged; the lead reviewed the N negative judgments (Agree / Disagree / Not sure); positive judgments unreviewed."
3. **Exact verification stays mechanical** (AM-09). Fuzzy and rejected quotes are incorrect for the gate and get no judgment.
4. **Claude Code drafts the gate report.** This includes the error taxonomy (cited by ID; no quoted text) and the §8.3 review list, with a one-line reason per item. It also applies the §8.3 rules and drafts a recommendation, marked as Claude Code's.
   - The lead decides, and the decision is recorded in ADR 0028.
   - The lead may give the committed report (counts and IDs only) to Claude (chat) for an independent reading. This replaces design §4 step 9's "Claude (chat) + team" for this spike, and departs from D-04 for step 9 only.
5. **Cost is reported, not judged** (AM-12 option (a)). AM-12 closes for the spike on that basis. A ceiling chosen after holdout results exist would be post hoc.
6. **Logged.** This change is made after the holdout was read, so it gets a protocol-deviation entry in the contamination log. `docs/experiment-design.md` isn't edited, because `frozen-step5.json` hash-locks it. The gate report reads v1 together with ADRs 0026 and 0027.

## Consequences
- **The lead's time:** about 5 to 15 minutes reviewing negatives (assuming 10 to 40), plus reading the report.
- **One-way review.** Wrong "yes" judgments stay, so attribution correctness and the semantic check can read too high. The report states this as unmeasured.
- **Shared blind spots.** Both the judge and the evaluated system are language models (assumption, as in ADRs 0024 and 0026).
- **No independent analyst.** Claude Code writes the report and also built the pipeline, so its analysis isn't independent. The optional Claude (chat) reading and the lead's decision are the checks on it.

## Alternatives considered
- **The lead judges everything:** the most trustworthy option, but about 45 to 90 minutes the lead doesn't have.
- **Claude judges with no lead review:** zero minutes, but a STOP could then rest on Claude's judgment alone.
- **The lead also reviews a seeded sample of "yes" judgments** (for example 20, about 5 minutes): this would measure the one-way bias. Declined for now; it can be added later without rejudging.
- **Claude (chat) writes the report from the committed scorecard:** keeps D-04, but it can't write the error taxonomy or the §8.3 reviews without holdout text.
