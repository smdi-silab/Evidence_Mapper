# ADR 0016: Spike docket EPA-HQ-OW-2023-0222

- **Status:** Accepted
- **Date:** 2026-12-01
- **Supersedes:** ADR 0015
- **Register:** DS-01 (decided, revised), D-03 (amendment withdrawn), A-01, A-06, TX-05

## Context
ADR 0015 chose EPA-HQ-OW-2017-0010 (Missouri lakes) for the spike. With about 139 unique comments, the holdout would probably fall short of the AM-05 minimums (≥30 genuine conflicts, ≥100 gold occurrences, ≥50 equivalent pairs). Rates below those minimums can only be reported as *directional*. That raises the chance of a NARROW result for a reason that has nothing to do with the method. The project lead chose to switch to a docket that meets DS-01 now, instead of waiting until after the spike.

The lead picked EPA-HQ-OW-2023-0222, *Water Quality Standards to Protect Aquatic Life in the Delaware River*. The spec 003 shortlist didn't include it, because its final rule was posted in 2025 and the shortlist only covered final rules posted 2022–2024. A read-only API check on 2026-12-01 (36 requests, metadata only) found:
- **Final rule:** EPA-HQ-OW-2023-0222-0728, posted 2025-09-29. The proposed rule is -0001 (2023-12-21), and a correction is -0263.
- **RTC documents** (subtype "Comment Response"): -0839 *EPA Responses to Public Comments*, and -0822, one chapter of a multi-part response.
- **443 posted comments.** There are 397 documents, 394 of them supporting material.
- **Random sample of 30 comments (seed 0):**
  - 3 have attachments: 3 attachments in all, PDF (3) and DOCX (1), none restricted.
  - The sample's `duplicateComments` sum is 30, so there are no campaigns in the sample.
  - **Assumption:** scaled up from the sample, about 45 attachments in all. Not measured.
  - **Measured later the same day** from the bulk-download CSV: 58 comments have 64 distinct attachments (80 download links, because 16 attachments are offered in two formats). 63 are available as PDF, none are restricted, and one campaign row stands for 1,163 submissions. Full profile: experiment design §2.1.

## Decision
- **Primary spike docket:** EPA-HQ-OW-2023-0222. Its freeze, expected to be `EPA-HQ-OW-2023-0222.v1`, will be made with spec 004's `import` command once the bulk download and attachments arrive.
- **DS-01 is met.** The docket is a completed EPA action with a final rule and an RTC document, and has 443 posted comments. Unique submissions after campaign collapse, and the text-extractable share of attachments, will be measured at freeze time.
- **D-03's ADR 0015 amendment is withdrawn.** The 300–1,000 range applies to the spike again.
- **The Missouri freeze stays.** `EPA-HQ-OW-2017-0010.v1` is kept, unchanged, for development work that doesn't use the primary docket, such as trying out the rubric or testing the pipeline. Its results never count toward the gate.
- **Backup:** unchanged from ADR 0015. The fallback is a shortlist docket that meets DS-01, and EPA-HQ-OPPT-2020-0642 (TCE) is the strongest on measured figures.
- Gate definitions (ADR 0002) and the six pair labels (ADR 0010) are unchanged.

## Consequences
- **Larger holdout denominators.** With about 443 comments, the AM-05 minimums are more likely to be reached. This is not guaranteed: the number of genuine conflicts depends on the content, and is measured during annotation.
- **Freeze done (2026-12-02):** `EPA-HQ-OW-2023-0222.v1` is complete: 443 of 443 comments and 80 of 80 attachment files. 56 of 63 PDFs (89%) have text, which meets DS-01's 80% threshold, and 643 of 753 pages have text. Seven scanned PDFs aren't annotated; one is 55 pages long.
- **Annotation waited for the freeze.** The bulk download takes about a day to arrive. After it arrives:
  1. Run `attachment-links`.
  2. Download the 80 attachment links in a browser.
  3. Run `collect-attachments`, then `import`.
  4. Lock the holdout split before any prompt work begins.
- **A-06 holds.** An RTC document exists, so issue coverage has an outside agency reference. TX-05 can still seed its issue taxonomy from the proposed rule's preamble, and can check it against the RTC.
- **Work drafted for the Missouri docket needed retargeting.** The annotation rubric (v0.1) and the experiment design (v0.1) were retargeted on 2026-12-01.
- **Shortlist gap.** The shortlist's 2022–2024 final-rule window missed this docket. That doesn't affect the decision, but any later shortlist run should widen the window.

## Alternatives considered
- **Keep EPA-HQ-OW-2017-0010 (ADR 0015):** the data is ready now, but the small holdout risks a NARROW result. Rejected by the lead.
- **TCE, EPA-HQ-OPPT-2020-0642 (shortlist rank 1):** also meets DS-01, but its sample suggests about 180 attachments, against 64 here.
