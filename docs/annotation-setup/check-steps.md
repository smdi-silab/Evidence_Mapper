# Setup check: what to label (spec 006, T1b)

Made-up text only. Start Label Studio with
`docs/annotation-setup/start-label-studio.sh setupcheck` (see `docs/annotation-setup.md` §2),
create a project with `check-pass1.xml`, import `check-task.json`, then:

1. **CLAIM** over `The proposed oxygen criteria are too strict 🐟 for small utilities.`
   (it contains a character outside the Basic Multilingual Plane). Fill in: statement (any
   text), primary issue `ISS-CRIT`, evidence status `EVIDENCE_INCLUDED`, scope `population`
   value `small utilities` with status `explicit`, every other scope status `unknown`.
2. **RECOMMENDATION** over `EPA should extend the compliance schedule by ten years`. Fill in:
   statement, primary issue `ISS-COST`, secondary issue `UNMAPPED`, evidence status
   `NO_EVIDENCE_IDENTIFIED`, action `extend` (`explicit`), target `compliance schedule`
   (`explicit`), actor `EPA` (`explicit`), every scope status `unknown`, tick `uncertain`,
   and a note.
3. **CUE** over `because`. Draw `justified_by` from the recommendation to the claim, and `cue`
   from the cue to the claim.
4. **EVIDENCE** across the page boundary: select from `covers only one summer season.` (end of
   attachment 1, page 1) through `Page three says` (start of page 3), crossing the header.
   Set source type `attachment_content`, `included`, link basis `inferred`. Draw
   `evidence_for` from the evidence to the claim.
5. **SCOPE_SPAN** over `spawning reach` with a `scope:geography` relation to the claim.
6. **RESTATEMENT** over `Its last page about costs.` with a `restates` relation to the
   recommendation.
7. Submit. Reopen the task, wait 30 seconds, add a short evidence note to the EVIDENCE region
   (Label Studio keeps **Update** disabled until something changes), and **Update**.
8. Export **JSON** and hand the file over, with what you saw: any request to a host other than
   127.0.0.1; whether each field block appeared only for the right region; the `lead_time`
   in the export.
