# Regulatory Evidence Mapper — Decision Register

Nov 24, 2026 · @Tony

> **Repository note (2026-11-24):** Moved from the repository root to `docs/decision-register.md`. The baseline spec referred to below is in the repo at [`specs/Regulatory_Evidence_Mapper_SiLab_Spec.md`](../specs/Regulatory_Evidence_Mapper_SiLab_Spec.md). A **Captured in** column now shows where each entry is recorded: ADRs in [`decisions/`](decisions/), `CLAUDE.md`, `architecture.md`, or spec 001. ADRs for Decided entries are *Accepted*; ADRs for Recommended entries are *Proposed* and become Accepted when the entry is marked Decided. Update both together. "Register (evaluation method)" entries will move into the annotation rubric and experiment design (tasks 8–9) when those are written. Section references such as "spec §4.6" point to the SiLab spec.

## How to use this register

This register lists the decisions that must be settled before Claude Code writes pipeline code for the feasibility spike. The spec (Regulatory\_Evidence\_Mapper\_SiLab\_Spec.md, dated 24 Nov 2026) remains the baseline. Nothing here redefines claim or recommendation semantics (spec §4.4) or the evidence-status taxonomy (spec §4.6), as spec §10 requires; where a decision amends the spec, the affected section is named.

Each entry has an ID, the options considered, a recommendation and a status:

- **Decided**: confirmed by the project lead.
- **Recommended**: Claude's proposal, awaiting confirmation.
- **Open**: needs information or discussion before a recommendation is possible.
- **Blocked**: waiting on an external dependency.

Claude Code should treat only Decided entries as binding. Recommended entries become binding once the lead marks them Decided.

## Decisions already made

Six decisions are settled; D-05 (Bedrock access) was settled on 2026-12-02.

| ID | Decision | Rationale | Spec impact | Status | Captured in |
| --- | --- | --- | --- | --- | --- |
| D-01 | Inference uses open-weight models: developed on AWS Bedrock, and runnable on local hardware without code changes. | The app may need to be hosted locally if implemented. | §4.8, §7.6, §9.7: “approved Bedrock model” becomes “open-weight model available on Bedrock and locally hostable.” Embeddings follow the same rule (MI-03). | Decided | ADR 0003; CLAUDE.md; architecture.md |
| D-02 | Text-extractable PDF attachments are in scope for the spike sample. Scanned PDFs needing OCR stay out. | Substantive EPA comments often sit in attachments; a text-field-only sample would be skewed toward short or form comments. | §7.4.2 amended; §3.2 OCR exclusion unchanged. | Decided | Register → fetch-and-freeze spec (future) |
| D-03 | Target narrower EPA actions in the 300–1,000 comment range rather than major rules. | Major rules draw tens of thousands of mostly campaign comments. | §1, §7.4.1, §9.1. A DOT docket stays the backup option. **Amended 2026-12-01 (ADR 0015):** applies to the larger docket after the spike; the spike itself uses EPA-HQ-OW-2017-0010 (139 posted comments). **Amendment withdrawn 2026-12-01 (ADR 0016):** the spike docket EPA-HQ-OW-2023-0222 has 443 posted comments, so the range applies to the spike again. | Decided | Register → spec 003 (docket shortlist); ADR 0015; ADR 0016; project description |
| D-04 | Work split: Claude (chat) produces design artifacts and analyzes results; Claude Code builds the repo, acquires data and runs models. | The chat sandbox cannot reach api.regulations.gov or Bedrock. | None. | Decided | CLAUDE.md (spike guardrails) |
| D-05 | Bedrock account access for development. | Access request pending. | Gates any Bedrock run; see MI-04 for interim work. **Granted (2026-12-02):** the lead confirmed access; AWS profile `silab`, region us-east-1. A read-only `aws bedrock list-foundation-models` lists on-demand open-weight families including gpt-oss (20B, 120B), Llama 3 (8B, 70B), Qwen3 (32B, Next 80B), Mistral, Gemma 3 and others. A first model invocation has not been run yet. | Decided | architecture.md |
| D-06 | Dockets are ingested through source adapters: local import of manually downloaded files first, the Regulations.gov API as one source among several, agency ETL or data-lake feeds after the gate. One shared freeze step; downstream stages read only frozen data. (Decided 2026-12-01.) | An agency deployment would likely receive comments through its own feeds, not the public API; the lead can download spike dockets directly. | None to semantics. §7.4's fetch step may use a manual download; DS-01 still governs docket choice. | Decided | ADR 0014; architecture.md |

## Data acquisition and sampling

The biggest data risk is choosing a docket whose substantive comments turn out to be scanned, campaign-dominated or missing a response-to-comments document. DS-01 should be settled from an API query, not from memory.

