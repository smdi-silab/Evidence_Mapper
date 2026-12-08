# Annotation rubric v1.1: Argument Relationship Feasibility Spike

- **Status:** Frozen v1.1, 2026-12-08. v1 was frozen by the lead's decision (ADR 0019), revised from Draft v0.4 by adding the purpose-clause rule (§2.6). v1.1 adds one clarification on dev evidence, under §5: cited findings in a submitted report are evidence, not occurrences (§2.10, decision 28; ADR 0021). Every holdout annotation uses v1.1.
- **Date:** 2026-12-08 (v1, frozen; v1.1); 2026-12-04 (v0.2 to v0.4); 2026-12-01 (v0)
- **Docket:** EPA-HQ-OW-2023-0222, *Water Quality Standards to Protect Aquatic Life in the Delaware River*; freeze `EPA-HQ-OW-2023-0222.v1` (ADR 0016). Retargeted 2026-12-01 from EPA-HQ-OW-2017-0010 (ADR 0015, superseded)
- **Register:** captures AM-01, AM-02 (annotation side), DS-03, TX-01, TX-02, TX-03, TX-04, TX-05, TX-07. Scoring is in [`experiment-design.md`](experiment-design.md).
- **Depends on:** AM-01, DS-03, TX-01 to TX-05, TX-07 and ADR 0010, all Decided or Accepted by the lead on 2026-12-01 together with the decisions in §8.

These are **team-created reference annotations**, not regulator-validated ground truth (SiLab §6.1). Nothing here redefines claims and recommendations (SiLab §4.4), the evidence-status taxonomy (§4.6) or the six pair labels (§7.5).

> **About the examples.** Every example is **synthetic**, written in the style of comments on an estuary dissolved-oxygen criteria proposal. None is taken from the docket. v0.2 to v0.4's new examples are synthetic too: they mirror patterns seen in the Task 10 dev comments, which are cited by ID only, because this file is committed and must hold no comment text (SP-01). Holdout comments were never read (AM-06).

---

## 1. What you annotate, in three passes

| Pass | Unit | What you record | Who | When |
|---|---|---|---|---|
| 1. Occurrences | One comment (body + attachments) | Claim and recommendation occurrences, their spans, normalized statements, scope fields, issue, evidence links, stated premises | Both annotators independently, then adjudication | Dev: any time after the split is locked. Holdout: after rubric v1 and the issue list are frozen |
| 2. Equivalence groups | One issue: all adjudicated occurrences tagged with it | Groups of `EQUIVALENT` occurrences | One annotator proposes, the other reviews | After pass 1 is adjudicated for the set |
| 3. Pair labels | A pair of groups (or occurrences) of the same kind | One of six labels, plus subtype, dimension and notes | Both independently on the agreement sample; one annotator plus review for the rest | Within-issue pairs: after pass 2. Pooled pairs: after the system runs (see the experiment design) |

Annotate the **normalized page text** from `data/extracted/<freeze-id>/pages.jsonl`, never the PDF view, so that every span's offsets match what the pipeline verifies (AM-09). Whatever tool is chosen (AM-10) must load that text.

### 1.1 What counts as the comment

- The comment body and every extracted attachment page belong to one comment. Pages excluded for lacking a text layer are not annotated.
- **Long attachments (DS-03).** A comment whose attachments run past 15 pages is annotated only in sections pre-registered in the split manifest before anyone reads it. The register lists the sections (for example: the executive summary, the comments on the criteria, and the requested actions), chosen from the table of contents or headings only. Unregistered pages are not annotated and are excluded from recall denominators. Which comments in this freeze exceed 15 pages is known once the freeze's page counts exist; the split manifest lists them.
- **Near-duplicate clusters (ADR 0008).** Annotate the cluster's representative only, as named in the split manifest.
- **Cover text.** A body that only says the comment is attached is annotated as zero occurrences.
- **Duplicate text** (v0.3). When the same page or letter appears twice in one comment (an extraction duplicate, or a body that pastes the attached letter), annotate the **first** copy only. Don't record the second copy as restatements; say "duplicate text" in one occurrence's `notes`. Restatements (§2.3) are the commenter saying something again, not a copy.

### 1.2 Docket defaults

Some context is true of every comment and isn't recorded as scope:

- **Geography and waterbodies:** the reaches of the Delaware River the proposed rule covers: Zone 3, Zone 4 and the upper portion of Zone 5, river miles 108.4 to 70.0 (preamble IV.A, confirmed 2026-12-04).
- **"The rule," "the proposal," "the criteria":** EPA's December 2023 proposed rule in this docket (EPA-HQ-OW-2023-0222-0001, with its correction -0263): the aquatic life designated use that includes propagation, and the dissolved-oxygen criteria that protect it.

Scope fields record only what **departs from or narrows** these defaults. "The proposed criteria are too strict" and "EPA's proposed dissolved-oxygen criteria for the Delaware Estuary are too strict" have identical scope.

---

## 2. Pass 1: occurrences

### 2.1 Is it an occurrence at all?

An occurrence is a statement the agency could **assess (true or false) or act on (adopt or reject)**. Annotate it if it is one of these:

- A **claim**: it asserts, predicts, assumes or describes something about the world (SiLab §4.4). This includes scientific, economic and legal assertions ("EPA lacks authority to…"), and predictions ("this will cost…").
- A **recommendation**: it urges an action by EPA or another actor about the rule (SiLab §4.4). This includes support or opposition ("I support the proposed rule" = EPA should finalize the proposed rule). Support doesn't mean "without changes" (v0.3): record "as proposed" or "unchanged" only when the commenter says so.

Don't annotate:

- Greetings, thanks, signatures, contact details, and descriptions of who the commenter is, **unless** the description is offered as firsthand evidence ("I have run our watershed association's oxygen monitoring since 2009, and…" — annotate what follows).
- Pure expressions of feeling with nothing assessable ("The Delaware is a treasure"). By contrast, "A healthier river is essential to the recreational fishing economy around Philadelphia" is assessable and is a claim.
- Neutral restatements of what the proposal says ("The proposal sets criteria for three zones"). Annotate a characterization only when it is contestable ("The proposal would force every treatment plant on the river to rebuild").
- **Neutral descriptions of the record** (v0.2): what the basin commission, a state or EPA adopted, said or did ("The commission's current criterion is 4 mg/L"), stated as background. Annotate it when it is contestable ("The commission's study was rigorous"), when it is offered as a reason for something (§2.8), or when the commenter disputes it. A single evaluative word ("EPA *heavy-handedly* used its authority") makes it contestable.
- Text the commenter quotes without endorsing it. Quoted text the commenter **endorses** is their claim: "As EPA's own analysis shows, X" asserts X.

**Reporting and attitude frames** (v0.2): in "We are concerned that X", "The association believes X" or "It is our view that X", the occurrence is X. Expressing concern is not a recommendation; add one only if the commenter asks for something (§2.2).

**Other actors and wishes** (v0.4): a request aimed at someone other than EPA (a utility, a state, Congress) is a recommendation when it is about the rule, its implementation or who pays for it: record that actor (`explicit`), and take the issue from the predicate ("the utility should spread the upgrade costs over 30 years" → `ISS-COST`). A request about the actor's conduct that has nothing to do with the rule ("the city should fix its potholes") isn't an occurrence. A wish ("I wish the upgrades were federally funded") is a recommendation when it names an action someone could take; if no actor is named or clear, the actor is `unknown`, never guessed. A "should" with no actor at all ("bills should not go up") is a recommendation with actor `unknown`.

**Claims inside an "if"** (v0.4): a statement that appears only as a condition ("if the fish are thriving already, the rule is pointless") isn't asserted, so it isn't an occurrence. Record it in the `condition` scope field of the occurrence it qualifies. The same goes for a claim the commenter mentions only inside another claim (an embedded characterization): extract it only when it is contestable **and** the comment asserts it in its own right (as for presuppositions, §2.3).

