# Spec 005: Cluster near-duplicates and lock the holdout split

- **Status:** Implemented (2026-12-03; split `EPA-HQ-OW-2023-0222.v1.split1` locked)
- **Owner:** Tony Lizza
- **Created:** 2026-12-02
- **Branch:** feat/005-cluster-and-split

## Problem
The spike docket is frozen (`EPA-HQ-OW-2023-0222.v1`, ADR 0016). Before anyone annotates a comment or writes a prompt, the comments must be split into a **development set** and a **holdout**, and the split must be locked (AM-06). The experiment design (§3.1) moves this ahead of the rubric pilot (register task 10), so that the pilot's five comments come from the development set. Holdout text never shapes the rubric, prompts or thresholds.

The split can't be made comment by comment. Near-duplicate comments, such as campaign letters and copied text, have to stay on one side, or the same text would appear in both development and evaluation (AM-06, ADR 0008). So clustering comes first, then the split.

## Users and context
- **The project lead** runs the commands and reviews the outputs.
  - Reviews the near-duplicate clusters at the chosen threshold, and picks the sections of long attachments to annotate (DS-03) from their headings only.
  - Commits the split manifest. That commit is the lock.
- **Annotators** receive the order to work in, as comment IDs, for each side.
- **Later pipeline stages** read the split manifest to know which comments are development and which are holdout. Development work then can't touch holdout comments by mistake.

## Goals
- Group the frozen comments into near-duplicate clusters, each with a representative and every member ID (ADR 0008, the SiLab §4.3 invariant).
- Assign every cluster to development or holdout, about 40% and 60% within each stratum, with a recorded seed (experiment design §3.2).
- Record a fixed annotation order for each side, and the annotated sample targets: development 30 clusters, holdout about 100.
- Pre-register the annotated sections of attachments longer than 15 pages, chosen from headings only (DS-03).
- Write one committed split manifest with IDs, hashes and parameters only. Then provide a check that the frozen data still matches it.

## Non-goals
- Annotation itself, the annotation tool (AM-10, still open) and any export of comment text for annotators.
- Choosing the Task 10 pilot comments. The lead does that from the development side after the lock.
- Extraction, prompts or any model call. No model is used in this spec.
- Changing the freeze. Clustering reads `data/raw/` and `data/extracted/` and never writes to them (ADR 0007).
- Near-duplicate detection across dockets.

## User stories
- As the lead, I want comments with near-identical text grouped, so that a campaign letter counts once and never sits on both sides of the split.
- As the lead, I want to see how the clusters change with the similarity threshold, using counts and sizes, before I fix the threshold.
- As the lead, I want a split I can reproduce from a seed and verify later, so that nobody can quietly reshuffle the holdout.
- As an annotator, I want a fixed order of comment IDs to work through, so that stopping early still leaves a random sample.
- As a developer of later stages, I want a single call that tells me whether a comment is development or holdout.

## Functional requirements
- **FR-1 Clustering text.**
  - Each comment's text for clustering is its normalized body plus all of its extracted attachment pages, from `data/extracted/<freeze-id>/`.
  - Attachments with no text layer, or in a format that isn't extracted, contribute only their file hash (FR-2).
- **FR-2 Exact grouping.** Comments whose normalized clustering text **and** set of attachment file hashes are identical form one group. Body text alone never groups comments (experiment design §2.1).
- **FR-3 Near-duplicate grouping.**
  - Groups are merged when their texts' MinHash similarity estimate reaches a threshold.
  - The shingle size, sketch size (bottom-k MinHash; approved with the plan, 2026-12-02), threshold and seed are parameters, and each is recorded.
  - Clusters are the connected components of those merges.
- **FR-4 Threshold sweep.**
  - A command reports, for a list of thresholds, the number of clusters, the cluster sizes and the merges added at each step.
  - Each merge is shown as comment IDs and a similarity score, never text.