| ID | Question | Options | Recommendation | Status | Captured in |
| --- | --- | --- | --- | --- | --- |
| DS-01 | Which docket criteria? | Total comment count vs. unique substantive submissions; with or without a response-to-comments (RTC) document. | Completed EPA action with a final rule and an RTC document; 300–1,000 *unique* submissions after campaign collapse; ≥80% of substantive attachments text-extractable; posted on Regulations.gov v4-era metadata. Select a primary and a backup from an API shortlist. **Decided 2026-12-01 (ADR 0015):** the spike uses EPA-HQ-OW-2017-0010 (Missouri lakes nutrient criteria; freeze `.v1`), departing from these criteria: no final rule, no RTC document, 139 posted comments. The criteria apply to the larger docket after the spike. Backup: none downloaded; fallback is a shortlist docket meeting DS-01 (strongest measured: EPA-HQ-OPPT-2020-0642). **Revised 2026-12-01 (ADR 0016, supersedes ADR 0015):** the spike uses EPA-HQ-OW-2023-0222 (Delaware River aquatic life WQS). It meets the criteria: final rule -0728 (2025-09-29), RTC -0839, 443 posted comments; about 45 attachments estimated from a 30-comment sample (assumption). The Missouri freeze stays for development only. Backup unchanged. | Decided | ADR 0016 (supersedes ADR 0015); spec 003 (shortlist evidence) |
| DS-02 | How are campaign and near-duplicate comments handled? | (a) Exclude; (b) collapse to one representative with a member count; (c) process all. | (b): detect with shingle/MinHash similarity before extraction, process one representative, keep every member ID so the spec §4.3 invariant holds. Cluster sizes are never shown as votes. *Spike docket (spec 004):* 139 posted comments, two marked "Mass Mail Campaign" standing for 57 and 1,101 submissions; 103 distinct bodies among 139. | Decided | ADR 0008; decided 2026-12-01 (experiment design v0.1 §10) |
| DS-03 | What is the annotation unit for long attachments? | Whole comment regardless of length; page cap; pre-selected sections. | Whole comments up to \~15 pages. For longer ones, pre-register the annotated sections before annotation and exclude unannotated text from recall denominators. | Decided | Register (evaluation method); decided 2026-12-01 (experiment design v0.1 §10) |
| DS-04 | How is PDF text extracted and located? | pdfplumber, PyMuPDF, pdftotext. | PyMuPDF for extraction; detect pages with no text layer and exclude them. Locator = document ID + page + character offset in that page's normalized text. Record extractor name and version. **License note (spec 003):** PyMuPDF is AGPL-3.0 or commercial. That's fine for the internal spike; if it is kept in a hosted app after the gate, decide between publishing the source, a commercial license, or switching to pdfplumber or pypdfium2. Pinned `>=1.26,<2` (1.28.2 has no dependencies). | Recommended | ADR 0007 |
| DS-05 | When is data fetched? | Fetch live during experiments; fetch once and freeze. | Fetch once, store raw API JSON and files with SHA-256 hashes, and never re-fetch during the spike. The manifest lists IDs, hashes, selection reasons and exclusions. | Recommended | ADR 0007; CLAUDE.md |
| DS-06 | How is the API accessed? | Personal api.data.gov key; organizational key. | Organizational key stored as a secret. Client throttles to the published limits (verify current limits in the GSA docs) and resumes from cache. | Recommended | Spec 001 (key from environment); spec 003 (docket shortlist) |
| DS-07 | Can attachments be stored and shown? | Internal copies only; link-out only. | Keep copies internal for analysis; demos show short excerpts with links to Regulations.gov. Some attachments are third-party copyrighted reports, so confirm with your organization. **Decided 2026-12-01:** internal copies are kept in the gitignored `data/raw/`, never committed; the organizational copyright check is still to be done before any demo shows excerpts. | Decided | ADR 0014; ADR 0007; data/README.md |

## Annotation and measurement definitions

Several spec metrics cannot be computed until these definitions exist; AM-04 and AM-05 matter most, because without them the retrieval and conflict gates are unmeasurable.

