# Docket shortlist: shortlist-20261201T172451Z

- **Run date (UTC):** 2026-12-01T17:24:51+00:00
- **Tool:** evidence-mapper shortlist 0.1.0, commit `cb128acc0887693c020aff9327408a0f3e6c45d7`
- **Complete:** every phase finished.

Metadata only: docket and document IDs and titles, counts, formats and shares. No comment text, comment titles or submitter details.

## Query

| Option | Value |
|---|---|
| Final rule posted | 2022-01-01 to 2024-12-31 |
| Posted comments | 300 to 1000 |
| Top N sampled | 10 |
| Comments sampled per docket | 30 |
| PDFs checked per docket | 5 (max 25 MB each) |
| Seed | 0 |
| Text-layer threshold | 20 non-whitespace characters per page |

## Request use

- API requests: **563 of 800** budget (800 served from the cache)
- Attachment downloads: 37
- Retries: 0; rate-limit waits: 0; `X-Ratelimit-Remaining` at the end: 470
- HTTP status counts: 200: 563
- Stopped early: **no**

## Discovery and progress

- EPA `Rule` documents found: 1405 of 1405 reported, in 6 page(s)
- Dockets found: 1179; excluded: 239; kept: 940

| Exclusion | Dockets excluded |
|---|---|
| title `Air Plan Approval` | 9 |
| title `Approval and Promulgation of` | 13 |
| title `Pesticide Tolerances?` | 209 |
| subtype `Correction` | 9 |
| subtype `Withdrawal` | 1 |

A docket is excluded only when all of its `Rule` documents match. It is counted under every pattern that matched, so the rows can add up to more than the total.

| Kept dockets by outcome | Count |
|---|---|
| Not yet counted | 0 |
| Outside the comment range | 915 |
| In range, documents not yet listed | 0 |
| In range, documents listed (not sampled) | 15 |
| In range, sampled | 10 |
| Failed (see `error` in shortlist.jsonl) | 0 |

## Ranked dockets

Ranking: dockets with an RTC candidate first, then the most recent final rule, then docket ID. Sample columns are filled for the top N only.

