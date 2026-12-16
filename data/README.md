# Spike data

This layout is for the feasibility spike only ([spec 001](../openspec/changes/archive/2026-11-25-001-spike-foundation/plan.md)). After the gate, data moves to PostgreSQL and object storage, designed in its own spec.

Everything here is gitignored except this README and `manifests/`. Comment text, attachments, annotations and model outputs are never committed (ADR 0007, ADR 0011).

```
data/
  manifests/                       TRACKED: IDs, hashes, settings; never comment text
    freezes/<freeze-id>.jsonl      header + one row per item and file: IDs, SHA-256, statuses, reasons (spec 004)
    freezes/<freeze-id>.completeness.md  what the freeze holds and what is missing
    splits/<split-id>.json         clusters, dev/holdout sides, annotation order, hashes; the holdout lock (AM-06, spec 005)
    splits/<freeze-id>.sweep.md    threshold sweep: cluster counts and merges by IDs and scores (spec 005)
    splits/<freeze-id>.review.json merge-review decisions (same / different) by comment ID
    splits/<freeze-id>.sections.json  page ranges chosen for attachments over 15 pages (DS-03)
    annotation/configs/            Label Studio labeling configs, generated (spec 006)
    annotation/<set-id>/           task manifest, import manifest, adjudication summary, groups, pairs,
                                   agreement.md: IDs, hashes, offsets, counts and timings (spec 006)
    issues/issues.v<n>.json        issue list (TX-05): IDs, labels, short definitions
    pilot/                         pilot comment selections
    runs/<run-id>.json             model, prompt version, input and output hashes
    shortlist/<run-id>/            docket shortlist (spec 003): shortlist.jsonl, summary.md, run.json,
                                   pdf_urls.md and manual_text_layer.{json,md} (FR-5a)
  sources/<docket-id>/             IGNORED: what the lead downloaded; the import reads it (spec 004)
    <any-name>.csv                 the Regulations.gov bulk download, exactly one CSV
    attachments/                   files saved from the browser, named <comment-id>_attachment_<n>.<ext>
    links.html                     written by attachment-links
  raw/<freeze-id>/                 IGNORED: as received from the source, read-only, never edited (ADR 0014)
    source/                        the source's metadata files (the CSV now; API JSON later)
    files/                         attachment copies (kept internally, DS-07)
  extracted/<freeze-id>/           IGNORED
    items.jsonl                    normalized record, one row per docket item (holds comment bodies)
    pages.jsonl                    normalized text per page with locators (normalization v1)
  annotations/                     IGNORED: contains quoted comment spans
    dev/<set-id>/                  raw/ per annotator and pass, adjudication.json, adjudicated/ (spec 006)
    dev/challenge/challenge.v<n>.jsonl  the challenge set (spec 007 FR-14): dev-derived and written pairs; its hash goes in run manifests
    holdout/                       never read while developing prompts, thresholds or rubrics (AM-06)
  runs/<run-id>/                   IGNORED: stage outputs as JSONL
  cache/                           IGNORED: working files, not a freeze; safe to delete
    regulations_gov/               API response cache (holds comment text); makes reruns free
    attachments/                   sampled PDFs (deleted after measuring) and results.json
  manual_pdfs/<docket-id>/         IGNORED: PDFs downloaded by hand for the text-layer check (spec 003, FR-5a)
  work/splits/<freeze-id>/         IGNORED: merge-review pages and long-attachment headings (hold text; spec 005)
  work/annotation/<set-id>/        IGNORED: Label Studio task files, exports/, adjudication and groups pages (spec 006)
  work/label-studio/<annotator>/   IGNORED: each annotator's Label Studio data folder (docs/annotation-setup.md)
```

## Rules
- **Import a docket** with `uv run evidence-mapper import <docket-id>` (spec 004). `attachment-links` writes a page of links to click; `collect-attachments` moves the browser's downloads into `sources/<docket-id>/attachments/`.
- **Split a freeze** with `split sweep`, `split review`, `split headings`, `split make` and `split verify` (spec 005). Committing the split manifest locks the holdout. Split IDs are `<freeze-id>.split<n>`, and a split is never overwritten.
- **Annotate** with `annotate tasks`, `config`, `import`, `agree1`, `adjudicate`, `groups`, `groups-signoff`, `pairs` and `agreement` (spec 006). Label Studio setup: `docs/annotation-setup.md`.
- **Freeze IDs** are `<docket-id>.v<n>`, for example `EPA-HQ-OAR-2021-0317.v1`.
- **Any source, same freeze.** A manual download, the API or a later agency feed enters through a source adapter; the freeze manifest records which (ADR 0014).
- **Attachment copies** may be kept here for analysis (DS-07), never committed. Demos show short excerpts with links to Regulations.gov, after the organizational copyright check.
- **Never re-fetch, edit or overwrite** anything under `raw/` or `extracted/`. A correction becomes a new freeze (`.v2`) next to the old one.
- The stage that writes a folder creates it. Only `manifests/` exists in a fresh clone.
- **`cache/` is not a freeze.** Nothing in it may be used as spike data. Spec 004 fetches the chosen docket from scratch into `raw/` (ADR 0007).
- The location can be changed with `EVIDENCE_MAPPER_DATA_DIR`.