| ID | Question | Options | Recommendation | Status | Captured in |
| --- | --- | --- | --- | --- | --- |
| AM-01 | What is one occurrence (atomicity)? | Sentence-level; proposition-level; clause-level. | One independently assessable assertion or requested action. Split conjunctions only when each part can be true/false (or adopted/rejected) on its own; qualifiers, conditions and exceptions stay attached. Worked examples go in the rubric. | Decided | Register (evaluation method); decided 2026-12-01 (experiment design v0.1 §10) |
| AM-02 | When does a predicted occurrence match a gold one? | Exact span; span overlap; semantic judgment. | Two steps: candidate match by token overlap (Jaccard ≥0.5 or containment), then one-to-one assignment, with an annotator confirming semantic equivalence on a sample. Merged and split predictions are counted as their own error types. | Decided | Register (evaluation method); decided 2026-12-01 (experiment design v0.1 §10) |
| AM-03 | How is annotator agreement measured? | Raw agreement; Cohen's κ; span F1. | Span-level F1 between annotators for extraction; Cohen's κ for pair labels. If pair κ < 0.6 on the pilot, revise the rubric before scaling up. **Pilot annotators (2026-12-04, lead):** for the task 10 pilot only, the annotators are two Claude agents on different models, and Claude Code adjudicates (ADR 0018). Their agreement shows how consistently Claude applies the rubric, not how people would, and never counts toward the gate. **Spike (2026-12-08, lead):** agreement between people isn't measured in the spike; the Claude pilot is the check before scaling, and rubric v1 is frozen on it (ADR 0019). **Holdout (2026-12-08, lead):** the lead annotates it alone as time allows, so no holdout κ sample is drawn (ADR 0019). **Dev clusters (2026-12-08, lead):** the 30 marked dev clusters are annotated by Claude as in the pilot; their agreement measures Claude's consistency and never counts toward the gate (ADR 0020). | Decided | Register (evaluation method); decided 2026-12-01 (experiment design v0.1 §10); ADR 0018 (pilot annotators); ADR 0019 (no human agreement in the spike); ADR 0020 (dev annotators) |
| AM-04 | How is the gold set of related pairs built for Recall@K? | Exhaustive labeling (infeasible); pooling. | TREC-style pooling: union of top-K candidates from variants A, B and C, plus all same-issue pairs in a random sample, plus constructed hard negatives, plus pairs annotators flag while reading. Report as *pooled recall* and say so. **Dev pass 3 cap (2026-12-08, lead):** a dev set whose full pairing is too large to label is sampled with a recorded cap and strata (spec 006 FR-7 amendment, ADR 0021); the holdout pool here is unchanged. | Decided | Register (evaluation method); decided 2026-12-01 (experiment design v0.1 §10); ADR 0021 (dev pass 3 cap) |
| AM-05 | What sample size makes a gate rate count? | Report any rate; require minimum denominators. | A rate counts toward the gate only with ≥30 genuine conflicts, ≥100 gold occurrences and ≥50 equivalent pairs in the holdout; otherwise it is labeled directional. Report numerator/denominator and Wilson 95% intervals. **Extended 2026-12-02 by AM-11:** the verdict uses a dependence-adjusted Wilson interval, and each minimum also needs a distinct-unit floor. | Decided | Register (evaluation method); decided 2026-12-01 (experiment design v0.1 §10); extended by AM-11 (experiment design v0.2 §6.3, §8) |
| AM-06 | How is the holdout split? | Random by pair; by comment; by near-duplicate cluster. | Split by comment, keeping each near-duplicate cluster on one side, so no text leaks between prompt development and evaluation. Lock the holdout (hashes in the manifest) before any prompt work; aim for ≥50% of annotated comments in it. | Decided | Register (evaluation method); CLAUDE.md (holdout rule); decided 2026-12-01 (experiment design v0.1 §10) |
| AM-07 | How is canonicalization scored? | Pairwise P/R; B-cubed; cluster inspection. | Pairwise precision/recall over occurrence pairs. False-merge rate = merged pairs annotated non-equivalent ÷ all merged pairs. Plus manual inspection of the 20 largest clusters. | Decided | Register (evaluation method); decided 2026-12-01 (experiment design v0.1 §10) |
| AM-08 | How is evidence attribution scored? | Status accuracy only; link-level scoring. | Link-level precision/recall on (occurrence, evidence source) pairs; accuracy on the four-way evidence status; accuracy on the explicit-vs-inferred flag. | Decided | Register (evaluation method); decided 2026-12-01 (experiment design v0.1 §10) |
| AM-09 | How are quoted spans verified? | Exact match; fuzzy match. | Exact match against frozen normalized text (Unicode NFC, collapsed whitespace, PDF de-hyphenation, all documented). Fuzzy fallback is allowed but flagged in output, never silent. | Decided | Register (evaluation method); ADR 0011; decided 2026-12-01 (experiment design v0.1 §10) |
| AM-10 | Which annotation tool? | Spreadsheet; Label Studio; doccano; custom. | Label Studio: open source, self-hostable, supports spans and relations. Confirm it is permitted on your network. | Decided | ADR 0017; spec 006; decided 2026-12-03 (local instance per annotator, file exchange, analytics off) |
| AM-11 | How are intervals and verdicts made honest when items aren't independent, and how is observed acceptance kept apart from statistical confidence? | (a) Plain Wilson only; (b) cluster bootstrap only; (c) Wilson at a design-effect-adjusted effective size, with a cluster bootstrap as a check. Verdict on the point estimate (observed) or on the lower bound (confirmed). | (c). Occurrences cluster within comments, pairs share endpoints and merged pairs come in blocks, so plain Wilson is too narrow. A percentile bootstrap collapses to [1, 1] with no errors and covers poorly near 1, so it is a check and never decides. DEFF is estimated from a cluster- or dyadic-robust variance, floored at 1; with no errors, n_eff = the number of distinct comments. Report count, observed and statistical readings separately; the gate decides on observed acceptance, and every MEETS states whether it is *confirmed* or only *compatible* (confirming 98% or 99% is out of reach at spike scale). Add distinct-unit floors to the AM-05 minimums, and report concentration (largest single-comment share of errors, leave-one-out range). | Decided | Experiment design v0.2 §6.3, §8.1, §8.2, §9; decided 2026-12-02 (§10 item 8) |