| Rank | Docket | Title | Posted comments | Final rule | RTC candidates | With attachments | With download links | Pages with text |
|---|---|---|---|---|---|---|---|---|
| 1 | EPA-HQ-OPPT-2020-0642 | Trichloroethylene (TCE); Rulemaking under TSCA Section 6(a) | 486 | yes (2024-12-17) | EPA-HQ-OPPT-2020-0642-0049, EPA-HQ-OPPT-2020-0642-0717, EPA-HQ-OPPT-2020-0642-0726 | 9/30 (30%) | 9/30 (30%) | no PDFs measured |
| 2 | EPA-HQ-OAR-2003-0118 | Significant New Alternatives Policy (SNAP) Program for Section 612 of CAA Amendments of 1990 (Protection Stratospheric Ozone) | 813 | yes (2024-12-11) | EPA-HQ-OAR-2003-0118-0423 | 30/30 (100%) | 0/30 (0%) | no PDFs measured |
| 3 | EPA-R08-OAR-2023-0489 | Air Plan Partial Approval and Partial Disapproval; Wyoming; Regional Haze Plan for the Second Implementation Period | 437 | yes (2024-12-02) | EPA-R08-OAR-2023-0489-0469, EPA-R08-OAR-2023-0489-0470, EPA-R08-OAR-2023-0489-0480 | 1/30 (3%) | 1/30 (3%) | no PDFs measured |
| 4 | EPA-HQ-OAR-2023-0434 | Methane Emissions and Waste Reduction Incentive Program for Petroleum and Natural Gas Systems | 800 | yes (2024-11-18) | EPA-HQ-OAR-2023-0434-0039, EPA-HQ-OAR-2023-0434-0983, EPA-HQ-OAR-2023-0434-0985, EPA-HQ-OAR-2023-0434-0997, EPA-HQ-OAR-2023-0434-1025 | 3/30 (10%) | 3/30 (10%) | no PDFs measured |
| 5 | EPA-HQ-OPPT-2023-0231 | Reconsideration of the Dust-Lead Hazard Standards and Dust-Lead Post-Abatement Clearance Levels | 394 | yes (2024-11-12) | EPA-HQ-OPPT-2023-0231-0313, EPA-HQ-OPPT-2023-0231-0339, EPA-HQ-OPPT-2023-0231-0794, EPA-HQ-OPPT-2023-0231-0921, EPA-HQ-OPPT-2023-0231-0925 | 5/30 (17%) | 5/30 (17%) | no PDFs measured |
| 6 | EPA-HQ-OAR-2021-0668 | Federal Implementation Plan Addressing Regional Ozone Transport for the 2015 Primary Ozone National Ambient Air Quality Standard | 746 | yes (2024-11-06) | EPA-HQ-OAR-2021-0668-1127, EPA-HQ-OAR-2021-0668-1160 | 12/30 (40%) | 12/30 (40%) | no PDFs measured |
| 7 | EPA-HQ-OAR-2002-0085 | National Emission Standards for Hazardous Air Pollutants for Coke Ovens: Pushing, Quenching, and Battery Stacks | 712 | yes (2024-07-05) | EPA-HQ-OAR-2002-0085-1603 | 27/30 (90%) | 23/30 (77%) | no PDFs measured |
| 8 | EPA-HQ-OAR-2003-0051 | National Emissions Standards for Hazardous Air Pollutants (NESHAP) for Coke Oven Batteries - Residual Risk | 658 | yes (2024-07-05) | EPA-HQ-OAR-2003-0051-1966 | 30/30 (100%) | 28/30 (93%) | no PDFs measured |
| 9 | EPA-HQ-OW-1987-0001 | Drinking Water; National Primary Drinking Water Regulations | 716 | yes (2024-07-03) | EPA-HQ-OW-1987-0001-1464, EPA-HQ-OW-1987-0001-1475, EPA-HQ-OW-1987-0001-1477, EPA-HQ-OW-1987-0001-1485, EPA-HQ-OW-1987-0001-1486, EPA-HQ-OW-1987-0001-1560 | 30/30 (100%) | 1/30 (3%) | no PDFs measured |
| 10 | EPA-HQ-OLEM-2022-0903 | Alabama Coal Combustion Residuals Permit Program | 579 | yes (2024-06-07) | EPA-HQ-OLEM-2022-0903-0099, EPA-HQ-OLEM-2022-0903-0100, EPA-HQ-OLEM-2022-0903-0101, EPA-HQ-OLEM-2022-0903-0102, EPA-HQ-OLEM-2022-0903-0104, EPA-HQ-OLEM-2022-0903-0105, EPA-HQ-OLEM-2022-0903-0106, EPA-HQ-OLEM-2022-0903-0107, EPA-HQ-OLEM-2022-0903-0108, EPA-HQ-OLEM-2022-0903-0109, EPA-HQ-OLEM-2022-0903-0110, EPA-HQ-OLEM-2022-0903-0126, EPA-HQ-OLEM-2022-0903-0129, EPA-HQ-OLEM-2022-0903-0559 | 5/30 (17%) | 5/30 (17%) | no PDFs measured |
| 11 | EPA-HQ-OLEM-2019-0341 | Designation of Perfluoroctanoic Acid (PFOA) and Perfluorooctanesulfonic Acid (PFOS) as CERCLA Hazardous Substances | 606 | yes (2024-05-08) | EPA-HQ-OLEM-2019-0341-0834, EPA-HQ-OLEM-2019-0341-0839, EPA-HQ-OLEM-2019-0341-0841 |  |  |  |
| 12 | EPA-HQ-OPPT-2023-0496 | Procedures for Chemical Risk Evaluation Under the Toxic Substances Control Act (TSCA) | 369 | yes (2024-05-03) | EPA-HQ-OPPT-2023-0496-0431 |  |  |  |
| 13 | EPA-HQ-OAR-2002-0083 | National Emission Standards for Hazardous Air Pollutants: Integrated Iron and Steel Manufacturing Legacy Docket ID #: A-2000-44 | 514 | yes (2024-04-03) | EPA-HQ-OAR-2002-0083-1100, EPA-HQ-OAR-2002-0083-1958, EPA-HQ-OAR-2002-0083-1962, EPA-HQ-OAR-2002-0083-1965, EPA-HQ-OAR-2002-0083-1971, EPA-HQ-OAR-2002-0083-1976, EPA-HQ-OAR-2002-0083-2034 |  |  |  |
| 14 | EPA-HQ-OLEM-2022-0174 | Accidental Release Prevention Requirements: Risk Management Program Under the Clean Air Act; Safer Communities by Chemical Accident Prevention | 383 | yes (2024-03-11) | EPA-HQ-OLEM-2022-0174-0060, EPA-HQ-OLEM-2022-0174-0536, EPA-HQ-OLEM-2022-0174-0572, EPA-HQ-OLEM-2022-0174-0583 |  |  |  |
| 15 | EPA-HQ-OW-2023-0073 | Louisiana Underground Injection Control Program; Class VI Primacy | 731 | yes (2024-01-05) | EPA-HQ-OW-2023-0073-0754 |  |  |  |
| 16 | EPA-HQ-OAR-2022-0389 | Proposed Finding that Lead Emissions from Aircraft That Operate on Leaded Fuel Cause or Contribute to Air Pollution that May Reasonably Be Anticipated to Endanger Public Health and Welfare | 644 | yes (2023-10-20) | EPA-HQ-OAR-2022-0389-0786, EPA-HQ-OAR-2022-0389-0787, EPA-HQ-OAR-2022-0389-0788, EPA-HQ-OAR-2022-0389-0789, EPA-HQ-OAR-2022-0389-0794, EPA-HQ-OAR-2022-0389-0796, EPA-HQ-OAR-2022-0389-0798, EPA-HQ-OAR-2022-0389-0799, EPA-HQ-OAR-2022-0389-0811, EPA-HQ-OAR-2022-0389-0812, EPA-HQ-OAR-2022-0389-0813, EPA-HQ-OAR-2022-0389-0817, EPA-HQ-OAR-2022-0389-0820 |  |  |  |
| 17 | EPA-HQ-OPPT-2020-0549 | Reporting and Recordkeeping for Perfluoroalkyl and Polyfluoroalkyl Substances under Section 8(a)(7) of the Toxic Substances Control Act (TSCA) | 781 | yes (2023-10-11) | EPA-HQ-OPPT-2020-0549-0264, EPA-HQ-OPPT-2020-0549-0267, EPA-HQ-OPPT-2020-0549-0971 |  |  |  |
| 18 | EPA-HQ-OW-2022-0128 | Clean Water Act Section 401 Water Quality Certification Improvement Rule | 301 | yes (2023-09-27) | EPA-HQ-OW-2022-0128-0437 |  |  |  |
| 19 | EPA-HQ-OAR-2020-0044 | Increasing Consistency and Transparency in Considering Benefits and Costs in the Clean Air Act Rulemaking Process | 691 | yes (2023-07-13) | EPA-HQ-OAR-2020-0044-0687, EPA-HQ-OAR-2020-0044-0752 |  |  |  |
| 20 | EPA-HQ-OAR-2021-0427 | Set Rule for the Renewable Fuel Standard Program | 568 | yes (2023-07-12) | EPA-HQ-OAR-2021-0427-0045, EPA-HQ-OAR-2021-0427-1114 |  |  |  |
| 21 | EPA-HQ-OPA-2006-0090 | Revisions to the National Oil and Hazardous Substances Pollution Contingency Plan | 601 | yes (2023-06-12) | EPA-HQ-OPA-2006-0090-0624, EPA-HQ-OPA-2006-0090-0625, EPA-HQ-OPA-2006-0090-0630, EPA-HQ-OPA-2006-0090-0639, EPA-HQ-OPA-2006-0090-0640 |  |  |  |
| 22 | EPA-HQ-OW-2015-0174 | Revision of Certain Federal Water Quality Criteria Applicable to Washington | 495 | yes (2022-11-18) | EPA-HQ-OW-2015-0174-0100, EPA-HQ-OW-2015-0174-0127, EPA-HQ-OW-2015-0174-0354, EPA-HQ-OW-2015-0174-0427, EPA-HQ-OW-2015-0174-1005, EPA-HQ-OW-2015-0174-1112 |  |  |  |
| 23 | EPA-HQ-OAR-1994-0099 | Approval and Promulgation of Federal Implementation Plans; California - Sacramento and Ventura Ozone; South Coast Ozone and Carbon Monoxide; Sacramento Ozone Area Reclassification Legacy Docket ID #: A-94-09 | 770 | yes (2022-04-29) | EPA-HQ-OAR-1994-0099-0242, EPA-HQ-OAR-1994-0099-0246, EPA-HQ-OAR-1994-0099-0267 |  |  |  |
| 24 | EPA-HQ-OAR-2023-0330 | Review of Final Rule Reclassification of Major Sources as Area Sources Under Section 112 of the Clean Air Act | 506 | yes (2024-09-10) | none found by title |  |  |  |
| 25 | EPA-HQ-OAR-1994-0100 | Ozone Transport Commission; Low Emission Vehicle Program for the Northeast Ozone Transport Region Legacy Docket ID #: A-94-11 | 843 | yes (2022-04-28) | none found by title |  |  |  |

