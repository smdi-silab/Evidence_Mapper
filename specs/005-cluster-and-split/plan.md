# Plan 005: Cluster near-duplicates and lock the holdout split

- **Spec:** [spec.md](spec.md)
- **Status:** Approved (2026-12-02)

## Approach
This plan works entirely offline, from the frozen `EPA-HQ-OW-2023-0222.v1` (spec 004), and calls no model. A new pipeline package, `evidence_mapper.split`, adds five commands, run in this order:

1. **`split sweep`**: builds each comment's clustering text, groups exact duplicates, sketches every group with MinHash, and reports the clusters at a list of thresholds (FR-1 to FR-4). The lead picks the threshold from that report.
2. **`split review`**: at the chosen threshold, writes the borderline pairs side by side to a local HTML file, plus a committed review file in which the lead marks each pair `same` or `different` (FR-5).
3. **`split headings`**: lists the headings of each attachment over 15 pages in a local file, plus a committed sections file in which the lead enters page ranges (FR-10).
4. **`split make`**: builds the clusters, applying cannot-link pairs, and picks representatives. It then assigns strata, splits each stratum about 40/60, orders each side, and writes the split manifest (FR-6 to FR-11). It never overwrites an existing split. Committing the manifest is the lock.
5. **`split verify`**: recomputes the hashes from the freeze and checks them against the manifest (FR-12).

A lookup function (FR-13) is the only way later stages learn whether a comment is development or holdout.

Steps 1 to 3 happen **before any split exists**, so nobody who sees text or headings can know which side a comment will land on (spec decision 1).

Tests are optional for `pipeline/`, but this spec guards the holdout, so every AC gets a test (spec NFR). The tests build a fixture docket with the existing `fake_docket` helpers, freeze it through the real `import`, and run on that freeze. They use no network.

## Components affected
- [x] **Pipeline:** a new package, `src/evidence_mapper/split/`, with these modules:
  - `text.py`: clustering text and exact keys;
  - `minhash.py`;
  - `cluster.py`: merges, cannot-link and representatives;
  - `strata.py`;
  - `assign.py`: split and order;
  - `review.py`;
  - `headings.py`;
  - `manifest.py`: write and verify;
  - `lookup.py`.

  It also adds a `split` command group to `cli.py`. There are no new dependencies.
- [x] **Data layout:** `data/manifests/splits/` gets its committed files, and `data/work/splits/` holds local files (already ignored by `data/*`). `data/README.md` is updated.
- [x] **Docs:** `docs/architecture.md`, `pipeline/README.md`, and the Commands section of `CLAUDE.md`.
- [ ] **Backend, database, frontend:** none (ADR 0002).
- [ ] **Infrastructure (AWS):** none. No cost.

## Data layout
```
data/extracted/<freeze-id>/{items,pages}.jsonl       READ ONLY (spec 004)
data/raw/<freeze-id>/files/                          READ ONLY: hashed by verify and headings
data/manifests/freezes/<freeze-id>.jsonl             READ ONLY
data/manifests/splits/                               TRACKED: IDs, hashes, scores, parameters, page numbers
  <freeze-id>.sweep.md                               threshold sweep report (FR-4)
  <freeze-id>.review.json                            merge decisions by comment ID (FR-5)
  <freeze-id>.sections.json                          long-attachment page ranges (FR-10)
  <split-id>.json                                    the split manifest: the lock (FR-11)
data/work/splits/<freeze-id>/                        IGNORED: holds text
  review-<threshold>.html                            borderline pairs, side by side
  headings.md                                        long-attachment headings with page numbers
```

## Decisions taken in this plan

### Seeds (FR-3, FR-8, FR-9)
- **There is one master seed, `20261202`, fixed by this plan.** Changing it needs a recorded reason in the split manifest's `notes`. It is never re-rolled to get a "better" split.
- All randomness comes from SHA-256 keys: `key(purpose, id) = sha256(f"{seed}:{purpose}:{id}")`. Sorting by a key gives a seeded random order that is identical on every platform and Python version, with no generator state to keep in step.
- The purposes are:
  - `minhash`: the MinHash hash key;
  - `side`: which clusters in a stratum go to the holdout;
  - `round`: which strata round up;
  - `order:dev` and `order:holdout`: the annotation order on each side.