## Taxonomy and schema reconciliation

The spike labels pairs with the six-label taxonomy in §7.5, while the app model in §4.5 has about 20 relationship types. The spike stays on the six labels; the mapping below shows how each §4.5 type is recovered later through a label plus attributes.

| ID | Question | Options | Recommendation | Status | Captured in |
| --- | --- | --- | --- | --- | --- |
| TX-01 | How do §4.5 types map to §7.5 labels? | Expand the spike taxonomy; map via attributes. | Map via a `proposition_kind` field and a `subtype` attribute (table below). The spike taxonomy stays at six labels. | Decided | ADR 0010; decided 2026-12-01 (experiment design v0.1 §10) |
| TX-02 | Is claim → recommendation `JUSTIFIED_BY` evaluated in the spike? | Defer; within-comment only; full cross-comment. | Within-comment only: captured at extraction time when the commenter states the premise. Cross-comment justification is deferred until after the gate. | Decided | ADR 0010; decided 2026-12-01 (experiment design v0.1 §10) |
| TX-03 | Which evidence relationships are evaluated in the spike? | All; status + within-comment links; status only. | Evidence status plus the within-comment `CITED_AS_SUPPORT_FOR` link. Finding-to-finding comparisons (`POTENTIALLY_INCONSISTENT_WITH`) are deferred. | Decided | ADR 0010; decided 2026-12-01 (experiment design v0.1 §10) |
| TX-04 | Which scope fields are fixed? | Free-form; fixed list. | Fixed list: population/facility type, timeframe, geography, unit or measurement basis, condition/exception, modality (must/can/should/will). Each field carries explicit, inferred or unknown. | Decided | Register (evaluation method); decided 2026-12-01 (experiment design v0.1 §10) |
| TX-05 | Where does the issue taxonomy come from? | RTC headings; bottom-up from data; hybrid. | Hybrid: seed from the proposed rule's preamble sections, refine on the development set, freeze before holdout evaluation, always allow `UNMAPPED`. **Frozen 2026-12-08:** issue list v1 (`data/manifests/issues/issues.v1.json`), with rubric v1 (ADR 0019). | Decided | Register (evaluation method); decided 2026-12-01 (experiment design v0.1 §10); ADR 0019 (frozen) |
| TX-06 | What is the schema source of truth? | JSON Schema by hand; Pydantic models. | Pydantic models, exported to versioned JSON Schema. Occurrence IDs are deterministic hashes of source ID + span offsets so reruns are comparable. | Decided | ADR 0009; decided 2026-12-01 (experiment design v0.1 §10) |
| TX-07 | Are spike pair labels directional? | Directional; symmetric. | Symmetric for the spike. Directional types (`REFINES`, `JUSTIFIED_BY`) come after the gate. | Decided | ADR 0010; decided 2026-12-01 (experiment design v0.1 §10) |

### TX-01 mapping

| §4.5 type | Proposition kind | §7.5 spike label | Subtype attribute |
| --- | --- | --- | --- |
| `EQUIVALENT_TO` | claim or recommendation | `EQUIVALENT` | — |
| `CONTRADICTS` | claim | `DIRECT_CONFLICT` | — |
| `QUALIFIES` (disagreement over a sub-scope) | claim | `PARTIAL_OR_QUALIFIED_CONFLICT` | `qualifies` |
| `QUALIFIES` (narrows without disagreeing) | claim | `RELATED_COMPATIBLE` | `qualifies` |
| `RELATED_TO` | claim | `RELATED_COMPATIBLE` | — |
| `CONFLICTS_WITH` | recommendation | `DIRECT_CONFLICT` | — |
| `PARTIALLY_CONFLICTS_WITH` | recommendation | `PARTIAL_OR_QUALIFIED_CONFLICT` | — |
| `ALTERNATIVE_TO` (cannot be adopted together) | recommendation | `DIRECT_CONFLICT` | `alternative` |
| `ALTERNATIVE_TO` (can be adopted together) | recommendation | `RELATED_COMPATIBLE` | `alternative` |
| `REFINES` | recommendation | `RELATED_COMPATIBLE` | `refines` |

The two split rows (`QUALIFIES`, `ALTERNATIVE_TO`) are where annotators are most likely to disagree; the rubric needs paired examples for each.

## Model, hosting and infrastructure

D-01 means every model in the pipeline, including embeddings, must be open-weight and runnable outside AWS. The local hardware envelope (MI-05) is the main unknown, because it caps the model sizes worth testing.