## Top candidates

### 1. EPA-HQ-OPPT-2020-0642: Trichloroethylene (TCE); Rulemaking under TSCA Section 6(a)

- Posted comments: 486; documents in docket: 289
- Final rule documents: EPA-HQ-OPPT-2020-0642-0685 (2024-12-17, Final Rule)
- RTC candidates (confirm by reading the document):
  - EPA-HQ-OPPT-2020-0642-0049 (Supporting & Related Material): Trichloroethylene (TCE); Revision to TSCA Risk Determination - Response to Public Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OPPT-2020-0642-0717 (Supporting & Related Material): Methylene Chloride Regulation Under the Toxic Substances Control Act (TSCA); Response to Public Comments. [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OPPT-2020-0642-0726 (Supporting & Related Material): Trichloroethylene (TCE); Regulation Under the Toxic Substances Control Act (TSCA); Response to Public Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
- Comments: 486 IDs listed, 30 sampled, 30 fetched, 0 failed
- With attachments: 9/30 (30%); with download links: 9/30 (30%)
- Attachments: 11 (11 downloadable, 0 restricted); formats: docx 3, jpg 1, pdf 7
- `duplicateComments` summed over the sample: 30
- PDFs: 7 in the sample, 0 over the size cap, 5 selected, 0 measured; not measured: download_failed 5
- Pages with text: 0/0; PDFs with at least 80% text pages: 0/0

### 2. EPA-HQ-OAR-2003-0118: Significant New Alternatives Policy (SNAP) Program for Section 612 of CAA Amendments of 1990 (Protection Stratospheric Ozone)

- Posted comments: 813; documents in docket: 1020
- Final rule documents: EPA-HQ-OAR-2003-0118-1725 (2022-01-20, no subtype); EPA-HQ-OAR-2003-0118-1746 (2023-09-08, no subtype); EPA-HQ-OAR-2003-0118-1771 (2024-12-11, no subtype)
- RTC candidates (confirm by reading the document):
  - EPA-HQ-OAR-2003-0118-0423 (Supporting & Related Material): Supplemental Response to Comments, FRM .4 [A-91-42-IX-B-9] [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
- Comments: 790 IDs listed, 30 sampled, 30 fetched, 0 failed
- With attachments: 30/30 (100%); with download links: 0/30 (0%)
- Attachments: 30 (0 downloadable, 30 restricted); formats: none
- `duplicateComments` summed over the sample: 30
- PDFs: 0 in the sample, 0 over the size cap, 0 selected, 0 measured; not measured: none
- Pages with text: 0/0; PDFs with at least 80% text pages: 0/0

### 3. EPA-R08-OAR-2023-0489: Air Plan Partial Approval and Partial Disapproval; Wyoming; Regional Haze Plan for the Second Implementation Period

- Posted comments: 437; documents in docket: 48
- Final rule documents: EPA-R08-OAR-2023-0489-0468 (2024-12-02, no subtype)
- RTC candidates (confirm by reading the document):
  - EPA-R08-OAR-2023-0489-0469 (Supporting & Related Material): 2017 RHR Response to Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-R08-OAR-2023-0489-0470 (Supporting & Related Material): EPA response to comment period extension and hearing request_WYDEQ [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-R08-OAR-2023-0489-0480 (Supporting & Related Material): Responses to Comments Wyoming Notice of Final Rulemaking [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
- Comments: 437 IDs listed, 30 sampled, 30 fetched, 0 failed
- With attachments: 1/30 (3%); with download links: 1/30 (3%)
- Attachments: 1 (1 downloadable, 0 restricted); formats: pdf 1
- `duplicateComments` summed over the sample: 30
- PDFs: 1 in the sample, 0 over the size cap, 1 selected, 0 measured; not measured: download_failed 1
- Pages with text: 0/0; PDFs with at least 80% text pages: 0/0

### 4. EPA-HQ-OAR-2023-0434: Methane Emissions and Waste Reduction Incentive Program for Petroleum and Natural Gas Systems

- Posted comments: 800; documents in docket: 311
- Final rule documents: EPA-HQ-OAR-2023-0434-0976 (2024-11-18, Final Rule)
- RTC candidates (confirm by reading the document):
  - EPA-HQ-OAR-2023-0434-0039 (Supporting & Related Material): Response to Comments SSC for RIA Under Executive Order 12866 2015 [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OAR-2023-0434-0983 (Supporting & Related Material): Response to Comments Regarding Mandatory Greenhouse Gas Reporting Rule Subpart W – Petroleum and Natural Gas 2010 [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OAR-2023-0434-0985 (Supporting & Related Material): Response to Public Comments on the November 2021 Proposed Rule and the December 2022 Supplemental Proposed Rule [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OAR-2023-0434-0997 (Supporting & Related Material): RTC for 2024 Final Revisions and Confidentiality Determinations for Petroleum and Natural Gas Systems under the GHG Reporting Rule [matched `\bRTC\b`]
  - EPA-HQ-OAR-2023-0434-1025 (Supporting & Related Material): Response to Comments: Social Cost of Carbon for Regulatory Impact Analysis Under Executive Order 12866 [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
- Comments: 779 IDs listed, 30 sampled, 30 fetched, 0 failed
- With attachments: 3/30 (10%); with download links: 3/30 (10%)
- Attachments: 5 (5 downloadable, 0 restricted); formats: docx 1, pdf 5
- `duplicateComments` summed over the sample: 30
- PDFs: 5 in the sample, 0 over the size cap, 5 selected, 0 measured; not measured: download_failed 5
- Pages with text: 0/0; PDFs with at least 80% text pages: 0/0

### 5. EPA-HQ-OPPT-2023-0231: Reconsideration of the Dust-Lead Hazard Standards and Dust-Lead Post-Abatement Clearance Levels

- Posted comments: 394; documents in docket: 548
- Final rule documents: EPA-HQ-OPPT-2023-0231-0796 (2024-11-12, Final Rule)
- RTC candidates (confirm by reading the document):
  - EPA-HQ-OPPT-2023-0231-0313 (Supporting & Related Material): 2020 Review of the Dust-Lead Post-Abatement Clearance Levels: Response to Public Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OPPT-2023-0231-0339 (Supporting & Related Material): 2019 Review of the Dust-lead Hazard Standards and the Definition of Lead-Based Paint: Response to Public Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OPPT-2023-0231-0794 (Supporting & Related Material): Response to Comment Extension Request DLHS-DLCL Rulemaking 9/29/2023 [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OPPT-2023-0231-0921 (Supporting & Related Material): TSCA 403 Final Rule Response to Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OPPT-2023-0231-0925 (Supporting & Related Material): Reconsideration of the Dust-Lead Hazard Standards and Post-Abatement Clearance Levels Response to Public Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
- Comments: 394 IDs listed, 30 sampled, 30 fetched, 0 failed
- With attachments: 5/30 (17%); with download links: 5/30 (17%)
- Attachments: 9 (9 downloadable, 0 restricted); formats: docx 1, jpg 4, pdf 9
- `duplicateComments` summed over the sample: 30
- PDFs: 9 in the sample, 0 over the size cap, 5 selected, 0 measured; not measured: download_failed 5
- Pages with text: 0/0; PDFs with at least 80% text pages: 0/0

### 6. EPA-HQ-OAR-2021-0668: Federal Implementation Plan Addressing Regional Ozone Transport for the 2015 Primary Ozone National Ambient Air Quality Standard

- Posted comments: 746; documents in docket: 515
- Final rule documents: EPA-HQ-OAR-2021-0668-0913 (2022-08-26, Final Rule); EPA-HQ-OAR-2021-0668-0946 (2023-06-05, Final Rule); EPA-HQ-OAR-2021-0668-1176 (2023-07-31, Interim Final Rule); EPA-HQ-OAR-2021-0668-1210 (2023-09-29, Interim Final Rule); EPA-HQ-OAR-2021-0668-1233 (2024-04-04, no subtype); EPA-HQ-OAR-2021-0668-1257 (2024-11-06, Interim Final Rule)
- RTC candidates (confirm by reading the document):
  - EPA-HQ-OAR-2021-0668-1127 (Supporting & Related Material): Response to Public Comments on Proposed Rule [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OAR-2021-0668-1160 (Supporting & Related Material): EO 12866 Changes to RTC, EGU NOx Mitigation Strategies TSD, and Ozone Transport Policy Analysis Final Rule [matched `\bRTC\b`]
- Comments: 737 IDs listed, 30 sampled, 30 fetched, 0 failed
- With attachments: 12/30 (40%); with download links: 12/30 (40%)
- Attachments: 12 (12 downloadable, 0 restricted); formats: pdf 12
- `duplicateComments` summed over the sample: 173
- PDFs: 12 in the sample, 0 over the size cap, 5 selected, 0 measured; not measured: download_failed 5
- Pages with text: 0/0; PDFs with at least 80% text pages: 0/0

### 7. EPA-HQ-OAR-2002-0085: National Emission Standards for Hazardous Air Pollutants for Coke Ovens: Pushing, Quenching, and Battery Stacks

- Posted comments: 712; documents in docket: 960
- Final rule documents: EPA-HQ-OAR-2002-0085-1511 (2024-07-05, Final Rule)
- RTC candidates (confirm by reading the document):
  - EPA-HQ-OAR-2002-0085-1603 (Supporting & Related Material): Summary of Public Comments and Responses for Coke Ovens: Pushing, Quenching, and Battery Stacks Residual Risk and Technology Review, and Coke Oven Batteries Periodic Technology Review [matched `comments?\s+(?:and\|&)\s+responses?`]
- Comments: 702 IDs listed, 30 sampled, 30 fetched, 0 failed
- With attachments: 27/30 (90%); with download links: 23/30 (77%)
- Attachments: 27 (23 downloadable, 4 restricted); formats: pdf 23, txt 20
- `duplicateComments` summed over the sample: 30
- PDFs: 23 in the sample, 0 over the size cap, 5 selected, 0 measured; not measured: download_failed 5
- Pages with text: 0/0; PDFs with at least 80% text pages: 0/0

### 8. EPA-HQ-OAR-2003-0051: National Emissions Standards for Hazardous Air Pollutants (NESHAP) for Coke Oven Batteries - Residual Risk

- Posted comments: 658; documents in docket: 1338
- Final rule documents: EPA-HQ-OAR-2003-0051-1875 (2024-07-05, Final Rule)
- RTC candidates (confirm by reading the document):
  - EPA-HQ-OAR-2003-0051-1966 (Supporting & Related Material): Summary of Public Comments and Responses for Coke Ovens: Pushing, Quenching, and Battery Stacks Residual Risk and Technology Review, and Coke Oven Batteries Periodic Technology Review [matched `comments?\s+(?:and\|&)\s+responses?`]
- Comments: 658 IDs listed, 30 sampled, 30 fetched, 0 failed
- With attachments: 30/30 (100%); with download links: 28/30 (93%)
- Attachments: 30 (28 downloadable, 2 restricted); formats: doc 2, pdf 27, tif 1, txt 24
- `duplicateComments` summed over the sample: 30
- PDFs: 27 in the sample, 0 over the size cap, 5 selected, 0 measured; not measured: download_failed 5
- Pages with text: 0/0; PDFs with at least 80% text pages: 0/0

### 9. EPA-HQ-OW-1987-0001: Drinking Water; National Primary Drinking Water Regulations

- Posted comments: 716; documents in docket: 1799
- Final rule documents: EPA-HQ-OW-1987-0001-0005 (2024-07-03, Final Rule); EPA-HQ-OW-1987-0001-0006 (2024-07-03, Final Rule)
- RTC candidates (confirm by reading the document):
  - EPA-HQ-OW-1987-0001-1464 (Supporting & Related Material): U.S. EPA. 1998k. Cost and Technology Document for Controlling Disinfectants and Disinfection Byproducts. Office of Ground Water and Drinking Water. Washington, DC. 465 pp. + 1 attachment (39 pp.). EPA 815-R-98-014. (Reference also includes Comments and Responses for the Technologies and Costs for Control of Disinfection By-Products). Also available at NTIS PB99 -111486 [D-DBP-FNL-XII-B-101] [matched `comments?\s+(?:and\|&)\s+responses?`]
  - EPA-HQ-OW-1987-0001-1475 (Supporting & Related Material): U.S. EPA. OGWDW. Nov. 1998. U.S. EPA Response to Comment Document: Disinfectant/Disinfection Byproducts Rule. Volumes 1-4. 2,855 pp. [D-DBP-FNL-XII-D-1-VOLUME-1] [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OW-1987-0001-1477 (Supporting & Related Material): U.S. EPA. OGWDW. Nov. 1998. U.S. EPA Response to Comment Document: Disinfectant/Disinfection Byproducts Rule. Volumes 1-4. 2,855 pp.[D-DBP-FNL-XII-D-1-VOLUME-3] [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OW-1987-0001-1485 (Supporting & Related Material): U.S. EPA. OGWDW. Nov. 1998. U.S. EPA Response to Comment Document: Disinfectant/Disinfection Byproducts Rule. Volumes 1-4. 2,855 pp [D-DBP-FNL-XII-D-1-VOLUME-2] [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OW-1987-0001-1486 (Supporting & Related Material): U.S. EPA. OGWDW. Nov. 1998. U.S. EPA Response to Comment Document: Disinfectant/Disinfection Byproducts Rule. Volumes 1-4. 2,855 pp [D-DBP-FNL-XII-D-1-VOLUME-4] [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OW-1987-0001-1560 (Supporting & Related Material): Nov. 10, 1992. Memorandum from Gail Bingham, Resolve, to Jan Auerbach, OGWDW, re: Summary of Public Comments. 6 pp.  [D-DBP-ICR-III-H-1D] [matched `summary\s+of\s+(?:the\s+)?(?:public\s+)?comments?`]
- Comments: 716 IDs listed, 30 sampled, 30 fetched, 0 failed
- With attachments: 30/30 (100%); with download links: 1/30 (3%)
- Attachments: 30 (1 downloadable, 29 restricted); formats: pdf 1
- `duplicateComments` summed over the sample: 30
- PDFs: 1 in the sample, 0 over the size cap, 1 selected, 0 measured; not measured: download_failed 1
- Pages with text: 0/0; PDFs with at least 80% text pages: 0/0

### 10. EPA-HQ-OLEM-2022-0903: Alabama Coal Combustion Residuals Permit Program

- Posted comments: 579; documents in docket: 165
- Final rule documents: EPA-HQ-OLEM-2022-0903-0554 (2024-06-07, no subtype)
- RTC candidates (confirm by reading the document):
  - EPA-HQ-OLEM-2022-0903-0099 (Supporting & Related Material): 394 65-06 129 8-30-2021 CORS DMJ Plant Lowman Response to Comments Mailing List.pdf [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OLEM-2022-0903-0100 (Supporting & Related Material): 07-01-2021 547 49-35 097 CORS DMJ Plant Barry Response to Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OLEM-2022-0903-0101 (Supporting & Related Material): 12-18-2020 593 28-09 055 CORS DMJ Plant Gadsden Response to Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OLEM-2022-0903-0102 (Supporting & Related Material): 599 32-03 063 12-18-2020 CORS DMJ Plant Greene County Response to Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OLEM-2022-0903-0104 (Supporting & Related Material): 394 65-06 129 08-15-2018 CORS PJL 00394 AO Response to Public Comments AO 18-099-GW [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OLEM-2022-0903-0105 (Supporting & Related Material): 598 64-12 127 02-28-2022 Gorgas CORS DMJ Response to Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OLEM-2022-0903-0106 (Supporting & Related Material): 616 37-51 073 12-18-2020 CORS DMJ Plant Miller Response to Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OLEM-2022-0903-0107 (Supporting & Related Material): 590 59-16 117 08-15-2018 CORS PJL 00590 AO Response to Public Comments AO 18-095-GW [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OLEM-2022-0903-0108 (Supporting & Related Material): 394 65-06 129 8-30-2021 CORS DMJ Plant Lowman Response to Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OLEM-2022-0903-0109 (Supporting & Related Material): 10-25-2022 12079 17-11 033 Colbert PERM MCM Response to Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OLEM-2022-0903-0110 (Supporting & Related Material): 590 59-16 117 05-27-2021 CORS DMJ Plant Gaston Response to Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OLEM-2022-0903-0126 (Supporting & Related Material): 616 37-51 073 08-15-2018 CORS PJL Plant Miller AO Response to Public Comments AO 18-098-GW [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OLEM-2022-0903-0129 (Supporting & Related Material): Denial of Alternative Closure Deadline for General James M Gavin Plant Cheshire Ohio Response to Comments [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
  - EPA-HQ-OLEM-2022-0903-0559 (Supporting & Related Material): Response to Comments, Alabama CCR Permit Program Final Denial [matched `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`]
- Comments: 563 IDs listed, 30 sampled, 30 fetched, 0 failed
- With attachments: 5/30 (17%); with download links: 5/30 (17%)
- Attachments: 26 (25 downloadable, 1 restricted); formats: pdf 25
- `duplicateComments` summed over the sample: 30
- PDFs: 25 in the sample, 0 over the size cap, 5 selected, 0 measured; not measured: download_failed 5
- Pages with text: 0/0; PDFs with at least 80% text pages: 0/0

## Caveats

- Comment counts are **posted** comments (`meta.totalElements`), before campaign collapse. They are not DS-01's unique submissions, which need the full comment set (spec 004).
- EPA sometimes posts one representative of a mass campaign, so comments received can be higher than comments posted. `duplicateComments` summed over the sample is a sample figure, not a count of unique submissions.
- RTC candidates are matched by document title for a person to confirm. "None found by title" does not mean there is no response: it may sit in the final rule's preamble.
- Every candidate has a final rule by construction: discovery starts from EPA `Rule` documents posted in the date range, so the date range is the final rule's posted date.
- Title and subtype exclusions can hide a relevant docket. The patterns and how many dockets each excluded are listed above.
- Attachment and text-layer figures come from a small seeded sample per docket and are indicative only. A page counts as text when it has at least the threshold of non-whitespace characters (an assumption).

## Patterns

- Title exclusions: `Air Plan Approval`, `Approval and Promulgation of`, `Pesticide Tolerances?`
- Subtype exclusions: `Correction`, `Withdrawal`
- RTC title patterns (case-insensitive): `responses?\s+to\s+(?:the\s+)?(?:public\s+)?comments?`, `comments?\s+(?:and|&)\s+responses?`, `comment\s+responses?`, `summary\s+of\s+(?:the\s+)?(?:public\s+)?comments?`, `\bRTC\b`