**Endorsing other comments** (v0.2): "We support the comments submitted by the City" is one recommendation: "EPA should [adopt the positions in] the City's comments", action `inferred`. Don't annotate the other comment's content.

When unsure whether something is substantive, annotate it and set `uncertain = true` with a note. Zero occurrences is a valid result for a comment (SiLab §4.3).

### 2.2 Claim or recommendation?

Ask: **does the statement ask someone to do something?**

| Text (synthetic) | Kind | Why |
|---|---|---|
| "The proposed oxygen criteria cannot be met in Zone 4." | claim | Asserts a fact about attainability |
| "EPA should not finalize the oxygen criteria for Zone 4." | recommendation | Asks EPA to act (not finalize) |
| "Compliance will cost ratepayers millions." | claim | A prediction |
| "I strongly support this rule." | recommendation | Normalized as "EPA should finalize the proposed criteria"; mark the action as `inferred` |
| "We oppose the proposal." | recommendation | "EPA should not finalize the proposed criteria"; action `inferred` |
| "The basin commission's draft criteria are more protective than EPA's." | claim | A comparison, even if it implies a preference |
| "Why would EPA ignore twenty years of river monitoring data?" | claim | A rhetorical question that asserts "EPA ignored the river monitoring data"; mark it `inferred` |

A claim that implies a recommendation is still only a claim. Add the recommendation only when the commenter asks for something.

**Obligation or possibility?** (v0.2) Statements in the form "EPA cannot / must not / can no longer …" are about **what an actor may or must do**: they are recommendations ("EPA cannot continue to delay these standards" = "EPA should [not] delay the standards further"). Statements about **what is possible** in the world are claims ("The criteria cannot be met in Zone 4"). Test: replace "cannot" with "should not". If the meaning survives, it's a recommendation. The test applies to the commenter's own demands, not to statements of what a law or rule requires ("EPA is required to…", "the Act requires…"), which are claims (v0.3).

| Text (synthetic) | Kind | Why |
|---|---|---|
| "EPA cannot keep delaying protection for the sturgeon." | recommendation | An obligation on EPA; action `inferred` (not delay) |
| "The upgrade costs cannot be loaded onto one county's ratepayers." | recommendation | About what should happen to costs; actor `inferred` |
| "Small plants cannot afford these upgrades." | claim | About what is possible |
| "The Clean Water Act requires EPA to protect existing uses." | claim (v0.3) | A statement of what the law requires is a claim about the law (`ISS-LEGAL`). Add a recommendation only if the commenter also asks EPA to act on it in this rule ("EPA must therefore protect the spawning use here") |
| "These protections are years behind schedule." | claim (v0.3) | An evaluation of the rule's timing (`ISS-OVERALL`). It implies "finalize promptly", but a claim that implies a recommendation stays a claim |

### 2.3 Atomicity (AM-01)

**One occurrence = one independently assessable assertion or requested action.**

- **Split** a conjunction when each part can be true or false (or adopted or rejected) **on its own**.
- **Don't split** qualifiers, conditions, exceptions, units or timeframes; they stay attached to the assertion they modify.
- **Split premise from conclusion.** "Because X, EPA should Y" is one claim (X), one recommendation (Y), and a stated-premise link (§2.8).

| # | Text (synthetic) | Occurrences |
|---|---|---|
| A1 | "The oxygen criteria are unattainable in Zone 4 and would force treatment plants to spend billions on nitrogen removal." | **Two claims.** (1) The proposed DO criteria are unattainable in Zone 4. (2) The proposed criteria would force treatment plants to spend billions on nitrogen removal. Either can be true without the other. |
| A2 | "Except during the summer low-flow period, the oxygen criterion is appropriate." | **One claim**, exception attached: the DO criterion is appropriate outside the summer low-flow period. |
| A3 | "EPA should withdraw the proposal and defer to the basin commission's rulemaking." | **Two recommendations.** EPA could withdraw without deferring, or the reverse. |
| A4 | "EPA should adopt these criteria only if it also gives dischargers a 10-year compliance schedule." | **One recommendation**, condition attached: adopt the criteria, conditional on a 10-year schedule for dischargers. Extract a separate "give dischargers a 10-year schedule" only if the commenter asks for it independently elsewhere. |
| A5 | "Because juvenile sturgeon have been found dead after every summer oxygen sag since 2012, EPA must finalize these criteria without delay." | **One claim** (juvenile sturgeon have been found dead after each summer oxygen sag since 2012), **one recommendation** (finalize without delay), and a stated-premise link from the recommendation to the claim. |
| A6 | "The daily-mean, minimum and seasonal oxygen criteria are all set too high." | **Three claims** if the comment treats them separately, or gives a reason that differs by criterion; **one claim** if the comment treats them as a single package ("the criteria"). Default: split, because each criterion can be assessed on its own. Record the decision in `notes`. |
| A7 | "The criteria are scientifically unsound, legally flawed and economically ruinous." | **Three claims**: scientific, legal and economic soundness are separate assertions. |
| A8 | "Summer dissolved oxygen near the Chester reach rose 30% between 2005 and 2015, primarily because of upgrades at upstream treatment plants." | **Two claims**: the measured rise (with reach, period and unit attached) and the causal attribution. |

**Restatements in one comment.** When a comment makes the same assertion twice (for example, a summary and a body), annotate it **once**, on the fuller statement, and add the other locations as `restatement_spans`. A model occurrence that matches a restatement is scored as a duplicate, not a false positive.

**Restatement or a separate occurrence?** (v0.2) Ask: **could one be true (or adopted) while the other is false (or rejected)?** If not, it's a restatement. If yes, because the later mention adds a number, a cause, a condition, a different scope or a different action, it's a separate occurrence. "Costs will rise" and, later, "costs will rise by $40 per household" are two claims; "costs will rise" and "ratepayers will face higher bills" are one claim and a restatement.

**Which mention anchors a restatement** (v0.4): the fuller one, meaning the one with more of the scope fields filled in. If they are equally full, the **first**. A mention that differs only by urgency wording ("adopt the rule" and, later, "adopt it now, without more delay") is a restatement of the fuller one: urgency adds timing (§2.6), not a separate request.

**Presuppositions inside a recommendation** (v0.2): "EPA should weigh the higher sewer bills before acting" presupposes that sewer bills will rise. Extract the presupposed claim as its own occurrence only when it is contestable **and** the comment asserts it somewhere in its own right; otherwise leave it inside the recommendation's statement.

**Lists inside one sentence** (v0.2): "EPA should re-run the model, publish the cost data and hold a third hearing" is three recommendations (A3). Two parameters named as one requirement ("tighter daily-mean and seasonal DO limits") stay one occurrence unless the comment gives them different reasons or values (A6). **Everyday lists** (v0.4): A6's split-by-default is for criteria, parameters and other things the agency sets separately. Ordinary words joined in one predicate ("the fish are feeding and breeding here", "taxes, fares and rents keep rising") stay **one** occurrence unless the comment treats the items separately or gives them different reasons.

### 2.4 Spans

- The span is the **shortest contiguous stretch of normalized text** that contains the assertion **and** its in-sentence qualifiers. It starts and ends on word boundaries and may cross a sentence boundary. **It ends on the last word** (v0.3): leave out the final full stop, comma or semicolon, but keep a closing bracket, quotation mark or unit symbol that belongs to the last word.
- **Leave out** (v0.2): reporting and attitude frames ("We are concerned that", "the association notes that"), sentence-initial connectives ("However,", "In fact,", "Accordingly,") and the commenter's self-reference before the assertion.
  - **Request frames** (v0.3): in "We urge EPA to X", "I ask the agency to X" or "We request that EPA X", leave out the frame **and the addressee**: the span starts at X's verb. Record the addressee as `actor` (explicit), with no span.
  - **Question frames** (v0.4): a rhetorical question that asks for an action ("Why not phase the upgrades in over a decade?") is a request frame: the span starts at the action's verb.
  - **Source phrases** (v0.4): keep "based on X" or "according to X" in the span when X names the data, method or source (it sets `measurement_basis`, or is cited evidence, §2.10). Leave it out only when it is a vague appeal ("based on what everyone knows").
  - **Frames that carry a negation** (v0.3): if leaving the frame out would reverse the meaning ("We don't accept that X", "It is not true that X"), keep the frame in the span, and normalize as "[not] X" (§2.5).
  - **Bare support** (v0.3): in "I support the rule", the whole sentence is the span; the self-reference stays, because nothing is left without it.