| ID | Question | Options | Recommendation | Status | Captured in |
| --- | --- | --- | --- | --- | --- |
| MI-01 | Which open-weight models are candidates? | Bedrock's catalog of open-weight families (e.g., Llama, Mistral, Qwen, gpt-oss; availability varies by region and changes). | Shortlist 2–3 models of different sizes once access is granted; select on the development set only. Prefer permissive licenses (e.g., Apache 2.0); check custom licenses such as Llama's for government-use and redistribution terms. | Open | Register (Open; unblocked 2026-12-02 by D-05) |
| MI-02 | How is structured output enforced? | Native JSON/tool mode; validation + bounded retry; constrained decoding. | Validation against the Pydantic schema with bounded retry on Bedrock; constrained decoding (e.g., vLLM guided JSON) when local. Schema-validity rate is logged per runtime. | Recommended | ADR 0005 |
| MI-03 | Which embedding model? | Bedrock-hosted embeddings (some are proprietary); self-hosted open model. | Self-hosted open embedding model from the start (sentence-transformers class). It runs on CPU, avoids a proprietary dependency and works before Bedrock access arrives. | Recommended | ADR 0004 |
| MI-04 | What can run before Bedrock access? | Wait; run the same open weights locally (Ollama/vLLM); use another host. | Provider-agnostic client interface now; develop against a small open-weight model locally. Results from interim runs are development only and never count toward the gate. **Moot (2026-12-02):** Bedrock access arrived before any interim development, so development runs on Bedrock; local runs remain for the MI-06 parity test (MI-05). The interim-results rule still applies to any local or Claude runs. | Decided | Register (Open); ADR 0005 (interface); CLAUDE.md (interim results rule) |
| MI-05 | What hardware will a local deployment have? | CPU-only server; single GPU (24–48 GB); multi-GPU. | Needed from the lead: it bounds feasible model size and the cost-per-1,000-comments projection. | Open | Register (Open) |
| MI-06 | Will Bedrock and local runs behave the same? | Assume parity; test parity. | Test it: same weights and precision, one parity run on a holdout slice before the gate. Quantized local models are evaluated as separate variants. | Decided | Register (evaluation method); decided 2026-12-01 (experiment design v0.1 §10) |
| MI-07 | How is run-to-run stability handled? | Single run; repeated runs. | Temperature 0, fixed seeds where supported, three repeat runs on the holdout; report cluster and pair-label agreement across runs. | Decided | Register (evaluation method); decided 2026-12-01 (experiment design v0.1 §10) |
| MI-08 | Repo and tooling baseline? | Notebooks; CLI package; DVC. | Python 3.11+ CLI package with uv, pytest and JSONL artifacts; a hashed manifest in git instead of DVC for the spike. A `CLAUDE.md` file holds the guardrails Claude Code must follow. | Recommended | ADR 0006; spec 001 |

## Security, privacy and data handling

Comments are public record but still contain names, addresses and occasionally health details, and any submission can contain text written to manipulate a model. These rules apply from the first line of code.

| ID | Question | Options | Recommendation | Status | Captured in |
| --- | --- | --- | --- | --- | --- |
| SP-01 | What goes into logs? | Full prompts and outputs; IDs and hashes. | Logs hold IDs, hashes, token counts, timings and errors. Full text lives only in the frozen dataset store and output JSONL, both access-controlled. | Recommended | ADR 0011; CLAUDE.md |
| SP-02 | How is prompt injection contained? | Instructions only; structural controls. | Source text inside clearly delimited data blocks; the model has no tools in the pipeline; every output is schema-validated and every quoted span verified against source (AM-09). Include a few injected test passages in the challenge set. | Recommended | ADR 0011; CLAUDE.md |
| SP-03 | Where may comment data be sent during interim development? | Local only; third-party hosted APIs. | Local only, unless your organization approves a specific host. The data is public, but the policy question is yours to settle. **Decided 2026-11-24:** because this is a pilot, Claude may be used as needed, in addition to local runtimes and Bedrock; other hosted APIs need approval. | Decided | ADR 0012; CLAUDE.md |
| SP-04 | How are credentials handled? | Env files; secrets manager. | api.data.gov key and AWS credentials from environment or a secrets manager, never committed. `CLAUDE.md` tells Claude Code not to read or print secret files. | Recommended | ADR 0011; CLAUDE.md |

## Manual pilot: extraction, matching and canonical claims

Before building the spike pipeline, run a small manual pilot (8–12 comments, about 2–3 days) to see whether LLMs can extract claims, match equivalent claims across comments and write faithful canonical claims. Results are directional: they shape rubric v0 and prompt v0 and never count toward the gate.

