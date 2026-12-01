# Docket shortlist: shortlist-20261201T153111Z

- **Run date (UTC):** 2026-12-01T15:31:11+00:00
- **Tool:** evidence-mapper shortlist 0.1.0, commit `9653838229d9b58dcc06e95e01f7eeb08e52d740`
- **Stopped early:** request budget spent. Rerun the same command to continue from the cache; finished requests are not repeated.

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

- API requests: **800 of 800** budget (0 served from the cache)
- Attachment downloads: 0
- Retries: 0; rate-limit waits: 0; `X-Ratelimit-Remaining` at the end: 377
- HTTP status counts: 200: 800
- Stopped early: **yes** (request budget spent)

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
| Not yet counted | 146 |
| Outside the comment range | 769 |
| In range, documents not yet listed | 25 |
| In range, documents listed (not sampled) | 0 |
| In range, sampled | 0 |
| Failed (see `error` in shortlist.jsonl) | 0 |

## Ranked dockets

Ranking: dockets with an RTC candidate first, then the most recent final rule, then docket ID. Sample columns are filled for the top N only.

No docket completed phase 3 in the comment range.

## Incomplete or failed dockets

171 dockets are incomplete; each row in shortlist.jsonl has `phase_completed` and `error`.

- after phase counted: 25
- after phase discovered: 146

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