- **FR-5 Merge review** (amended 2026-12-02, after the first review at 0.80).
  - The lead reviews, side by side in a local file only, the decisions that change the clustering at the chosen threshold:
    - every merge that joins two clusters, with a similarity below the threshold plus the band;
    - for each pair of clusters that a merge just below the threshold (within the band) would join, the closest such pair.
  - Each item shows both clusters' sizes, so the lead sees what a merge would combine.
  - A **rejected** pair (`different`) is a **cannot-link** pair: its comments never end in one cluster.
  - A **confirmed** pair (`same`) is a **must-link** pair: its comments end in one cluster, even below the threshold.
  - A must-link that would join a cannot-link pair is an error naming both pairs.
  - Decisions are recorded by comment ID in a committed review file and persist across reruns. Decisions change the clusters, so the review is rerun until no item is undecided.
  - Review happens **before** the split exists, so no reviewer knows which side a comment will land on.
- **FR-6 Representative.**
  - Each cluster's representative is the member with the longest clustering text. Ties go to the earliest posted date, then the lowest comment ID.
  - Every member ID is kept.
- **FR-7 Strata.** Each cluster is assigned to a stratum, using its representative:
  - **Text length** including attachment text: under 200, 200 to 1,000, 1,000 to 5,000, or over 5,000 characters.
  - **Has extracted attachment text:** yes or no.
  - **Submitter group:**
    - individual: public comment or late comment;
    - organization: company or organization;
    - government: local, state or federal;
    - campaign: mass-mail campaign, or `Duplicate Comments` over 1.
  - **Long attachment:** any attachment over 15 pages.
- **FR-8 Split.**
  - Within each stratum, clusters are assigned to development or holdout with a seeded random draw, targeting 40% and 60%.
  - Rounding is chosen so that the docket-wide holdout share is as close to 60% as possible.
  - The seed is recorded. A cluster is on exactly one side.
- **FR-9 Annotation order.**
  - Each side gets a seeded random order of its clusters.
  - The first 30 development clusters and the first 100 holdout clusters are marked as the annotation targets.
  - The order is fixed; extending the holdout means continuing down the same order (experiment design §4).
