# ADR 0017: Label Studio as the annotation tool

- **Status:** Accepted
- **Date:** 2026-12-03
- **Register:** AM-10 (decided)

## Context
Annotation starts with the Task 10 rubric pilot. The rubric (§6) needs a tool that can do four things:
- mark character spans in the normalized text, with fields for each span;
- link spans to each other: evidence, premises, restatements, and scope text found elsewhere;
- label pairs;
- export everything as structured JSON.

Comment text may go only to local runtimes, Bedrock and Claude (ADR 0012), so the tool must run locally. The register's options were a spreadsheet, Label Studio, doccano, or a custom tool.

## Decision
Use **Label Studio** (open source, Apache 2.0), self-hosted on each annotator's own machine. Specifically:
- install it at a pinned version, separate from the pipeline's dependencies;
- bind it to localhost, keep its data folder under the gitignored `data/work/`, and turn usage analytics off;
- exchange data by file import and export only, not through its API.

Spec 006 builds the task and import tooling around it.

## Consequences
- Spans, per-region fields and relations come built in, so no custom annotation interface is needed.
- Label Studio offsets refer to the task text, so spec 006 must build that text from the frozen normalized pages and map offsets back exactly (AM-09).
- Label Studio keeps comment text in its own local database. That database stays under the gitignored `data/work/` and must never be committed or synced.
- With one instance per annotator there is no shared server to host or secure. The cost is that work is merged from export files.
- Pass 2 (grouping across comments) doesn't fit Label Studio well. Spec 006 proposes a file-based step for it.

## Alternatives considered
- **Spreadsheet:** no reliable character offsets, and relations are awkward.
- **doccano:** handles spans and relations, but per-region fields and relation attributes are weaker.
- **Custom tool:** the most control, but it costs build time the spike doesn't have.
