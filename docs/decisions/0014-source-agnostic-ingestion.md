# ADR 0014: Ingest dockets through source adapters

- **Status:** Accepted
- **Date:** 2026-12-01
- **Register:** D-06 (new), DS-05, DS-07, D-01

## Context
Spec 003 built a read-only Regulations.gov client to shortlist candidate dockets. The planned next step, spec 004, was to fetch the chosen docket through the same API and freeze it (ADR 0007).

Two things suggest the API shouldn't be the only way data gets in:
- **For the spike,** the project lead can download a few dockets that fit DS-01 directly (comments, attachments and metadata) without fetching them through the API comment by comment.
- **After the gate,** an agency deployment would most likely receive comments through its own ETL feed or data lake, not the public API. D-01 already requires that the app runs outside AWS, and the same reasoning applies to the data source.

The API remains useful for finding dockets (spec 003) and for loading public dockets quickly.

## Decision
- **Ingestion goes through source adapters.** Each adapter reads one kind of source and produces the same normalized docket record: docket metadata, documents, comments, and attachment files, with each item's source ID.
- **Freezing is shared.** Whatever the source, one freeze step (ADR 0007) stores the files as received, computes SHA-256 hashes and writes the manifest. The manifest also records the source: adapter name and version, how the data was obtained, and when.
- **Downstream stages read only the frozen, normalized data.** No extraction, canonicalization or classification code reads a source directly.
- **Adapters, in order:**
  1. **Local import** of files the lead downloads by hand. Built first, in spec 004.
  2. **Regulations.gov API,** reusing the spec 003 client. Built when needed: to load more dockets quickly, or to fill gaps in a manual download.
  3. **Agency feeds** (ETL or data lake). Not built in the spike; designed after the gate, when there is a real source to design against.
- **Docket choice doesn't change.** A manually downloaded docket must still meet DS-01, and the choice still comes from the spec 003 shortlist.
- **The data rules don't change:** frozen raw data is never edited or committed (ADR 0007), comment text is untrusted (ADR 0011, SP-02), and manifests hold metadata only.

## Consequences
- The spike can start from a manual download without waiting on API runs, and the pipeline doesn't assume Regulations.gov. A later agency source is a new adapter, not a rewrite.
- The normalized record has to tolerate fields a source lacks. For example, a manual export may not carry `duplicateComments` or `restrictReasonType`. Those fields are optional, and the manifest records which source supplied each docket.
- **Completeness has to be checked.** A manual download can silently miss comments or attachments. The import compares what it found with the docket's posted comment count (from the shortlist or the API) and reports the gap, rather than assuming the download is complete.
- Restricted attachments (no download link, seen in T1 of spec 003) can't be obtained by either route. They are counted and reported, not worked around.
- Spec 004's scope changes from "fetch and freeze through the API" to "local import and freeze", with the API adapter as a later or optional task.
- Keeping attachment copies is allowed (DS-07, decided with this ADR), inside the gitignored `data/raw/`.

## Alternatives considered
- **API-only ingestion** (the original spec 004 plan): simple and fully traceable, but it ties the pipeline to one public source and is slow for large dockets under the hourly rate limit.
- **Manual download with no adapter boundary** (downstream code reads the download layout directly): fastest to start, but every new source would mean changes all through the pipeline.
- **Building an ETL or data-lake adapter now:** no real source exists to design against, so it would be guesswork.