- **FR-10 Long-attachment sections (DS-03)** (amended 2026-12-03: heading detection by font size missed the real sections in OCR'd scans).
  - For each attachment over 15 pages, a command writes a **local, gitignored** list with its page count, its pages without text and, where the PDF has one, its table of contents with page numbers.
  - Where there is no table of contents, the lead reads the section titles in the PDF itself. This is allowed because no split exists yet, so the lead can't know which side the comment will land on (as for the merge review, FR-5).
  - The lead chooses sections **by their titles only**, never by how much a section appears to say. When the titles don't separate the sections, the fallback is the first section after the introduction, up to 15 pages.
  - The choice is recorded as page ranges in a committed sections file, with a note saying how it was made.
  - Unselected pages are excluded from annotation and from recall denominators.
  - Scanned attachments (no text layer) aren't listed and are excluded.
- **FR-11 Split manifest.** One JSON file, `data/manifests/splits/<split-id>.json`, records:
  - the freeze ID and the freeze manifest's SHA-256;
  - all parameters (shingle size, sketch size, threshold, seeds, stratum rules, annotation targets);
  - the review file's and sections file's SHA-256;
  - the git commit of the code and of `docs/experiment-design.md`;
  - for every cluster: its ID, representative ID, member IDs, the SHA-256 of each member's clustering text and the attachment hashes, its stratum, its side, its position in its side's order, and its selected sections.
- **FR-12 Lock and verify.**
  - Writing a split never overwrites an existing split ID.
  - A `verify` command recomputes the clustering-text hashes from the freeze and checks them, and the freeze manifest hash, against the split manifest. It reports any difference by comment ID.
- **FR-13 Lookup.** A small library function returns a comment's side, cluster ID and representative from a split manifest. Later stages use it, so no stage decides development versus holdout on its own.
- **FR-14 Commands.** These are added to the `evidence-mapper` CLI and work offline:
  - `split sweep <freeze-id>` (FR-4);
  - `split review <freeze-id>` (FR-5);
  - `split headings <freeze-id>` (FR-10);
  - `split make <freeze-id>` (FR-6 to FR-11);
  - `split verify <split-id>` (FR-12).

## Acceptance criteria
- **AC-1:** Given two comments with identical body text but different attachment hashes, when clustering runs, then they are in different exact groups (FR-2). They may join one cluster only through the FR-3 near-duplicate merge on their full text.
- **AC-2:** Given a fixture docket with a known campaign (copies with small edits) and unrelated comments, when clustering runs at the fixture's threshold, then the campaign forms one cluster and no unrelated comment joins it.
- **AC-3:** Given a cannot-link pair in the review file, when clustering runs, then those two comments are in different clusters, even if the similarity exceeds the threshold.
- **AC-4:** Given the same freeze, parameters, review file and seeds, when `split make` runs twice into two new split IDs, then the cluster, side and order fields are identical.
- **AC-5:** Given any split, then:
  - every comment in the freeze is a member of exactly one cluster;
  - every cluster is on exactly one side;
  - within every stratum with at least 5 clusters, the holdout share is within one cluster of 60%;
  - the docket-wide holdout share is between 55% and 65%.
- **AC-6:** Given an existing split ID, when `split make` is asked to write it again, then it refuses and changes nothing.
- **AC-7:** Given a split manifest and an unchanged freeze, `split verify` exits 0. Given a freeze file whose bytes differ from the recorded hashes (in a test fixture), it exits non-zero and names the affected comment ID.
- **AC-8:** Given fixture comments containing sentinel strings, when every command runs with DEBUG logging, then:
  - no sentinel appears in stdout, stderr, the split manifest, the review file, the sections file or any other committed output (SP-01);
  - the local review and headings files are written only under gitignored paths.
- **AC-9:** Given a split, the lookup function returns the recorded side and representative for each comment, and raises an error for an ID not in the split.
- **AC-10:** Given an attachment over 15 pages and a sections file selecting pages 3 to 7, the split manifest records pages 3 to 7 for it, and records the attachment's other pages as excluded.
- **AC-11:** Given a `same` pair whose similarity is below the threshold, when clustering runs, then the two comments are in one cluster. Given a `same` pair that would join a `different` pair, clustering stops with an error naming them.
- **AC-12:** Given decisions that change the clusters, when `split make` runs, then it refuses while any review item at the current decisions is undecided.

## Non-functional requirements
- **Privacy and logging (SP-01):**
  - Committed outputs hold IDs, hashes, counts, parameters and page numbers only.
  - Text shown for review (FR-5) or headings (FR-10) goes only to gitignored local files.
- **Holdout discipline (AM-06):** after the split is committed, nothing in this spec reads holdout text again, except `verify`, which only computes hashes.
- **Reproducibility:** a run is fully determined by the freeze, the parameters, the review file, the sections file and the seeds.
- **Cost and speed:** no network and no model calls. A 443-comment docket should cluster in under a minute on a laptop.
- **Testing:** tests aren't required for spike pipeline code (CLAUDE.md), but this spec guards the holdout, so each AC gets a test, as in specs 003 and 004.

## Data
- **Inputs:**
  - the freeze manifest (`data/manifests/freezes/<freeze-id>.jsonl`);
  - the extracted items and pages (`data/extracted/<freeze-id>/`);
  - the frozen files' hashes.
- **Committed outputs:**
  - the split manifest (`data/manifests/splits/<split-id>.json`);
  - the merge-review decisions;
  - the long-attachment section selections (`data/manifests/splits/<freeze-id>.review.json`, `.sections.json`).
- **Local outputs (gitignored):** merge-review side-by-side text and the attachment heading lists, under `data/work/splits/<freeze-id>/`.

## Decisions (formerly open questions; settled 2026-12-02)
- [x] **Borderline-merge review may read comment text.** It happens before the split exists, so no one knows a comment's side, and it checks duplicates, not prompts. The review output stays in gitignored local files (FR-5).
- [x] **Representative rule:** the longest clustering text, with ties to the earliest posted date, then the lowest comment ID (FR-6). Longest keeps the most content to annotate.
- [x] **MinHash implementation:** a short in-house implementation, with no new dependency. `datasketch` would bring in NumPy and SciPy for a calculation this size of docket doesn't need. Details are in the plan.
- [x] **Development target:** fixed at 30 clusters (FR-9), so the order marks a definite set.

## Related
- **Baseline:** SiLab §4.3 (occurrence invariant), §7.4 (sample).
- **ADRs:** ADR 0007 (frozen data), ADR 0008 (near-duplicate collapse), ADR 0016 (spike docket).
- **Register:** DS-02, DS-03, AM-05, AM-06; task 10 (reordered).
- **Docs:** experiment design §2.2, §3 and §4; annotation rubric §1.1.
- **Specs:** spec 004 (freeze and extracted text).