| ID | Question | Options | Recommendation | Status | Captured in |
| --- | --- | --- | --- | --- | --- |
| MP-01 | Which model(s)? | Claude in chat; a local open-weight model; both. | Both, with identical prompts. Claude shows whether the task is well defined at all; the open-weight model shows the gap to what D-01 allows. Claude's results never stand in for open-weight performance. | Recommended | Register (manual pilot) |
| MP-02 | Which comments? | Random; targeted. | 8–12 comments on one or two issues, chosen so matches exist: a near-duplicate pair, a qualified variant (all vs. small facilities), a claim restated in different words, an apparent but not real conflict. Take them from the backup docket, or mark them dev-only so they never enter the holdout (AM-06). | Recommended | Register (manual pilot) |
| MP-03 | Is there a human reference? | LLM output reviewed only; independent human extraction. | One team member extracts claims from 4–5 of the comments before seeing any LLM output, so missed claims can be found, not just wrong ones. | Recommended | Register (manual pilot) |
| MP-04 | How are prompts structured? | One prompt for everything; one prompt per step. | One prompt per step, mirroring the spike modules: extract → match → canonicalize. Save prompt text and JSON outputs; run every step twice to see stability. | Recommended | Register (manual pilot) |
| MP-05 | How is matching asked? | Cluster the full claim list at once; pairwise judgments. | Try both on the same claims. Whole-list clustering works at pilot scale but not docket scale; pairwise judgment with the six §7.5 labels is what the spike would use. Compare false merges. | Recommended | Register (manual pilot) |
| MP-06 | How is output scored? | Impressionistic review; error tally. | A reviewer fills the scoring sheet below; report counts with denominators, not percentages dressed as gate metrics. | Recommended | Register (manual pilot) |
| MP-07 | What does the pilot decide? | — | (a) Rubric changes, especially atomicity and qualifiers; (b) pairwise vs. cluster matching for variant C; (c) whether canonical claims are generated or chosen from member occurrences (spec §9.3); (d) whether the open-weight gap forces a rethink of model size (MI-05). | Recommended | Register (manual pilot) |

### Pilot steps

1. Pick and freeze the comments; save text with hashes.
2. Human reference extraction for 4–5 comments, done blind.
3. Extraction prompt, per comment: JSON list of verbatim span, normalized statement, kind (claim or recommendation), scope fields marked explicit, inferred or unknown.
4. Span check: confirm every verbatim span appears in the source text.
5. Matching: pool all extracted claims; group equivalents; mark qualified variants as related, not equivalent.
6. Canonicalization: for each group, write a canonical statement with scope, and note qualifiers that differ across members.
7. Repeat steps 3–6 once, then score both runs.

### Scoring sheet

| Step | Error type | Definition |
| --- | --- | --- |
| Extraction | Missed | In the human reference, absent from output |
| Extraction | Invented | Output with no supporting source text |
| Extraction | Split / merged | One assertion split in two, or two assertions merged |
| Extraction | Bad span | Verbatim span not found, or points to the wrong passage |
| Extraction | Wrong kind | Claim labeled recommendation, or the reverse |
| Matching | False merge | Grouped as equivalent but differ in scope, number, unit, timeframe or condition |
| Matching | Missed match | Equivalent occurrences left in separate groups |
| Canonical | Dropped qualifier | Canonical statement loses a condition every member states |
| Canonical | Overreach | Canonical statement asserts more than any member |
| Stability | Changed output | Run 2 differs from run 1 in claims or groups |

## Pre-development work

Bedrock access arrived on 2026-12-02 (D-05), so model selection and gate-counting runs are no longer blocked. Development of the pipeline itself starts once items 1–6 are done.

**Project lead**

- [ ] 1\. Mark each Recommended entry Decided, or comment with changes. *(2026-12-01: the entries the rubric and experiment design depend on are Decided: DS-02, DS-03, AM-01 to AM-09, TX-01 to TX-07, MI-06, MI-07; ADR 0008 and ADR 0010 Accepted. Others remain.)*
- [ ] 2\. Answer the Open entries: ~~DS-01~~ (decided 2026-12-01, ADR 0015; revised ADR 0016), ~~DS-07~~ (decided 2026-12-01, ADR 0014), ~~AM-10~~ (decided 2026-12-03, ADR 0017), ~~MI-04~~ (moot 2026-12-02, D-05), MI-05, MI-01 (unblocked), ~~SP-03~~ (decided 2026-11-24, ADR 0012).
- [ ] 3\. Obtain an organizational api.data.gov key; ~~chase Bedrock access and ask which open-weight models are enabled in your region~~ *(Bedrock granted 2026-12-02, D-05)*.
- [ ] 4\. Confirm the second annotator and their available days.

**Claude Code**

- [x] 5\. Repo skeleton, `CLAUDE.md` guardrails and a read-only Regulations.gov script that lists candidate EPA dockets with comment counts, attachment types and RTC availability. *(Done 2026-12-01: spec 003, `evidence-mapper shortlist`; results in `data/manifests/shortlist/shortlist-20261201T172451Z/summary.md`. Ready for task 7.)*
- [x] 6\. Import-and-freeze for the chosen docket (spec 004): local import of a manual download first, through a source adapter (ADR 0014); files as received, text extraction, hashes, manifest. *(Done 2026-12-01: freeze `EPA-HQ-OW-2017-0010.v1`, complete; `data/manifests/freezes/`.)*

**Claude (chat)**

- [x] 7\. ~~Review the docket shortlist and recommend a primary and a backup.~~ *(Superseded 2026-12-01: the lead chose the spike docket directly, ADR 0015, then EPA-HQ-OW-2023-0222, ADR 0016. The shortlist review applies to the larger docket after the spike.)*
- [x] 8\. Annotation rubric v0 with worked examples, including the TX-01 split cases. *(Done 2026-12-01: `docs/annotation-rubric.md`, v0.1 retargeted to EPA-HQ-OW-2023-0222.)*
- [x] 9\. Experiment design: variants A/B/C, pooling procedure, metric formulas, gate thresholds with minimum counts. *(Done 2026-12-01: `docs/experiment-design.md`, v0.1. Amended 2026-12-02 to v0.2: dependence-adjusted intervals and separate observed and statistical readings, AM-11.)*