- **Keep in**: hedges and modal words ("may", "likely", "must"), because they set `modality`; and purpose or condition clauses attached to the action ("…at a level that protects juvenile sturgeon", "…before committing major funds"), because they qualify it. A purpose clause stays in the span and the normalized statement, but it isn't recorded as scope (§2.6, v1).
- When a qualifier sits elsewhere (another sentence or paragraph), keep the main span tight and record the qualifier's location in that scope field's `span` (§2.6).
- Don't fix typos. The span is verbatim.
- An occurrence spanning two pages gets two locators, one per page.

### 2.5 Normalized statement

Rewrite the occurrence as **one standalone sentence**:

- Resolve pronouns and references ("they" → "EPA"; "this standard" → "the proposed daily-mean DO criterion").
- Keep every qualifier, number and unit. Add nothing the text doesn't support.
- Put anything you inferred in **[square brackets]**, for example "EPA should [not] finalize the proposed criteria" for "We oppose the proposal."
- Recommendations: phrase them as "<actor> should <action> <target> [<scope/condition>]". The actor defaults to EPA.
- When a term is genuinely ambiguous, say so instead of guessing: "The proposed criteria are 'too high' [ambiguous: numerically high (lenient) or too stringent]." Mark `uncertain = true`.

### 2.6 Scope fields (TX-04)

Six fixed fields. Each holds a value, a status and, when explicit text is elsewhere, a span.

| Field | Meaning in this docket (illustrative) | Status values |
|---|---|---|
| `population` | Species or life stage ("juvenile Atlantic sturgeon", "resident fish"), or affected parties ("municipal treatment plants", "industrial dischargers", "ratepayers") | `explicit`, `inferred`, `unknown` |
| `timeframe` | Data period, implementation date, compliance schedule, season ("spawning season", "summer low flow"). Urgency wording on a request ("now", "without delay", "as soon as possible") is timing, recorded here (v0.4) | same |
| `geography` | Zone, reach, tributary, state. The covered estuary zones = docket default | same |
| `measurement_basis` | Parameter, unit and statistic: mg/L vs percent saturation, daily mean vs instantaneous minimum, exceedance frequency, $/household/year vs total $ | same |
| `condition` | Conditions and exceptions ("only if", "except", "unless") | same |
| `modality` | `must`, `should`, `can`, `will` (prediction), `is` (plain assertion) | same |

- `explicit`: stated in the comment.
- `inferred`: you're confident from context but it isn't stated. Explain in `notes` when it isn't obvious.
- `unknown`: not stated and not confidently inferable. **Never guess to fill a field** (SiLab §4.7). Docket defaults (§1.2) aren't recorded: leave the field `unknown`.

**Purpose clauses aren't scope** (v1). Scope fields record whom, where, when and under what conditions a claim or request applies. A clause that gives the **aim** of an action ("…to make sure the fish have enough oxygen", "…so that the river can support spawning", "…in order to protect sturgeon") says why, not to whom or where: keep it in the span and the normalized statement, and leave it out of `population`, `geography` and the other fields. In "EPA should finalize the criteria to protect sturgeon", `population` is `unknown`, not "sturgeon".

- **When the aim is a real limit**, it is scope. If the comment means the action applies only there or only to them ("set a stricter criterion where sturgeon spawn", "exempt plants that serve fewer than 10,000 people"), record it in `geography`, `population` or `condition` as usual.
- **Test:** remove the clause. If the request or claim now covers more places, people, times or cases, the clause was scope. If it covers the same ones and only the reason is gone, it was a purpose clause.
- This is the pass 1 counterpart of §4.2's rule that attached rationales and rebuttals aren't scope (decision 18). It keeps two requests for the same action from failing §3.1 rule 4 only because one states its aim (spike 001 finding 22).

### 2.7 Recommendation structure

For each recommendation, also record `action` (finalize, withdraw, approve, revise, extend, exempt, fund, study…), `target` (the provision, criterion or program the action applies to) and `actor` (default EPA). Each carries the same explicit, inferred or unknown status.

### 2.8 Stated premises: within-comment `JUSTIFIED_BY` (TX-02)

Link a recommendation to a claim **only when the commenter presents the claim as a reason for it**: "because", "since", "given that", "therefore", "for these reasons", or an unmistakable structure (a numbered list of findings followed by "Accordingly, EPA should…").

**No cue, no link** (v0.3). A paragraph of claims followed directly by "We urge EPA to…" isn't linked, however obvious the connection looks: the unmistakable-structure case needs both a set-off list (numbered, bulleted or headed) **and** a connective that points back to it ("accordingly", "for these reasons", "in light of the above").

- Don't link on topic overlap alone. The spike doesn't evaluate AI-inferred premises.
- Links stay within one comment. Cross-comment justification is out of scope.

### 2.9 Issue (TX-05)

Tag each occurrence with **one primary issue** from the frozen issue list, and optionally one secondary issue. Use `UNMAPPED` freely; it's a measurement, not a failure.

- **Primary:** what the statement's predicate is about: what is asserted or what action is asked. A request to study or weigh something before acting takes the issue of the thing to be weighed (cost → `ISS-COST`; the science of the criteria → `ISS-CRITERIA`).
- **Decision on the rule** (v0.2): a recommendation to finalize, not finalize, withdraw, reconsider, delay or stop delaying the rule **or a part of it** takes `ISS-OVERALL` as primary, with the part as secondary. This puts opposing positions under one issue, so pass 3 pairs them. A recommendation to change a part's content takes that part's issue.
- **Secondary** (v0.2): set it only when the statement itself asserts or asks something about the second issue. A passing word ("communities", "science", "the river") isn't enough. When in doubt, leave it empty.
- **References resolved first** (v0.3): "our community" is read as the community it refers to (§2.5). If the comment explicitly identifies that community as overburdened, low-income or minority anywhere, a statement about effects on it qualifies for `ISS-EJ`. Whether it is primary follows the predicate rule: affordability for that community → `ISS-EJ` primary; rates for ratepayers in general → `ISS-COST`.
- **More time** (v0.3): a request for additional review or comment time (a longer comment period, another hearing) → `ISS-LEGAL`. A request to wait before deciding (delay the final rule, hold it until a study is done) → `ISS-OVERALL`, as a decision on the rule. If the text doesn't say which, use `ISS-LEGAL` and set `uncertain`.

The issue list is seeded from the proposed rule's preamble headings, refined on dev comments, and **frozen before holdout annotation**. EPA's response-to-comments document (-0839, A-06) is used only as a check on the seed list's coverage, never as a source of labels. Illustrative shape only: the designated use (propagation); criteria values and derivation; species and life stages protected; attainability; assessment (magnitude, duration, frequency); relationship to the basin commission's and states' rules; costs and economic effects; legal authority and procedure; data, modeling and monitoring; implementation and compliance schedules.

**Issue list v1** (frozen 2026-12-08 with the rubric, TX-05; source of truth: `data/manifests/issues/issues.v1.json`, which this table copies; its issues are those of v0.3; earlier versions are kept for the sets annotated with them). Label Studio shows only the ID, with the label on hover, so keep this table open while labeling. Where two issues seem to fit, the definitions say which one wins; if neither fits, use `UNMAPPED`.

