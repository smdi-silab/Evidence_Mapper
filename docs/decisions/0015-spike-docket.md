# ADR 0015: Spike docket EPA-HQ-OW-2017-0010

- **Status:** Superseded by ADR 0016
- **Date:** 2026-12-01
- **Register:** DS-01 (decided), D-03 (amended), A-01, A-06, TX-05

## Context
DS-01 asked for a completed EPA action with a final rule and a response-to-comments (RTC) document, 300–1,000 unique submissions, and mostly text-extractable attachments. D-03 (Decided) set the 300–1,000 range. The spec 003 shortlist found 25 EPA dockets in that range, and hand-downloaded samples from four of them were mostly text.

Getting any docket into the spike, however, needs a bulk download from Regulations.gov (about a day to arrive) plus attachments downloaded by hand in a browser, because scripted downloads are refused (spec 003). One bulk download has already arrived: EPA-HQ-OW-2017-0010, *Numeric Nutrient Criteria for Missouri Lakes and Reservoirs*. Spec 004 froze it completely as `EPA-HQ-OW-2017-0010.v1`:
- 139 of 139 posted comments, all with a body;
- 30 of 30 attachments frozen and extracted, with 244 of 245 PDF pages having text;
- two mass-mail campaigns (57 and 1,101 submissions), so the 139 posted comments stand for 1,295 received.

The project lead chose to run the spike on this docket now and use a larger docket after the spike.

## Decision
- **Primary spike docket:** EPA-HQ-OW-2017-0010, freeze `EPA-HQ-OW-2017-0010.v1` (manifest in `data/manifests/freezes/`).
- **Departures from DS-01 and SiLab §7.4 item 1,** accepted for the spike:
  - **No final rule.** The docket holds a 2017 proposed rule and supporting material only; it is not a completed action.
  - **No RTC document** found by title.
  - **139 posted comments,** about 139 unique after collapsing the two campaigns, below the 300–1,000 range.
- **D-03 is amended, not dropped.** The 300–1,000 range and the "completed action with a final rule and an RTC document" criteria apply to the **larger docket after the spike**, chosen from the spec 003 shortlist.
- **Backup:** none downloaded. If the primary proves unusable during the spike, the fallback is a shortlist docket that meets DS-01, with EPA-HQ-OPPT-2020-0642 (TCE) the strongest on measured figures. It would need its own bulk download and freeze.
- Gate definitions (ADR 0002) and the six pair labels (ADR 0010) are unchanged.

## Consequences
- **Annotation can start now** on frozen, complete data. The sample of 60–80 comments (SiLab §7.4 item 2) comes from 139, with near-duplicates, campaigns, short and long comments, and text attachments all present.
- **Smaller holdout denominators.** With about 139 unique comments, the AM-05 minimums for the holdout (≥30 genuine conflicts, ≥100 gold occurrences, ≥50 equivalent pairs) may not be reached. Rates below the minimums are reported as *directional*, as AM-05 already requires. This is the main cost of the choice.
- **No outside issue reference.** A-06 fails for the spike docket: there is no RTC document. TX-05's taxonomy is seeded from the proposed rule's preamble, as already recommended, and issue coverage has no agency reference.
- **No agency outcome.** There is no final rule to compare against. The spike doesn't judge outcomes, so this limits only context, not the metrics.
- **Generalization.** Results speak to a small, regional water-quality proposal. Scale, and the 300–1,000-comment range, are tested on the larger docket after the spike.
- **DS-02 gets real cases.** The two campaigns (57 and 1,101) exercise near-duplicate collapse.

## Alternatives considered
- **A shortlist docket that meets DS-01** (for example TCE, 486 posted comments, a final rule and RTC candidates): meets every criterion, but needs a bulk download of about a day plus hand-downloading its attachments. Deferred to after the spike.
- **Pilot on this docket and keep a qualifying primary:** keeps D-03 intact, but delays the spike's main dataset. Not chosen.