**Manual pilot (before task 10)**

- [ ] 9a. Run the manual pilot: Claude drafts prompts v0 and runs the Claude pass in chat; a team member runs the same prompts on a local open-weight model and does the blind reference extraction. Findings feed tasks 8 and 9.

**Both annotators**

- [x] 10\. ~~Pilot the rubric on 5 comments, measure agreement (AM-03), revise, then lock the holdout before any prompt work.~~ *(Reordered 2026-12-01, experiment design §3.1):* Claude Code freezes EPA-HQ-OW-2023-0222 and locks the split first (small spec); then pilot the rubric on 5 **dev** comments, measure agreement (AM-03) and revise. *(Split locked 2026-12-03: `EPA-HQ-OW-2023-0222.v1.split1`, spec 005; dev 144 clusters, 30 marked for annotation; holdout 217, 100 marked. The pilot comes next, from dev.)* *(2026-12-03: pilot comments chosen and confirmed by the lead: -0589, -0519, -0362, -0337, -0378 (`data/manifests/pilot/`). Tooling and agreement measurement drafted as spec 006; issue list v0 (TX-05) is a prerequisite.)* *(2026-12-03: spec 006 tooling built (`annotate` commands, Label Studio 1.23.2 setup); waiting on issue list v0 and the Label Studio setup check before the pilot starts.)* *(2026-12-04: setup check done (headless, made-up text). Issue list v0 (TX-05, 12 issues + `UNMAPPED`) drafted by Claude Code from the -0001 preamble at the lead's request, instead of Claude (chat) as D-04 and spec 006 Q2 had it; committed as `data/manifests/issues/issues.v0.json` with `pass1.issues-v0.xml`, and the pilot's pass 1 tasks built (set `EPA-HQ-OW-2023-0222.v1.task10`). The pilot can start.)* *(2026-12-04, lead: Claude annotates the pilot instead of people (ADR 0018); a human annotation may follow later.)* *(2026-12-04: pilot run by Claude: pass 1 span F1 0.869; pass 3 κ 0.681 on 177 pairs, almost all compatible/unrelated, so conflict labeling is barely exercised; ten rubric and method findings in spike 001. Next: rubric v0.2 revisions before scaling.)* *(2026-12-04: rubric v0.2 and issue list v0.1 drafted by Claude Code at the lead's request: decision tests for findings 1–9, with no semantics changed; v0.2 decisions 8–12 await the lead's confirmation (rubric §8).)* *(2026-12-04: round 2 on five more dev comments (set `task10b`, Claude): span F1 0.912, pass 3 κ 0.818 on 20 pairs, but again no conflict pair. Pairing within kind and issue keeps supporters and opponents apart. A cross-issue recommendation pairing change to spec 006 FR-7 is proposed (spike 001 finding 11).)* *(2026-12-04, lead approved: FR-7 amended. Pass 3 rerun: round 1 κ 0.639 on 251 pairs with 6 agreed direct conflicts (was 2), 4 of them from the new pairs; round 2 κ 0.598 on 38. Agreement is lowest on cross-issue recommendation pairs (43/74), and each labeler's self-agreement (156/169, 149/169) is close to between-labeler agreement (spike 001 findings 14–16).)* *(2026-12-04: rubric v0.3 and issue list v0.2 drafted by Claude Code at the lead's request: recommendations labeled on the actions rather than the stances, a one-step related test, recommendation subtypes and the pass 1 gaps from round 2; no semantics changed; v0.3 decisions 13–19 await the lead's confirmation (rubric §8). Not yet tried on new comments.)* *(2026-12-04: round 3 on five more dev comments (set `task10c`, rubric v0.3, Claude): span F1 0.960; pass 3 κ 0.802 on 143 pairs with 9 agreed direct conflicts. Confounded by different and simpler comments. Every conflict disagreement is a plain finalize against a postponement; a v0.4 rule is proposed. Pass 2 still yields no equivalences (spike 001 findings 17–21).)* *(2026-12-04: rubric v0.4 and issue list v0.3 (adds `ISS-EFFECTS`) drafted by Claude Code at the lead's request: postponing and starting over against finalizing, urgency as timing, other actors and wishes, claims inside an "if", everyday lists, and span and anchor rules; no semantics changed; decisions 20–25 await the lead's confirmation (rubric §8). Not yet tried on new comments.)* *(2026-12-04, lead: rubric decisions 8–25 (v0.2 to v0.4) confirmed as drafted.)* *(2026-12-04: round 4 on an overlap set of eight dev comments (set `task10d`, v0.4, Claude): span F1 0.931; pass 3 κ 0.831 on 103 pairs. Pass 2 merged 1 of 30; most near misses are real differences, but a purpose clause recorded as scope blocked one pair that both labelers called `EQUIVALENT` (spike 001 findings 22–24). Next: settle those items, then freeze rubric v1 and the issue list before holdout annotation.)* *(2026-12-08, lead: purpose-clause rule adopted; rubric v1 and issue list v1 frozen; agreement between people and annotation timing not measured in the spike (ADR 0019). Done. *(2026-12-08, lead: the lead annotates the holdout alone, as time allows; it doesn't hold up development on dev comments; only holdout scoring waits for it. No holdout adjudication between people and no holdout κ sample; experiment design §4 steps 6 and 8 and §5.3 to be revised to match (ADR 0019).)*
- [x] 11\. Annotate the 30 dev clusters marked in the split, in order (experiment design §4 step 4). *(2026-12-08, lead: Claude annotates them as in the pilot, with rubric v1 and issue list v1 (ADR 0020); set `EPA-HQ-OW-2023-0222.v1.dev30`.)* *(2026-12-08: pass 1 by Claude: Opus 495 occurrences, Sonnet 329, span F1 0.748; one submitted literature review (-0313) split them 203 to 58. Lead approved rubric v1.1 (cited findings in a submitted report are evidence for its conclusions, not occurrences) and a pass 3 pair cap in spec 006 FR-7, because the full pairing came to thousands of pairs (ADR 0021).)* *(2026-12-08: done by Claude. -0313 annotated again under v1.1 (95 vs 36); span F1 0.833; 362 adjudicated occurrences, 349 groups (6 merges), 400 capped pass 3 pairs with κ 0.698 and 2 agreed direct conflicts (spike 001 findings 25–28). Dev annotations are ready for experiment design §4 step 5.)*