| ID | Label | Definition |
|---|---|---|
| `ISS-OVERALL` | Decision on the rule | Recommendations about whether, when or in what form EPA should finalize the rule or a part of it: finalize, finalize the most protective version, don't finalize, withdraw, reconsider, delay or stop delaying; and claims about the rule as a whole. Use it as the primary issue for these even when they name a part (the criteria, the designated use); put that part in the secondary issue. A recommendation to change a part's content (set a different value, add a season, extend a schedule) takes that part's issue instead. |
| `ISS-USE` | Designated use (propagation) | Whether Zones 3, 4 and upper 5 (river miles 108.4 to 70.0) should carry an aquatic life use that includes propagation, and which waters it covers (preamble III.D, III.E, IV.A, IV.B). Whether the use can be attained goes to ISS-ATTAIN. Whether sturgeon already propagate there goes to ISS-SPECIES. |
| `ISS-CRITERIA` | Dissolved oxygen criteria: values and derivation | What the proposed criteria are and how EPA derived them: the 66% and 74% saturation magnitudes, daily-average duration, exceedance frequencies, the three seasons and their dates, percent saturation versus mg/L, the ecological modeling behind the values, and the alternatives EPA considered (IV.C). |
| `ISS-SPECIES` | Species and life stages protected | Which species and life stages the standards protect, their status and what they need: Atlantic and shortnose sturgeon (including whether they already spawn or thrive in the zones), other oxygen-sensitive fish, and Endangered Species Act consultation (III.B.2, V). Whether the zones should carry the propagation use goes to ISS-USE; whether the criteria can be met goes to ISS-ATTAIN. |
| `ISS-ATTAIN` | Attainability | Whether the use and criteria can be met in the river from now on, and what limits that: causes of low oxygen, natural or background conditions, temperature, and the basin commission's attainability analysis (III.B.1, III.B.3). Past trends in water quality and what caused them go to ISS-DATA. |
| `ISS-ASSESS` | Assessing attainment | How attainment would be judged in the river: where and how often oxygen is measured, how exceedances are counted, and impaired-waters listing under CWA 303(d)/305(b) (VIII.C). What the criteria values are goes to ISS-CRITERIA. |
| `ISS-DATA` | Data, modeling and monitoring of river conditions | Data and models of the river's oxygen and water quality: past trends and their causes, the water-quality and eutrophication models, and the adequacy of monitoring (III.B.3). The ecological modeling behind the criteria values goes to ISS-CRITERIA; whether the criteria can be met in future goes to ISS-ATTAIN. |
| `ISS-JURIS` | States and the basin commission | The relationship of the federal standards to the Delaware River Basin Commission's and the states' own standards, studies and rulemakings, including the pace and handling of their process, and the conditions under which EPA would not promulgate or would withdraw (III.C, VII). Whether EPA has, or properly used, its authority (including the Administrator's Determination) goes to ISS-LEGAL. |
| `ISS-IMPL` | Implementation and compliance schedules | How the standards would be put into effect: NPDES permit limits, compliance schedules, variances, treatment upgrades and their timing, and other implementation mechanisms (VIII.A, VIII.B). This includes effluent limits for oxygen-demanding pollutants (ammonia, nitrogen) and the basis for them, and treatment plants' own loads and performance. What they cost goes to ISS-COST; data and models of the river itself go to ISS-DATA. |
| `ISS-EFFECTS` | Environmental and public effects | Effects of the rule, or of not adopting it, on water quality in general, the wider ecosystem, public health and recreation on the river. Effects on the protected species and life stages go to ISS-SPECIES; costs and economic benefits go to ISS-COST; effects on communities identified as overburdened go to ISS-EJ. Whether the criteria can be met goes to ISS-ATTAIN. |
| `ISS-COST` | Costs, benefits and economic effects | Costs of compliance (for example wastewater treatment plant upgrades), who pays (utilities, ratepayers), affordability, and the benefits and economic analysis (IX). Requests to weigh costs before acting take ISS-COST. |
| `ISS-EJ` | Environmental justice and community effects | Effects on communities the comment explicitly identifies as overburdened, low-income, minority or environmental justice communities, including health, access to the river, and how costs or benefits fall on them (X.J). A mention of "communities" or "households" alone isn't enough: use ISS-COST or the issue the statement is about. |
| `ISS-LEGAL` | Legal authority and procedure | Whether EPA has, or properly used, its authority under the Clean Water Act, including the Administrator's Determination and cooperative federalism; the comment period and hearings, including requests for additional review or comment time; and the statutory and executive order reviews other than environmental justice (III.A, I, X.A to X.I). How the federal action relates to the basin commission's or states' own process goes to ISS-JURIS. |
| `UNMAPPED` | No issue fits | Always available. Use it freely. |

### 2.10 Evidence (SiLab §4.6; TX-03)

For each occurrence, record **evidence links** and then the **evidence status**. The status describes what the submission provides, **never whether the claim is true**.

**Evidence link** fields: `source_type` (`attachment_content`, `in_text_data`, `firsthand_account`, `external_citation`), the `locator` of the evidence in the comment (or the citation text for external sources), `included` (true or false), and `link_basis`:

- `explicit`: the commenter connects the evidence to this occurrence ("as Table 2 shows", "see Attachment B", a footnote on the sentence).
- `inferred`: you connect them by content or placement, confidently. Record inferred links only when confident; otherwise make the status `EVIDENCE_UNCLEAR`.

**Status** (one per occurrence), applied in this order of precedence:

| Status | Use when | Synthetic example |
|---|---|---|
| `EVIDENCE_INCLUDED` | The submission itself provides potentially relevant data, a calculation, a passage or firsthand information | A monitoring-data table in the attachment, or "At our intake we measured…" |
| `EXTERNAL_EVIDENCE_CITED` | An identifiable outside source is referenced but not provided. **Docket documents count as external** (for example, EPA's technical support document), because they aren't in the submission | "See Jones et al. (2014)"; "EPA's own TSD, Table 4" |
| `EVIDENCE_UNCLEAR` | Material is present or cited, but how it bears on this occurrence needs inspection | A 30-page report is attached with no indication which assertions it supports |
| `NO_EVIDENCE_IDENTIFIED` | None of the above in the annotated material, **including vague appeals with no identifiable source** ("studies show…"). Say "vague appeal" in `notes`. This is not a judgment that the occurrence is false, invalid or unimportant | "The criteria are clearly unscientific." |

Recommendations get a status too. Usually it comes through their premises; give a recommendation a link only when evidence is tied to the recommendation directly.

**Edge cases** (v0.2):

- **An occurrence is never its own evidence.** A firsthand account is evidence (`firsthand_account`, so `EVIDENCE_INCLUDED`) for another occurrence when it is a **separate statement of something the commenter observed, measured or did**, with specifics (what, where, when or how much). A bare self-description that is itself the claim ("Our members have kept costs low") is the occurrence, with `NO_EVIDENCE_IDENTIFIED` unless something else supports it.
- **A document the claim is about isn't evidence for it.** "The Administrator's Determination concluded X" describes the document; cite it as evidence only when the commenter uses it as support for a different occurrence. Then it counts as external (§8 decision 3).
- **A number with no named source** ("is expected to bring $30 to 50 million a year in benefits") is part of the claim, not `in_text_data`: `NO_EVIDENCE_IDENTIFIED`, with "unsourced figure" in `notes`. `in_text_data` is data the commenter presents **in support of** another statement.
- **A cited finding that the commenter also asserts** ("The commission found in 2015 that sturgeon spawn here") is an occurrence; when it supports another occurrence, it is also an evidence passage for that one (`external_citation`, explicit or inferred). This applies to a finding used in the commenter's own argument, not to a submitted review of the literature (next item).
- **Submitted reports and literature reviews** (v1.1). When an attachment reviews or summarizes other people's studies, a finding it attributes to a cited source ("Jones (2014) reported that juvenile sturgeon grew more slowly below 5 mg/L") is **not an occurrence**. Record it as an evidence passage (`external_citation`, `included: false`; `explicit` when the report ties it to a conclusion, otherwise `inferred` or omitted) for the report's own conclusions. The occurrences are what the report or the commenter asserts in its own voice: its conclusions and syntheses ("taken together, these studies point to a threshold near 5 mg/L"), its recommendations, and any claim stated without attribution. A conclusion resting on cited findings is `EXTERNAL_EVIDENCE_CITED`; one resting on the report's own data or calculations is `EVIDENCE_INCLUDED`. **Test:** is the sentence's subject a cited study or author, and its verb a report of what they found ("found", "reported", "observed", "showed")? Then it is evidence, not an occurrence.

The spike records **evidence sources only**, not findings inside them (§9.6 stays open; finding-to-finding comparisons are deferred under TX-03).

### 2.11 Uncertainty and notes

Every record has `uncertain` (true or false) and `notes`. Use them instead of forcing a choice; adjudication resolves them. Ambiguous items are kept and labeled, never dropped (SiLab §7.5).

---

## 3. Pass 2: equivalence groups

Within one issue, group the adjudicated occurrences that are `EQUIVALENT`. Claims and recommendations are grouped separately. A singleton group is fine.

### 3.1 When two occurrences are `EQUIVALENT`

All of the following must hold:

1. **Same kind** (claim or recommendation).
2. **Same proposition or action**, regardless of wording, emphasis or tone.
3. **Same polarity and modality** ("must" ≠ "should"; "will cost" ≠ "could cost").
4. **Same scope on all six fields.** A field that is `unknown` in one and explicit in the other is a **scope difference**, so the pair is **not** equivalent. The one exception is when the explicit value only states the docket default (§1.2). A purpose clause isn't scope (§2.6, v1), so stating an aim never blocks a merge.
5. **Same quantity**, after converting units: 25 µg/L = 0.025 mg/L. Different denominators are different quantities: $50 per household per year ≠ $50 million in total.

Premises, cited evidence and the commenter's identity **don't matter**. Two recommendations to withdraw the rule are equivalent even if one cites cost and the other cites science (SiLab §7.8).

When in doubt, **don't merge**. A wrong merge erases a qualifier, so the spike's precision target for equivalence (95%) is stricter than its recall.

| # | A (synthetic) | B (synthetic) | Label |
|---|---|---|---|
| E1 | "The proposed oxygen criteria are too stringent." | "EPA's DO limits for the Delaware Estuary are overly strict." | `EQUIVALENT` (geography is the docket default) |
| E2 | "A 5 mg/L dissolved-oxygen criterion is too high." | "A DO criterion of 5,000 µg/L is too high." | `EQUIVALENT` (same value, converted units) |
| E3 | "EPA should withdraw the proposal; compliance costs are too high." | "EPA should withdraw the proposal; the science is outdated." | `EQUIVALENT` (premises differ, action is the same) |
| E4 | "The criteria are too stringent." | "The criteria are too stringent for Zone 5." | **Not equivalent.** `RELATED_COMPATIBLE`, subtype `qualifies` (B narrows, doesn't disagree) |
| E5 | "Compliance will cost about $50 per household per year." | "Compliance will cost about $50 million." | **Not equivalent.** Different measurement basis |
| E6 | "Utilities must upgrade treatment plants." | "Utilities will likely need to upgrade treatment plants." | **Not equivalent.** Modality (`must` vs `will`, hedged) |

---

## 4. Pass 3: pair labels (TX-01, TX-07)

Pairs are labeled between **groups** from pass 2, or between occurrences when they come from a pooled pair (see the experiment design). A group-pair label applies to every occurrence pair across the two groups.

- Label **claim–claim** and **recommendation–recommendation** pairs only. Claim–recommendation pairs aren't labeled in the spike.
- Labels are **symmetric** (TX-07). "A refines B" and "B refines A" get the same label.
- Labels describe **the propositions**, not the commenters. Two commenters who dislike each other's positions may still make compatible claims.

### 4.1 The six labels

| Label | Claims | Recommendations |
|---|---|---|
| `EQUIVALENT` | Same proposition and scope (§3.1). Normally already grouped in pass 2; use it here only for pairs pass 2 missed | Same action, target and scope |
| `DIRECT_CONFLICT` | Cannot both be true over their **whole shared scope** | Cannot both be adopted, including mutually exclusive alternatives |
| `PARTIAL_OR_QUALIFIED_CONFLICT` | Conflict only over **part** of the scope: one qualifies the other and disagrees on a sub-scope | Conflict only for part of the scope or population |
| `RELATED_COMPATIBLE` | Same subject; both can be true (including one narrowing the other without disagreeing) | Same subject; both can be adopted together (alternatives, refinements, complements) |
| `UNRELATED` | Different subjects, or no bearing on each other | Same |
| `INDETERMINATE` | You can't tell from the text, for example because a key term or scope is ambiguous | Same |

### 4.2 Decision procedure

Work through these in order and stop at the first that applies.

1. **Different subject?** If neither has any bearing on the other → `UNRELATED`. **Test** (v0.2): name the question each statement answers ("Will compliance cost ratepayers more?", "Are sturgeon spawning in Zone 4?"). If they answer the **same question**, or if the truth (or adoption) of one would give a reader a reason to accept or doubt the other, they are related. Sharing an issue or a broad topic ("costs", "the science") is **not** enough: "utilities face many unfunded mandates" and "the rule's benefits exceed its costs" are `UNRELATED`.
   - **One step, on the page** (v0.3): "a reason to accept or doubt" counts only when the link takes **one step that the two statements themselves supply**: the same object (the same provision, quantity, population or event) with one statement about its cause, effect, amount or existence. If you have to add a premise of your own to connect them, they are `UNRELATED`. "Summer water temperatures in the river have risen since 1990" and "the rule will force plants to add nitrogen removal" need an unstated step (that warmer water makes the criteria harder to meet without more removal): `UNRELATED`. "The rule will force plants to add nitrogen removal" and "sewer bills will rise to pay for the nitrogen removal" share the object (the nitrogen removal): related.
   - **Recommendations** (v0.3): related when they act on the **same target**: the rule as a whole, or the same part of it (the same criterion, use, schedule or analysis). A recommendation about the rule as a whole (finalize, withdraw, delay) is related to every recommendation about a part of it. Recommendations on two different parts are `UNRELATED` unless one makes the other impossible or pointless (step 4, *dependency*).
   - **Two effects of the same thing** (v0.4): "the rule will improve water clarity" and "the rule will help anglers" share a cause, not an object. They are related only if one effect brings about the other, or if they answer the same question; otherwise `UNRELATED`.
   - **Who pays and the rule** (v0.4): a recommendation about who pays for compliance, or how it is funded, acts on the rule's costs, so it is related to other recommendations about the costs and to recommendations about the whole rule. A recommendation about another actor's unrelated conduct is `UNRELATED` to recommendations on the rule.
   - **General duties** (v0.3): "EPA must follow the best available science" is related only to statements about the same duty or about whether EPA met it. Against a specific recommendation or claim on another target it is `UNRELATED`.
   - **When unsure**, choose by this test, don't fall back on `RELATED_COMPATIBLE`, and set `uncertain`. In the pilot, the two labelers' own reruns split on these borderline pairs about as often as the labelers did (spike 001 finding 16).
2. **Same proposition or action, same scope?** → `EQUIVALENT`.
3. **Can't tell** what one of them means, or whether their scopes overlap, from the text and the docket defaults → `INDETERMINATE`, with a `reason`: `ambiguous_term`, `ambiguous_scope`, `missing_context` or `needs_domain_expertise`. **Only when the ambiguity changes the label** (v0.2): if every reading gives the same label, use that label and set `uncertain`. **Bracketed inferences** in a normalized statement (§2.5) are the pass 1 reading: label on them, and set `uncertain` when the label depends on a bracket.
4. **Find the shared scope**: where population, timeframe, geography, measurement basis and conditions overlap. Then ask whether both can be true (claims) or both adopted (recommendations) there.
   - They disagree **throughout** the shared scope → `DIRECT_CONFLICT`.
   - They disagree in **part** of the shared scope, and agree or say nothing about the rest → `PARTIAL_OR_QUALIFIED_CONFLICT`. (SiLab §4.5: "small facilities 24 months, large 36" vs "all facilities need 36" disagree only about small facilities.)
   - They don't disagree anywhere → `RELATED_COMPATIBLE`.
   - The scopes don't overlap at all (different ecoregions; a future estimate vs a historical observation) → `RELATED_COMPATIBLE`, never a conflict.
   - **Recommendations: label the actions, not the stances** (v0.3). Two commenters on opposite sides often ask for things EPA could do together. Ask only: **could EPA do both, as written, at once?**
     - *Process against decision.* A request to study, reconsider an analysis, consult or weigh something conflicts with "finalize" only when one of them states timing that the other rules out ("before finalizing", "don't finalize until…" against "finalize now", "without delay", "by June") → `DIRECT_CONFLICT`, dimension `timeframe` (R6). Without such timing, EPA could do the study and finalize → `RELATED_COMPATIBLE`.
     - *Postponing against finalizing* (v0.4). A request to postpone, delay or put off the rule, or to wait until something happens, is a decision about timing, not a process request. It conflicts with any "finalize", even one with no timing, because a comment on a pending rule asks EPA to finalize **this** rulemaking → `DIRECT_CONFLICT`, dimension `timeframe` (R13).
     - *Starting over against finalizing* (v0.4). "Withdraw", "don't finalize" or "scrap the proposal and start again" against "finalize" → `DIRECT_CONFLICT`, dimension `polarity` (R14). It is `timeframe` only when the request names a time to come back.
     - *Purpose clauses* (v0.4). "Turn down the extension request so that the standards take effect this year" states timing for the decision on the rule: label it on that timing against postponements (`DIRECT_CONFLICT`, `timeframe`), and as `RELATED_COMPATIBLE`, `refines`, against a plain "finalize". A purpose clause is timing when it says when; it is rationale when it says why.
     - *Finalize against change.* "Finalize the rule" and "strengthen (or weaken, or change) part X" can both be adopted by finalizing a changed rule → `RELATED_COMPATIBLE`, subtype `refines`. They conflict only when one says "as proposed", "unchanged" or "don't change X" → `PARTIAL_OR_QUALIFIED_CONFLICT`, dimension `value` (they disagree about part X only). Strengthen X against weaken X → `DIRECT_CONFLICT`, dimension `value`.
     - *Dependency.* If one asks EPA not to adopt (or to withdraw) a part that the other's action depends on, they can't both be adopted: "don't designate the propagation use in Zone 4" against "set a stricter Zone 4 criterion to protect propagation" → `DIRECT_CONFLICT`, dimension `polarity`.
     - *Endorsements.* "Adopt the positions in the City's comments" (§2.1) has no content in this comment. Against another endorsement of the same party's comments → `EQUIVALENT`. Against anything else → `INDETERMINATE`, reason `missing_context`.
     - *Attached rationale or rebuttal.* "Finalize the rule even though dischargers oppose it" asks for the same action as "finalize the rule": premises and rebuttals aren't scope (§3.1) → `EQUIVALENT`. Urgency is not rationale (v0.4): "finalize" against "finalize without delay" is `RELATED_COMPATIBLE`, subtype `qualifies` (timeframe, §2.6).
5. Add the **subtype** (`qualifies`, `alternative`, `refines`, or none) and, for conflicts, the **dimension**: `polarity`, `value`, `population`, `timeframe`, `geography`, `measurement_basis`, `condition` or `modality`.

**Subtypes for claims** (v0.2): `qualifies` when one narrows the other's scope (C2, C3), including when it adds a population, condition or timeframe the other lacks; `refines` when one adds detail to the same scope without narrowing it: a cause, a mechanism or a number ("sturgeon spawn here" and "sturgeon spawn here because of treatment upgrades"); `alternative` isn't used for claims. A pair that is near-equivalent but differs in one scope field is `RELATED_COMPATIBLE` with `qualifies` (§3.1, rule 4), not `EQUIVALENT`. **Presupposition** (v0.3): when one claim takes the other as given and adds to it ("the rule will force plants to add nitrogen removal"; "sewer bills will rise to pay for the nitrogen removal"), the pair is `RELATED_COMPATIBLE`, subtype `refines`.

**Subtypes for recommendations** (v0.3): `qualifies` when one narrows the other's scope (population, geography, timeframe or condition) for the same action (R3 without its exemption would be `qualifies`); `refines` when one specifies the other's action further (a value, a schedule, a changed part) without narrowing who or where it applies to (R4; finalize against strengthen X); `alternative` when they are different actions offered toward the same end (R1, R2). Otherwise none.

**Predictions about EPA against claims** (v0.3): "EPA will probably weaken the rule under pressure" answers a different question from "the rule is overdue" or "the science supports the rule": `UNRELATED`, even when the two commenters share a stance.

### 4.3 Worked examples

**Claims**

| # | A (synthetic) | B (synthetic) | Label | Subtype / dimension |
|---|---|---|---|---|
| C1 | "Most municipal plants will need costly upgrades to meet the criteria." | "Most municipal plants can meet the criteria without upgrades." | `DIRECT_CONFLICT` | — / polarity |
| C2 | "The DO criteria are achievable in every covered zone." | "The DO criteria are achievable in Zone 3 but not in Zone 4." | `PARTIAL_OR_QUALIFIED_CONFLICT` | `qualifies` / geography |
| C3 | "The DO criteria are achievable in most of the covered estuary." | "The DO criteria are achievable in Zone 3." | `RELATED_COMPATIBLE` | `qualifies` / — |
| C4 | "Compliance will cost utilities $2 billion over 20 years." (estimate) | "Utilities spent $400 million on nitrogen upgrades from 2010 to 2016." (observed) | `RELATED_COMPATIBLE` | — / — (different timeframe and basis: a hard negative) |
| C5 | "Juvenile sturgeon are the most oxygen-sensitive species in the estuary." | "Ammonia discharges are driven mainly by a few large treatment plants." | `UNRELATED` | — |
| C6 | "The proposed criteria are too high." | "The proposed criteria are too lenient." | `INDETERMINATE` | reason `ambiguous_term` ("too high" may mean too stringent) |

**The `QUALIFIES` split (TX-01).** C2 and C3 are the paired example. Both narrow a broader claim to a sub-scope (Zone 3). C2's B also **denies** the broad claim for Zone 4, so the pair disagrees on a sub-scope: `PARTIAL_OR_QUALIFIED_CONFLICT`. C3's B only narrows: `RELATED_COMPATIBLE`. The test: **does the narrower statement say, or clearly imply, that the broader one is false somewhere?**

**Recommendations**

| # | A (synthetic) | B (synthetic) | Label | Subtype / dimension |
|---|---|---|---|---|
| R1 | "EPA should finalize the federal criteria." | "EPA should leave the criteria to the basin commission instead of promulgating federal ones." | `DIRECT_CONFLICT` | `alternative` / — |
| R2 | "EPA should phase in the criteria over ten years." | "EPA should offer variances to small dischargers." | `RELATED_COMPATIBLE` | `alternative` / — |
| R3 | "EPA should finalize criteria for all covered zones." | "EPA should finalize the criteria but exempt upper Zone 5." | `PARTIAL_OR_QUALIFIED_CONFLICT` | — / geography |
| R4 | "EPA should include a compliance schedule." | "EPA should include a 10-year compliance schedule for small treatment plants." | `RELATED_COMPATIBLE` | `refines` / — |
| R5 | "Set the Zone 4 daily-mean DO criterion at 5.0 mg/L." | "Set the Zone 4 daily-mean DO criterion at 4.0 mg/L." | `DIRECT_CONFLICT` | — / value |
| R6 | "Finalize by 2025, citing EPA's sturgeon data." | "Delay finalizing until 2030, citing the same sturgeon data." | `DIRECT_CONFLICT` | — / timeframe (same evidence, incompatible deadlines) |
| R7 (v0.3) | "EPA should finalize the rule." | "EPA should re-examine its benefit estimates." | `RELATED_COMPATIBLE` | — / — (EPA could do both; no timing stated) |
| R8 (v0.3) | "EPA should finalize the rule without further delay." | "EPA should re-examine its benefit estimates before finalizing." | `DIRECT_CONFLICT` | — / timeframe |
| R9 (v0.3) | "EPA should finalize the rule." | "EPA should make the Zone 4 summer criterion stricter." | `RELATED_COMPATIBLE` | `refines` / — |
| R10 (v0.3) | "EPA should finalize the rule as proposed." | "EPA should make the Zone 4 summer criterion stricter." | `PARTIAL_OR_QUALIFIED_CONFLICT` | — / value |
| R11 (v0.3) | "EPA should not designate Zone 4 for propagation." | "EPA should set a stricter Zone 4 criterion to protect sturgeon spawning." | `DIRECT_CONFLICT` | — / polarity (dependency) |
| R12 (v0.3) | "EPA should adopt the positions in the basin commission's comments." | "EPA should extend the compliance schedule." | `INDETERMINATE` | reason `missing_context` |
| R13 (v0.4) | "EPA should finalize the rule." | "EPA should put the rule on hold until the new monitoring results are in." | `DIRECT_CONFLICT` | — / timeframe |
| R14 (v0.4) | "EPA should finalize the rule." | "EPA should scrap this proposal and start again." | `DIRECT_CONFLICT` | — / polarity |
| R15 (v0.4) | "EPA should finalize the rule." | "EPA should finalize the rule this year." | `RELATED_COMPATIBLE` | `qualifies` / — |

**The `ALTERNATIVE_TO` split (TX-01).** R1 and R2 are the paired example. Both offer alternative routes. R1's options can't both be adopted (leaving the criteria to the commission is offered **instead of** federal promulgation), so they conflict. R2's options can be combined, so they're compatible. The test: **could EPA do both at once without contradiction?** If the text says "instead of" or "rather than", treat the options as exclusive unless it's clear they could coexist.

**A recommendation conflict isn't a factual contradiction** (SiLab §4.4). R6's commenters may agree on every fact; they disagree on policy. Label it on the actions alone.

### 4.4 Hard negatives to watch for

These look like conflicts or equivalents and usually aren't (SiLab §7.5, §7.8): the whole estuary vs one zone or season; future estimates vs historical observations; the same number in different units, years, dollars or denominators; different statistics (daily mean vs instantaneous minimum; mg/L vs percent saturation); different species or life stages; "must" vs "can"; and (v0.3) opposite stances asking for actions EPA could take together (R7, R9). Check scope, and for recommendations whether both could be done, before choosing a conflict label.

---

## 5. Agreement and adjudication (AM-03)

- **Independent first.** In passes 1 and 3, annotators don't see each other's work, or any model output, before submitting.
- **Agreement measures.** Pass 1: span-level F1 between the annotators, using the matching rule in AM-02 (experiment design §6.1), plus agreement on kind and on evidence status. Pass 3: Cohen's κ on the six labels, plus κ with the labels collapsed to conflict (direct or partial), compatible (equivalent or related), and other.
- **Revise-before-scaling rule.** If pair κ < 0.6, or pass-1 span F1 < 0.70, on the pilot, revise the rubric before annotating further (AM-03; the 0.70 F1 threshold is proposed here). With fewer than about 50 labeled pairs, κ is too noisy to be a pass or fail on its own: report it with its interval and read the disagreements.
- **Adjudication.** The two annotators discuss each disagreement and record the result, its reason and who decided. If they can't agree, the lead decides or the item becomes `INDETERMINATE`. Raw annotations are kept alongside adjudicated ones (SiLab §7.9).
- **Rubric changes.** Every change gets an entry in the change log (§7) with its date, reason, and the dev comments that prompted it. **After v1 is frozen, the rubric changes only on dev evidence.** A change prompted by a holdout comment means re-annotating every holdout comment it affects, recorded in the contamination log.

- **Known open items in v1** (spike 001 finding 24). v1 has no specific rule for these. Annotate by the general rules, set `uncertain`, say which item it is in `notes`, and let adjudication decide:
  - evaluative "it is unfair to X" or "it makes no sense to X": a claim unless it asks someone to act (§2.2 test);
  - a "they" with no clear referent as a recommendation's actor: `unknown` (§2.1);
  - claims unrelated to the rule (foreign policy, general value judgments): annotate as `UNMAPPED` claims only if assessable (§2.1), otherwise skip;
  - rhetorical questions that assert a claim rather than request an action (§2.2 table);
  - a verb shared by split conjuncts: give each occurrence the shortest span that holds its own conjunct, and note the shared verb;
  - a hedge on support ("in theory"): keep it in the span, and set `uncertain`;
  - "raise the standard": `ISS-OVERALL` when it reads as support for the proposed rule, `ISS-CRITERIA` when it asks for a different value;
  - a reported source ("the utility told me X"): its citation status applies to claims split out of X.

---

## 6. Record formats (for the annotation tool and Pydantic models)

The fields annotations must export, as JSONL. Claude Code turns these into Pydantic models (ADR 0009). All locators use the AM-09 normalized text: `{doc_id, page, start, end}`, where `doc_id` is the comment ID (body) or the attachment ID.

- **Occurrence:** `occurrence_id` (deterministic hash of source ID and span offsets, TX-06), `comment_id`, `annotator`, `kind`, `spans[]`, `restatement_spans[]`, `normalized_statement`, `scope` (six fields: value, status, span), `action`, `target` and `actor` (recommendations), `issue_primary`, `issue_secondary`, `evidence_status`, `uncertain`, `notes`, `rubric_version`.
- **Evidence link:** `occurrence_id`, `source_type`, `locator` or `citation_text`, `included`, `link_basis`.
- **Premise link:** `recommendation_id`, `claim_id`, `cue_span`.
- **Equivalence group:** `group_id`, `issue`, `kind`, `member_occurrence_ids[]`, `annotator`, `reviewer`.
- **Pair label:** `pair_id`, `a`, `b` (group or occurrence IDs), `kind`, `label`, `subtype`, `dimension`, `indeterminate_reason`, `annotator`, `pair_source` (`within_issue`, `cross_issue_recommendation`, `pooled`, `random_cross_issue`, `flagged`, `challenge`), `uncertain`, `notes`.
- **Adjudication record:** `item_id`, the two raw values, `final_value`, `reason`, `decided_by`.

Annotation files hold quoted spans, so they live in the gitignored `data/annotations/{dev,holdout}/` and are never committed. Only their hashes go in the manifest.

---

## 7. Change log

| Version | Date | Change | Prompted by |
|---|---|---|---|
| v0 | 2026-12-01 | First draft, synthetic examples only | — |
| v0.1 | 2026-12-01 | Retargeted to EPA-HQ-OW-2023-0222 (ADR 0016): docket defaults, synthetic examples rewritten for an estuary dissolved-oxygen rule, scope-field illustrations, issue-list seeding (RTC now exists, A-06). Lead confirmed the §8 decisions. No rule changed | ADR 0016 |
| v0.2 | 2026-12-04 | Decision tests added, none of the semantics changed (SiLab §4.4, §4.6, §7.5): neutral record descriptions, frames, endorsements (§2.1); obligation vs possibility (§2.2); restatement test, presuppositions, lists (§2.3); span frames (§2.4); primary and secondary issue rules, decision-on-the-rule rule, issue list v0.1 (§2.9); evidence edge cases (§2.10); related vs unrelated test, `INDETERMINATE` only when it changes the label, bracketed inferences, claim subtypes (§4.2); docket geography confirmed (§1.2) | Task 10 pilot, Claude annotators (ADR 0018, spike 001): dev comments -0589, -0519, -0362, -0337, -0378 |
| v0.3 | 2026-12-04 | Decision tests added, none of the semantics changed: duplicate text (§1.1); support isn't "unchanged" (§2.1); legal-requirement and urgency statements are claims (§2.2); trailing punctuation, request frames, negating frames, bare support (§2.4); no cue, no link (§2.8); references resolved before EJ, more-time requests (§2.9), issue list v0.2; one-step related test, related recommendations share a target, general duties (§4.2 step 1); recommendations labeled on the actions: process vs decision, finalize vs change, dependency, endorsements, attached rebuttals (§4.2 step 4); presupposition, recommendation subtypes, predictions (§4.2); examples R7–R12; `cross_issue_recommendation` pair source (§6, spec 006 FR-7 amendment) | Task 10 round 2 and the pass 3 rerun (spike 001, findings 11–16): dev comments -0341, -0284, -0689, -0606, -0625, and the round 1 comments |
| v0.4 | 2026-12-04 | Decision tests added, none of the semantics changed: other actors, wishes, claims inside an "if" (§2.1); which mention anchors a restatement, urgency as a restatement, everyday lists (§2.3); question frames, source phrases (§2.4); urgency is timeframe (§2.6); issue list v0.3 with `ISS-EFFECTS` (§2.9); two effects of the same thing, who pays (§4.2 step 1); postponing against finalizing, starting over against finalizing, purpose clauses, urgency isn't rationale (§4.2 step 4); examples R13–R15 | Task 10 round 3 (spike 001, findings 17–21): dev comments -0714, -0610, -0644, -0659, -0511 |
| v1 | 2026-12-08 | Frozen. Purpose clauses aren't scope (§2.4, §2.6, §3.1); issue list v1 (the issues of v0.3, frozen); known open items listed with interim handling (§5). No other rule changed | Task 10 round 4 (spike 001, finding 22): dev comments -0663, -0467; lead's decision to freeze (ADR 0019) |
| v1.1 | 2026-12-08 | One decision test added, none of the semantics changed: findings that a submitted report or literature review attributes to cited studies are evidence for its conclusions, not occurrences (§2.10). Issue list unchanged (v1) | Dev annotation set `dev30` (ADR 0020; spike 001 finding 25): dev comment -0313, where the annotators split 203 to 58 occurrences on this question; lead's decision (ADR 0021) |

## 8. Decisions in this draft (confirmed by the lead, 2026-12-01)

1. **Unknown vs explicit scope blocks equivalence** (§3.1). This is strict on purpose (equivalence precision target 95%). It will produce more `RELATED_COMPATIBLE` pairs, and lower canonicalization recall.
2. **Support or opposition statements are recommendations** (§2.2), with the action inferred. Many short comments will then have exactly one occurrence.
3. **Docket documents count as external evidence** (§2.10), and vague appeals ("studies show") count as `NO_EVIDENCE_IDENTIFIED`.
4. **Multi-parameter statements are split by default** (A6).
5. **Restatements within a comment are one occurrence** (§2.3), and model duplicates of them aren't false positives.
6. **Claim–recommendation pairs aren't labeled** (§4). This follows TX-01, but say so explicitly in the gate report.
7. **The 0.70 span-F1 threshold** for revising the rubric (§5) is new; AM-03 sets only the κ threshold.

### v0.2 decisions (drafted by Claude Code 2026-12-04; confirmed by the lead 2026-12-04)

8. **Decision-on-the-rule recommendations share `ISS-OVERALL`** (§2.9). Finalize, don't finalize, withdraw, reconsider and delay all go there, with the part they name as secondary, so opposing positions are paired in pass 3. The pilot paired none of them across issues. *(2026-12-04: not enough on its own, because opponents often ask for process steps rather than a decision; the lead approved the FR-7 amendment that pairs every recommendation group across issues, which makes pairing independent of this rule. The rule stays for issue reporting.)*
9. **`INDETERMINATE` only when the ambiguity changes the label** (§4.2 step 3).
10. **Related means the same question, or bearing on each other's truth** (§4.2 step 1). Sharing an issue isn't enough.
11. **Neutral descriptions of the record aren't occurrences** (§2.1). This extends the rule for neutral restatements of the proposal to what the commission, states and EPA did.
12. **An occurrence is never its own evidence** (§2.10). A firsthand account counts as evidence only for a different occurrence.

### v0.3 decisions (drafted by Claude Code 2026-12-04; confirmed by the lead 2026-12-04)

13. **Recommendations are labeled on the actions, not the stances** (§4.2 step 4). Opposite stances that ask for things EPA could do together are `RELATED_COMPATIBLE`. This keeps conflict counts honest but means fewer conflicts than a stance-based reading would give.
14. **Support means "finalize", not "finalize unchanged"** (§2.1). "Finalize" against "strengthen X" is compatible (`refines`); only an explicit "as proposed" makes it a partial conflict.
15. **Process requests conflict with "finalize" only on stated timing** (§4.2 step 4, R7, R8).
16. **Related needs one step that the statements supply** (§4.2 step 1). Stricter than v0.2's "a reason to accept or doubt", on purpose: the related-or-unrelated boundary produced most disagreements and most run-to-run instability (spike 001 findings 15, 16).
17. **Endorsements of other comments are `INDETERMINATE` (`missing_context`) against substantive recommendations** (§4.2 step 4). With every recommendation now paired across issues, each endorsement adds such pairs; they are honest about what the text supports, and the evaluation can report them separately.
18. **A rationale or rebuttal attached to an action isn't scope** (§4.2 step 4): "finalize despite the objections" is `EQUIVALENT` to "finalize". Pass 2 should then merge them too (§3.1).
19. **References are resolved before the `ISS-EJ` test** (§2.9). A statement about "our community" qualifies when the comment identifies that community as overburdened elsewhere. This reverses the round 2 adjudication of two items.

### v0.4 decisions (drafted by Claude Code 2026-12-04; confirmed by the lead 2026-12-04)

20. **A postponement conflicts with any "finalize"** (§4.2 step 4, R13), even a "finalize" with no timing, because a comment asks EPA to finalize this rulemaking. This settles all three conflict disagreements of round 3. It also means more conflicts get counted than under v0.3.
21. **Urgency is timing, not emphasis** (§2.6, R15). "Finalize" and "finalize without delay" are not `EQUIVALENT`, so they aren't merged in pass 2. This follows the strict-scope rule (decision 1), and it is what the round 3 reviewer and both labelers did.
22. **Requests aimed at other actors are in scope when they're about the rule, its implementation or who pays** (§2.1). Wishes count when they name an action; an unnamed actor stays `unknown`.
23. **A new issue, `ISS-EFFECTS`** (issue list v0.3), for effects on water quality, the ecosystem, health and recreation. Round 3 had 4 such claims under `UNMAPPED`. The alternative is to leave them `UNMAPPED`, which the rubric allows; a separate issue lets pass 3 pair them within an issue.
24. **Everyday lists stay one occurrence** (§2.3). This narrows A6's split-by-default to things the agency sets separately.
25. **Source phrases that name data stay in the span** (§2.4). This reverses one round 3 span decision.

### v1 decisions (confirmed by the lead 2026-12-08)

26. **Purpose clauses aren't scope** (§2.6). A clause giving the aim of an action stays in the span and the statement but not in the scope fields, unless removing it would widen the action's reach.
27. **Rubric v1 and issue list v1 are frozen** (ADR 0019). Holdout annotation uses them; later changes need dev evidence and follow §5. The finding 24 items are handled as known open items (§5), not as new rules.

### v1.1 decisions (confirmed by the lead 2026-12-08)

28. **Cited findings in a submitted report are evidence, not occurrences** (§2.10, ADR 0021). Only the report's own conclusions, syntheses and recommendations are occurrences. This keeps one literature review from outweighing the rest of a set (one dev report gave 203 occurrences under the other reading), and it matches what the tool maps: claims to the evidence the commenter supplied. Findings inside sources stay unrecorded beyond the citation (§2.10, TX-03).