### Clustering text and exact groups (FR-1, FR-2)
- **Clustering text (`clustering_text: v1`):** the comment's normalized body row from `pages.jsonl` (source `comment_body`), followed by its attachments' page rows in attachment `n` order, then page order, joined with single spaces. The text is already normalized (spec 004, normalization v1), so no further cleaning is done.
- **Attachments without text** (scanned, not extracted, or missing) add nothing to the text, but their file SHA-256 still counts in the exact key.
- **Exact key:** (SHA-256 of the clustering text, the sorted SHA-256s of all the comment's attachment files). Two comments with the same "See attached" body but different files therefore have different keys (AC-1).
- **Text length** for strata is the clustering text's character count.

### MinHash (FR-3; in-house, spec decision 3)
- **Shingles:** lowercase word tokens (`\w+`), as overlapping runs of `shingle_words = 5`. A text with fewer than 5 tokens gives one shingle of all its tokens. An empty text has no shingles and can only join an exact group, never a near-duplicate merge.
- **Sketch:** a **bottom-k MinHash** with `sketch_size = 256`.
  - Every shingle is hashed once, with keyed BLAKE2b (8 bytes, key from the `minhash` seed).
  - The sketch is the 256 smallest distinct hashes, or every hash if there are fewer.
  - The estimate for two texts is the fraction of the 256 smallest hashes of the sketches' union that are in both sketches. It is exact when the two texts have at most 256 distinct shingles between them.
  - The standard error is about √(J(1−J)/256), about 0.03 near J = 0.5.
- **Pair pruning, which is exact:** for shingle counts a ≤ b, J ≤ a/b. A pair is skipped when a/b is below the lowest threshold in use.
- **Needs your approval:** FR-3 names a "number of permutations". Bottom-k is the one-hash form of MinHash, so the parameter becomes the **sketch size**. I propose rewording FR-3 to match. I chose it because classic k-permutation MinHash hashes every shingle 128 times. In pure Python, on the 164-page attachment and about 370,000 shingles overall, that would put the run past the spec's one-minute target. Bottom-k hashes each shingle once.

### Merges and cannot-link (FR-3, AC-3)
- Candidate merges are the pairs of exact groups whose estimate is ≥ τ.
- They are applied in order of falling similarity, with ties broken by the lowest comment IDs, into a union-find structure.
- A merge is **skipped** if it would put any cannot-link pair into one cluster, **including through a third comment**. Skipped merges are counted and listed by ID.
- The result is the connected components of the applied merges. Without cannot-links, that is exactly FR-3's components.
- A cannot-link pair inside one exact group is an error, because identical text can't be split. `split make` stops and names the pair.
- **Cluster ID:** `cl:<lowest member comment ID>`, which doesn't depend on the order of the run.

### Threshold sweep (FR-4)
- `split sweep` defaults to thresholds 0.50 to 0.95 in steps of 0.05.
- For each threshold, it reports the number of clusters, the cluster-size distribution, the 10 largest clusters by member IDs, and the merges added since the previous step, as ID pairs with scores.
- It prints a summary and writes `<freeze-id>.sweep.md`, committed. The file holds IDs and scores only, and is the evidence for the threshold choice.
- The lead then fixes τ. `split review` and `split make` take `--threshold` as a **required** option, so the choice is always explicit.

### Merge review (FR-5, amended 2026-12-02)
The first review at 0.80 showed form letters with personal details scoring 0.70 to 0.80, and confirming them did nothing, because only `different` had an effect. Reviewing every pair in the band also grew too fast (238 pairs at 0.70, 592 at 0.60) to lower the threshold. So review now covers only the decisions that change the clusters, and both decisions take effect.

- **Clusters at the current decisions:** `same` pairs are applied first as forced merges (must-link), then candidate merges at τ, both under the cannot-link pairs. A must-link that would join a cannot-link pair stops with an error naming both.
- **Review items,** recomputed on every run:
  - **merge:** each merge the union-find applies with τ ≤ estimate < τ + band, that is, each one that joins two clusters (not the redundant pairs inside one);
  - **near-miss:** for each pair of clusters linked by a candidate pair with τ − band ≤ estimate < τ, the closest such pair. Cluster pairs already separated by a `different` decision are not listed again.
  - Each item records `kind` and the two clusters' sizes (`size_a`, `size_b`) at that point.
- For each item, the **exact** Jaccard is also computed and shown, so the review doesn't rest on an estimate.
- **Local HTML** (`review-<τ>.html`): for each item, its kind, the IDs, the cluster sizes, both scores, and the two clustering texts side by side, with differing words highlighted (`difflib` over tokens).
  - All text is HTML-escaped, and the page has no scripts or remote resources (SP-02).
  - Texts over 20,000 tokens are shown without highlighting.
- **Committed `<freeze-id>.review.json`:**
  - `freeze_id`, `threshold`, `band`, the MinHash parameters, and `pairs: [{a, b, kind, size_a, size_b, estimate, exact, in_band, decision}]`.
  - `decision` is `same`, `different` or `null`. `same` makes a must-link pair; `different` makes a cannot-link pair.
  - Rerunning keeps every decided pair (marked `in_band: false` when it is no longer a review item) and replaces undecided pairs with the current items.
  - Decisions change the clusters, so new items can appear: rerun `split review` until it reports none undecided.
- **`split make` refuses** when the review file's threshold or parameters differ from its own, or when the review items **recomputed at the current decisions** include any not decided in the file (AC-12). So the review can't be skipped or left stale.
- The manifest records the forced (must-link) merges alongside the skipped (cannot-link) ones.
- Spec decision 1 covers the reading of text here.

### Representative (FR-6, spec decision 2)
The representative is the member with the longest clustering text. Ties go to the earliest `posted_date` from the freeze manifest, then the lowest comment ID.

### Strata (FR-7)
Strata are computed from the representative, as the spec says:
- **Length:** `<200`, `200-1000`, `1000-5000` or `>5000` characters of clustering text.
- **Attachment:** has extracted attachment text, yes or no.
- **Long attachment:** any attachment over 15 pages, from `pages_total` in the freeze manifest.
- **Submitter:** mapped from the freeze manifest's `subtype` through an **explicit table** in `strata.py`:
  - public comment or late comment → individual;
  - company or organization → organization;
  - local, state or federal government → government;
  - mass-mail campaign → campaign.

  Any comment with `duplicate_comments > 1` is also **campaign**. T1 builds the table from the freeze's distinct subtype values. An unknown subtype stops `split make` and names the value; it is metadata, not comment text.

### Split (FR-8, AC-5)
For N clusters, stratum s with n_s clusters, and holdout share 0.6:
1. Each stratum's holdout count is ⌊0.6·n_s⌋, or one more. That keeps each stratum within one cluster of 60%.
2. The number of strata that round up is `round(0.6·N) − Σ⌊0.6·n_s⌋`. They are the first that many strata with a fractional part, sorted by `key("round", stratum)`. The docket-wide count is then exactly `round(0.6·N)`.
3. Within each stratum, the clusters sorted by `key("side", cluster_id)` fill the holdout first. The rest go to development.

Every cluster is on exactly one side by construction. Long-attachment clusters are a stratum dimension, so they are spread across both sides.

### Annotation order (FR-9, spec decision 4)
- Each side is sorted by `key("order:<side>", cluster_id)`.
- `annotate: true` marks the first 30 development clusters and the first 100 holdout clusters.
- Extending the holdout means continuing down the same order (experiment design §4).

### Long-attachment sections (FR-10 as amended 2026-12-03, AC-10)
- `split headings` covers each attachment over 15 pages that has text.
  - **Headings come from** the PDF's table of contents (`get_toc()`) only. The font-size rule first planned here was dropped: on these OCR'd scans, headings are set at body size and the rule listed letterhead and other large type instead.
  - **Output:** `headings.md` (local) gives, for each attachment, the page count, the pages without text and the table of contents if there is one. Without one, it says to choose sections in the PDF by their titles, with the FR-10 fallback.
- It also writes or extends the committed `<freeze-id>.sections.json`, with one entry per long attachment: `{"pages": null, "note": null}`. The lead fills in `pages` as inclusive ranges, for example `[[3, 7], [12, 15]]`, and `note` with how the sections were chosen.
- **Scanned attachments** are written automatically as `{"excluded": "no_text_layer"}`.
- **`split make` refuses** while any long, text-bearing attachment still has `pages: null`. It records the selected pages and lists every other page as excluded. Pages without text are excluded whatever the selection says.

### Split ID and the lock (FR-11, FR-12, AC-6)
- **Split ID:** `<freeze-id>.split<n>`, the next free number, or `--split-id`.
- The manifest is written with exclusive create (`open(…, "x")`). An existing ID is refused and nothing changes.
- **Git:** the manifest records the HEAD commit, whether the working tree was clean, and the last commit that touched `docs/experiment-design.md`, with that file's SHA-256. If the design file has uncommitted changes, `split make` refuses, because the design must be committed before it is cited.

### Split manifest (FR-11)
One JSON file, written with sorted keys and two-space indents, so two runs differ only in `created_at`, `split_id` and the git fields (AC-4):
- **Identity and inputs:**
  - `split_id`, `freeze_id`, `freeze_manifest_sha256`, `created_at` and `tool_version`;
  - `git`: `code_commit`, `worktree_clean`, `design_commit` and `design_sha256`;
  - `review_sha256` and `sections_sha256`;
  - `notes`.
- **`params`:** `seed`, `shingle_words`, `sketch_size`, `threshold`, `holdout_share`, `length_buckets`, `long_attachment_pages`, `targets` (`{dev: 30, holdout: 100}`), the clustering-text version, the normalization version and the submitter table.
- **`counts`:** comments, exact groups, clusters, and clusters per side and per stratum, with each stratum's holdout share; skipped merges by ID pair.
- **`clusters`,** each with:
  - `cluster_id` and `representative`;
  - `members`: `[{comment_id, clustering_text_sha256, attachment_sha256: [...]}]`;
  - `stratum` and `stratum_key`;
  - `side`, `order` and `annotate`;
  - `sections`: `{attachment_id: {pages, excluded_pages}}`.

### Verify (FR-12, AC-7)
`split verify <split-id>` checks:
- the freeze manifest's SHA-256;
- every member's clustering text, rebuilt from `data/extracted/` and hashed;
- every attachment file in `data/raw/<freeze-id>/files/`, hashed;
- that every comment in the freeze is in exactly one cluster.

It exits 0 when everything matches. Otherwise it exits 1 and lists each difference by comment ID. It only computes hashes (spec NFR).

### Lookup (FR-13, AC-9)
`evidence_mapper.split.lookup`:
- `SplitIndex.load(path)`;
- `.assignment(comment_id) -> Assignment(side, cluster_id, representative, annotate)`;
- `.comment_ids(side)`.

An unknown ID raises `NotInSplit`. The manifest is validated by a Pydantic model (ADR 0009) as it loads.

## CLI
- `evidence-mapper split sweep <freeze-id> [--thresholds 0.5,0.55,…] [--shingle-words 5] [--sketch-size 256]`
- `evidence-mapper split review <freeze-id> --threshold T [--band 0.10]`
- `evidence-mapper split headings <freeze-id>`
- `evidence-mapper split make <freeze-id> --threshold T [--seed 20261202] [--split-id ID]`
- `evidence-mapper split verify <split-id>`

All five commands are offline and need no API key. They print IDs, counts, scores and paths only. A usage or input error exits 1, with the problem named by ID or path.

## Security and privacy
- **Committed outputs** (sweep report, review file, sections file, split manifest) hold IDs, hashes, scores, counts, parameters and page numbers only.
- **Text and headings** go only to `data/work/splits/`, which `data/*` ignores. A test checks that path against `.gitignore` (as `test_gitignore.py` does today).
- **Logs (SP-01):** IDs, counts, hashes and timings only. AC-8 runs every command with DEBUG logging and checks stdout, stderr and every committed output for sentinel strings planted in bodies, attachment text and PDF headings.
- **Untrusted text (SP-02):** comment text is only hashed, tokenized, or HTML-escaped into a local file. It is never executed or interpolated into anything else.
- **Frozen data:** nothing is written under `data/raw/`, `data/extracted/` or `data/manifests/freezes/` (ADR 0007). A test hashes those trees before and after each command.

## Testing strategy
| Acceptance criterion | Test(s) | Type |
|---|---|---|
| AC-1 | `test_split_cluster.py::test_ac1_same_body_different_attachments_are_different_exact_groups` | unit |
| AC-2 | `test_split_cluster.py::test_ac2_edited_campaign_copies_form_one_cluster_without_unrelated` | unit |
| AC-3 | `test_split_cluster.py::test_ac3_cannot_link_pair_stays_apart_even_through_third_comment` | unit |
| AC-4 | `test_split_make.py::test_ac4_two_runs_give_identical_clusters_sides_and_order` | unit |
| AC-5 | `test_split_assign.py::test_ac5_partition_stratum_and_docket_holdout_shares`, over synthetic strata (sizes 1 to 40) and several seeds | unit |
| AC-6 | `test_split_make.py::test_ac6_existing_split_id_refused_and_unchanged` | unit |
| AC-7 | `test_split_make.py::test_ac7_verify_passes_then_names_comment_with_changed_file` | unit |
| AC-8 | `test_split_make.py::test_ac8_no_sentinel_in_outputs_or_logs_and_text_only_in_ignored_paths` | unit |
| AC-9 | `test_split_lookup.py::test_ac9_lookup_returns_side_and_representative_and_rejects_unknown_id` | unit |
| AC-10 | `test_split_make.py::test_ac10_selected_pages_recorded_and_others_excluded` | unit |
| AC-11 | `test_split_review.py::test_ac11_same_merges_below_threshold_and_item_is_resolved`; `test_ac11_must_link_joining_a_cannot_link_pair_is_an_error` | unit |
| AC-12 | `test_split_make.py::test_ac12_make_recomputes_review_items_at_current_decisions` | unit |

Also tested:
- the MinHash estimate is within 0.1 of exact Jaccard on generated texts, is deterministic, and handles empty and short texts;
- the pruning bound never drops a pair at or above τ;
- the representative tie-breaks;
- an unknown subtype stops `split make`;
- `split make` refuses an unreviewed band pair or a `pages: null`;
- review reruns keep earlier decisions;
- the frozen trees are unchanged after every command.

The last task is a manual run on `EPA-HQ-OW-2023-0222.v1`: sweep, lead's threshold choice, review, headings and sections, make, verify, then commit the manifest.

## Alternatives considered
- **`datasketch`:** brings in NumPy and SciPy for a few hundred comments (spec decision 3).
- **Exact Jaccard on all pairs:** fine at 443 comments, but ADR 0008 names MinHash, and it won't scale to the post-gate docket. Exact Jaccard is still used for the pairs under review.
- **k-permutation MinHash:** too slow in pure Python on long attachments (see above).
- **`random.Random` for the split and the order:** works, but hash keys are simpler to reproduce and audit, since each decision depends only on the seed and an ID.
- **Stratified annotation order,** so a shortened holdout prefix keeps the strata balanced: the design (§3.2 step 4) asks for a seeded random order, so this isn't done. The prefix is still a random subset.
- **Must-link pairs** from the review: not in the spec. If the lead finds duplicates below τ, the fix is a lower threshold and another sweep.

## Risks
- **Estimate error near τ (about ±0.03):** the review band is ±0.10 and shows exact Jaccard, so borderline calls rest on exact scores.
- **Many small strata:** 4 × 2 × 4 × 2 dimensions can give strata of 1 or 2 clusters. AC-5 only binds strata of 5 or more, and the docket-wide share is exact.
- **The representative rule ignores cluster composition:** a cluster of identical "public" comments stays "individual" unless `duplicate_comments > 1`. This follows the spec; the manifest records each cluster's size, so it can be checked.
- **Section choice without a table of contents** relies on the lead reading titles in the PDF. The titles-only rule and the fallback keep it from being steered by content, and the note records how each choice was made.
- **The threshold is a judgment call:** the committed sweep report and review file make it auditable (ADR 0008 consequences).

## Needs your approval with this plan
1. **Bottom-k sketch** in place of FR-3's "number of permutations", with the FR-3 wording changed to "sketch size".
2. **Master seed `20261202`,** fixed now and never re-rolled.
3. **A review band of ±0.10** around τ, with `split make` refusing until every band pair has a decision.
4. **A committed sweep report** (`<freeze-id>.sweep.md`, IDs and scores only).