## Assumptions log

These are unverified; each has a named check, and any that fails reopens the linked decisions.

| ID | Assumption | If wrong | Check | Linked |
| --- | --- | --- | --- | --- |
| A-01 | Completed, narrower EPA actions exist with 300–1,000 unique submissions, an RTC document and mostly text-extractable attachments. | Fall back to a DOT docket or relax the RTC requirement. | Shortlist script (task 5). **Evidence (2026-12-01, spec 003):** 25 of 940 counted EPA dockets with a final rule posted 2022–2024 have 300–1,000 *posted* comments; 23 have an RTC candidate by title (to be confirmed by a person). Text layer measured on hand-downloaded samples: 19/20 PDFs from four candidates are mostly text (TCE 221/231 pages, ozone transport 299/317). The exception is one 17-page scan. Unique submissions after campaign collapse are not yet measured. Supports A-01 so far; DS-01 stays Open for the choice. See `data/manifests/shortlist/shortlist-20261201T172451Z/`. Not needed for the spike after ADR 0015; still applies to the larger docket after the spike. **Supported (2026-12-01, ADR 0016):** EPA-HQ-OW-2023-0222 has a final rule, an RTC document and 443 posted comments; it was outside the shortlist's 2022–2024 final-rule window. Unique submissions and text layer to be measured at freeze. | DS-01, D-03 |
| A-02 | The Regulations.gov API exposes attachment download links for the chosen docket. | Manual download or a different docket. | Shortlist script (task 5). **Evidence (2026-12-01, spec 003):** the API exposes `fileUrl` links, but `downloads.regulations.gov` refuses scripted downloads (HTTP 403 from CloudFront on 37/37 attempts). Browser downloads work. Link coverage varies by docket: 0/30 sampled comments with links in EPA-HQ-OAR-2003-0118 and 28/30 in EPA-HQ-OAR-2003-0051. Partly holds: links exist, but files arrive by manual download (ADR 0014). Check the chosen docket's link coverage before freezing. | DS-05 |
| A-03 | An open-weight model on Bedrock can reach the extraction targets in spec §6.5. | The gate likely lands on NARROW or STOP. | The spike itself. | D-01, MI-01 |
| A-04 | Bedrock and local runtimes give comparable results for the same weights. | Gate results don't transfer to local deployment. | Parity run (MI-06). | MI-06 |
| A-05 | Two team members can each give enough time for dual annotation within the spike window. | Spike stretches past 2 weeks or the holdout shrinks below AM-05 minimums. | Time the rubric pilot (task 10) and extrapolate. **Not measured in the spike (2026-12-08, lead; ADR 0019):** the pilot was annotated by Claude, which has no annotation time; watch progress on the first holdout comments instead. | AM-05, AM-06 |
| A-06 | The final rule's RTC document is a useful supplementary issue reference. | Issue coverage metric loses its outside reference. | Review during docket selection. ~~**Fails for the spike docket** (no RTC; ADR 0015): TX-05 seeds from the proposed rule's preamble, and issue coverage has no agency reference in the spike.~~ **Holds again (ADR 0016):** EPA-HQ-OW-2023-0222 has an RTC document (-0839, *EPA Responses to Public Comments*, plus chapter -0822); usefulness still to be reviewed. | TX-05 |
