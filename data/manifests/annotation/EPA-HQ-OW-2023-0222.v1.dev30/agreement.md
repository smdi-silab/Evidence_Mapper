# Agreement report: EPA-HQ-OW-2023-0222.v1.dev30

> **Development pilot (register task 10).** Agreement here is a check before scaling annotation (AM-03, design §7). It never counts toward the gate (MI-04, SiLab §7.8). IDs and numbers only (SP-01).

## Inputs

- **Split:** `EPA-HQ-OW-2023-0222.v1.split1` (freeze `EPA-HQ-OW-2023-0222.v1`)
- **Rubric:** v1, SHA-256 `e9849daa0bdc45f990d00318be07b9905fb521738e80111af51d3568bff4c039`
- **Issue list:** v1, SHA-256 `1b62d885c5d6fd66b2c75eb911b04fa930ca9ef6b4b7d74271d9ee9e9cdb13b1`
- **Comments (30):** `EPA-HQ-OW-2023-0222-0436`, `EPA-HQ-OW-2023-0222-0579`, `EPA-HQ-OW-2023-0222-0533`, `EPA-HQ-OW-2023-0222-0650`, `EPA-HQ-OW-2023-0222-0601`, `EPA-HQ-OW-2023-0222-0381`, `EPA-HQ-OW-2023-0222-0477`, `EPA-HQ-OW-2023-0222-0397`, `EPA-HQ-OW-2023-0222-0288`, `EPA-HQ-OW-2023-0222-0637`, `EPA-HQ-OW-2023-0222-0684`, `EPA-HQ-OW-2023-0222-0521`, `EPA-HQ-OW-2023-0222-0609`, `EPA-HQ-OW-2023-0222-0329`, `EPA-HQ-OW-2023-0222-0585`, `EPA-HQ-OW-2023-0222-0704`, `EPA-HQ-OW-2023-0222-0425`, `EPA-HQ-OW-2023-0222-0616`, `EPA-HQ-OW-2023-0222-0623`, `EPA-HQ-OW-2023-0222-0680`, `EPA-HQ-OW-2023-0222-0621`, `EPA-HQ-OW-2023-0222-0338`, `EPA-HQ-OW-2023-0222-0632`, `EPA-HQ-OW-2023-0222-0410`, `EPA-HQ-OW-2023-0222-0567`, `EPA-HQ-OW-2023-0222-0527`, `EPA-HQ-OW-2023-0222-0544`, `EPA-HQ-OW-2023-0222-0545`, `EPA-HQ-OW-2023-0222-0313`, `EPA-HQ-OW-2023-0222-0412`
- **Tool:** evidence-mapper 0.1.0

## Pass 1: occurrences

Annotator A: `claude-opus` (387 occurrences); annotator B: `claude-sonnet` (307). Matching: AM-02 (design §6.1), token Jaccard ≥ 0.5 or containment ≥ 30%, one-to-one assignment maximizing total Jaccard, within each comment.

| Measure | Value | Threshold | Status |
|---|---|---|---|
| Span F1, all | 578/694 = 0.833 | ≥ 0.70 | at or above |
| Span F1, claims (matched within kind) | 400/506 = 0.791 | — | — |
| Span F1, recommendations (matched within kind) | 168/188 = 0.894 | — | — |
| Kind agreement (matched pairs) | 284/289 = 0.983 | — | — |
| Evidence status agreement (matched pairs) | 277/289 = 0.958 | — | — |
| Evidence status κ (four-way) | 0.866 (95% CI 0.794 to 0.939; n = 289) | — | — |
| Primary issue agreement (matched pairs) | 228/289 = 0.789 | — | — |

### Disagreements

With A as the reference: a *merge* is one B occurrence that is a candidate for two or more A occurrences; a *split* is one A occurrence with two or more B candidates (design §6.1).

| Type | Count | By comment |
|---|---|---|
| Only A | 98 | `EPA-HQ-OW-2023-0222-0288` 7, `EPA-HQ-OW-2023-0222-0313` 59, `EPA-HQ-OW-2023-0222-0329` 2, `EPA-HQ-OW-2023-0222-0338` 22, `EPA-HQ-OW-2023-0222-0397` 1, `EPA-HQ-OW-2023-0222-0545` 2, `EPA-HQ-OW-2023-0222-0567` 1, `EPA-HQ-OW-2023-0222-0585` 1, `EPA-HQ-OW-2023-0222-0616` 2, `EPA-HQ-OW-2023-0222-0704` 1 |
| Only B | 18 | `EPA-HQ-OW-2023-0222-0288` 1, `EPA-HQ-OW-2023-0222-0329` 4, `EPA-HQ-OW-2023-0222-0338` 7, `EPA-HQ-OW-2023-0222-0521` 1, `EPA-HQ-OW-2023-0222-0544` 1, `EPA-HQ-OW-2023-0222-0567` 1, `EPA-HQ-OW-2023-0222-0585` 1, `EPA-HQ-OW-2023-0222-0621` 1, `EPA-HQ-OW-2023-0222-0650` 1 |
| Merge | 16 | `EPA-HQ-OW-2023-0222-0288` 2, `EPA-HQ-OW-2023-0222-0313` 3, `EPA-HQ-OW-2023-0222-0338` 8, `EPA-HQ-OW-2023-0222-0545` 1, `EPA-HQ-OW-2023-0222-0616` 1, `EPA-HQ-OW-2023-0222-0704` 1 |
| Split | 1 | `EPA-HQ-OW-2023-0222-0521` 1 |

- **Only A:** `occ_3f2543b31e424068` (EPA-HQ-OW-2023-0222-0288), `occ_405f1736e484c560` (EPA-HQ-OW-2023-0222-0288), `occ_61fa1a6f970346b2` (EPA-HQ-OW-2023-0222-0288), `occ_64616278d8b7962e` (EPA-HQ-OW-2023-0222-0288), `occ_e8c56eaded0bebb2` (EPA-HQ-OW-2023-0222-0288), `occ_e98d0b3e7397f2d8` (EPA-HQ-OW-2023-0222-0288), `occ_f0f3bbeec54906af` (EPA-HQ-OW-2023-0222-0288), `occ_00d3d2864288901d` (EPA-HQ-OW-2023-0222-0313), `occ_03abed8e988c0a49` (EPA-HQ-OW-2023-0222-0313), `occ_05ec60455e4e6e52` (EPA-HQ-OW-2023-0222-0313), `occ_0c54d8ab240e93a7` (EPA-HQ-OW-2023-0222-0313), `occ_0f2f53d4f32f792a` (EPA-HQ-OW-2023-0222-0313), `occ_10f47cf359eef3f7` (EPA-HQ-OW-2023-0222-0313), `occ_1a0a8384b4310edf` (EPA-HQ-OW-2023-0222-0313), `occ_1cef5184182cef66` (EPA-HQ-OW-2023-0222-0313), `occ_209255f886af2757` (EPA-HQ-OW-2023-0222-0313), `occ_2135e56b9e072277` (EPA-HQ-OW-2023-0222-0313), `occ_261f2adccc45fc38` (EPA-HQ-OW-2023-0222-0313), `occ_2ab1086caf166bb7` (EPA-HQ-OW-2023-0222-0313), `occ_3403b3704d4d491a` (EPA-HQ-OW-2023-0222-0313), `occ_380ba08d42b81c31` (EPA-HQ-OW-2023-0222-0313), `occ_39f9a4f567ffdd4c` (EPA-HQ-OW-2023-0222-0313), `occ_3aa28a7fb8c1435d` (EPA-HQ-OW-2023-0222-0313), `occ_4672c7f8b00e7573` (EPA-HQ-OW-2023-0222-0313), `occ_4c8373f85f824951` (EPA-HQ-OW-2023-0222-0313), `occ_4fe498bf49453c2c` (EPA-HQ-OW-2023-0222-0313), `occ_50170fe822cc1281` (EPA-HQ-OW-2023-0222-0313), `occ_512b8a604d66f9df` (EPA-HQ-OW-2023-0222-0313), `occ_544a1c45a9e285c9` (EPA-HQ-OW-2023-0222-0313), `occ_57431d86b4edde9f` (EPA-HQ-OW-2023-0222-0313), `occ_5860f2b7ebeac7d6` (EPA-HQ-OW-2023-0222-0313), `occ_5d5373bbaf64b3cf` (EPA-HQ-OW-2023-0222-0313), `occ_685e0d6d078a6543` (EPA-HQ-OW-2023-0222-0313), `occ_6d57e478f8d74314` (EPA-HQ-OW-2023-0222-0313), `occ_71c50ec0889ee4fc` (EPA-HQ-OW-2023-0222-0313), `occ_763d656703c481ea` (EPA-HQ-OW-2023-0222-0313), `occ_7c87653e4b63e2a4` (EPA-HQ-OW-2023-0222-0313), `occ_818ac8e5fb24a848` (EPA-HQ-OW-2023-0222-0313), `occ_8502487c1a7dab95` (EPA-HQ-OW-2023-0222-0313), `occ_8620a4e537e67538` (EPA-HQ-OW-2023-0222-0313), `occ_86b47df2fdad542d` (EPA-HQ-OW-2023-0222-0313), `occ_8cf3437779e2684b` (EPA-HQ-OW-2023-0222-0313), `occ_924ad40eb56177ea` (EPA-HQ-OW-2023-0222-0313), `occ_9920be30283cec3e` (EPA-HQ-OW-2023-0222-0313), `occ_9c5f6d2d5dc3815d` (EPA-HQ-OW-2023-0222-0313), `occ_aeab70055528ed90` (EPA-HQ-OW-2023-0222-0313), `occ_b72ed05a40df5cc8` (EPA-HQ-OW-2023-0222-0313), `occ_b8f9679e3b7297ad` (EPA-HQ-OW-2023-0222-0313), `occ_ba5117e72d47b40c` (EPA-HQ-OW-2023-0222-0313), `occ_ba77ec71c374f1de` (EPA-HQ-OW-2023-0222-0313), `occ_be831f7686706bc7` (EPA-HQ-OW-2023-0222-0313), `occ_c8af4457670dc02d` (EPA-HQ-OW-2023-0222-0313), `occ_ca12d64f68a59cd2` (EPA-HQ-OW-2023-0222-0313), `occ_cb8d74cdb05e5476` (EPA-HQ-OW-2023-0222-0313), `occ_d29e32111dbccb49` (EPA-HQ-OW-2023-0222-0313), `occ_d2dcb5d9e6276730` (EPA-HQ-OW-2023-0222-0313), `occ_d332069691d5beae` (EPA-HQ-OW-2023-0222-0313), `occ_daff74b9387b5689` (EPA-HQ-OW-2023-0222-0313), `occ_db30faabd75bb966` (EPA-HQ-OW-2023-0222-0313), `occ_db666378f898b3bf` (EPA-HQ-OW-2023-0222-0313), `occ_e15552aa5d6a455b` (EPA-HQ-OW-2023-0222-0313), `occ_e766e716825ba821` (EPA-HQ-OW-2023-0222-0313), `occ_e9274b72aa524b72` (EPA-HQ-OW-2023-0222-0313), `occ_f11003c881c6e1cf` (EPA-HQ-OW-2023-0222-0313), `occ_f667c291c2b83501` (EPA-HQ-OW-2023-0222-0313), `occ_faaf27f0c4d51eb5` (EPA-HQ-OW-2023-0222-0313), `occ_36c980750cbf7f02` (EPA-HQ-OW-2023-0222-0329), `occ_6292bfe96ccba895` (EPA-HQ-OW-2023-0222-0329), `occ_1a570f66831f9e27` (EPA-HQ-OW-2023-0222-0338), `occ_21818fdd1aa8b2d2` (EPA-HQ-OW-2023-0222-0338), `occ_2480d1ad1132dea4` (EPA-HQ-OW-2023-0222-0338), `occ_2f04719a0bade133` (EPA-HQ-OW-2023-0222-0338), `occ_31fd80e528a77a86` (EPA-HQ-OW-2023-0222-0338), `occ_428cc53a6f2087da` (EPA-HQ-OW-2023-0222-0338), `occ_575ec1922556539b` (EPA-HQ-OW-2023-0222-0338), `occ_6ea8f349cf5999b4` (EPA-HQ-OW-2023-0222-0338), `occ_894961ebd1874710` (EPA-HQ-OW-2023-0222-0338), `occ_a8858432257ef1ff` (EPA-HQ-OW-2023-0222-0338), `occ_accca3df557d4e58` (EPA-HQ-OW-2023-0222-0338), `occ_b782ce17494b8cb3` (EPA-HQ-OW-2023-0222-0338), `occ_c95e64582887119c` (EPA-HQ-OW-2023-0222-0338), `occ_ca42eed2cdce1338` (EPA-HQ-OW-2023-0222-0338), `occ_cc378f236b1a1655` (EPA-HQ-OW-2023-0222-0338), `occ_cf60bb24120aecd9` (EPA-HQ-OW-2023-0222-0338), `occ_e0728f65ef571974` (EPA-HQ-OW-2023-0222-0338), `occ_e5504543821897d9` (EPA-HQ-OW-2023-0222-0338), `occ_e639f57d8e2c4733` (EPA-HQ-OW-2023-0222-0338), `occ_eb1d7f333a5d8e29` (EPA-HQ-OW-2023-0222-0338), `occ_f1d5f0423acb62aa` (EPA-HQ-OW-2023-0222-0338), `occ_fc3b6597f1fb52c9` (EPA-HQ-OW-2023-0222-0338), `occ_8d66337a9ea8de91` (EPA-HQ-OW-2023-0222-0397), `occ_1bc9cb9c82249adf` (EPA-HQ-OW-2023-0222-0545), `occ_49b0cb86ec75f2a7` (EPA-HQ-OW-2023-0222-0545), `occ_7fe468b5007b92a2` (EPA-HQ-OW-2023-0222-0567), `occ_67bf98292349a010` (EPA-HQ-OW-2023-0222-0585), `occ_ed5a7c913f4e6d1f` (EPA-HQ-OW-2023-0222-0616), `occ_f7116a23b31200bc` (EPA-HQ-OW-2023-0222-0616), `occ_bf213e95274fc17a` (EPA-HQ-OW-2023-0222-0704)
- **Only B:** `occ_55828518fbd0a532` (EPA-HQ-OW-2023-0222-0288), `occ_3d71cd5a865dcdb1` (EPA-HQ-OW-2023-0222-0329), `occ_6213e7f65ac41fb5` (EPA-HQ-OW-2023-0222-0329), `occ_6d329e5e96736da0` (EPA-HQ-OW-2023-0222-0329), `occ_ed3c8c9db54127a1` (EPA-HQ-OW-2023-0222-0329), `occ_377cae43ae10a874` (EPA-HQ-OW-2023-0222-0338), `occ_42165977a2b570e4` (EPA-HQ-OW-2023-0222-0338), `occ_59b454a35d81cd1f` (EPA-HQ-OW-2023-0222-0338), `occ_666e9699eea345dc` (EPA-HQ-OW-2023-0222-0338), `occ_a31933902f6e483d` (EPA-HQ-OW-2023-0222-0338), `occ_c28fa01ac2c477cf` (EPA-HQ-OW-2023-0222-0338), `occ_e593e5fa7e5779cf` (EPA-HQ-OW-2023-0222-0338), `occ_d9d8032e52100f62` (EPA-HQ-OW-2023-0222-0521), `occ_d03417406b2aa713` (EPA-HQ-OW-2023-0222-0544), `occ_7c2b417912141963` (EPA-HQ-OW-2023-0222-0567), `occ_66ff7f9dd112eedf` (EPA-HQ-OW-2023-0222-0585), `occ_33ec69aa84ec6619` (EPA-HQ-OW-2023-0222-0621), `occ_cd8a359729e26add` (EPA-HQ-OW-2023-0222-0650)
- **Merge:** `occ_ab9806fa3847c136` (EPA-HQ-OW-2023-0222-0288), `occ_d8d9fc84c6e087e5` (EPA-HQ-OW-2023-0222-0288), `occ_cf21d8a3f0528b47` (EPA-HQ-OW-2023-0222-0313), `occ_d5964187b4840cc9` (EPA-HQ-OW-2023-0222-0313), `occ_e8e2702766468dae` (EPA-HQ-OW-2023-0222-0313), `occ_49b9372bb6f8b8de` (EPA-HQ-OW-2023-0222-0338), `occ_66058d4127a64362` (EPA-HQ-OW-2023-0222-0338), `occ_8ed6a52cad351d2a` (EPA-HQ-OW-2023-0222-0338), `occ_c2c3af1af21b1634` (EPA-HQ-OW-2023-0222-0338), `occ_e1c45913d754e8e1` (EPA-HQ-OW-2023-0222-0338), `occ_e7448288a79a7abc` (EPA-HQ-OW-2023-0222-0338), `occ_f2b2ae83d07f07cb` (EPA-HQ-OW-2023-0222-0338), `occ_fc7716bd2036a711` (EPA-HQ-OW-2023-0222-0338), `occ_e5f95e93a63d8846` (EPA-HQ-OW-2023-0222-0545), `occ_a7aa47d340460f89` (EPA-HQ-OW-2023-0222-0616), `occ_e70214b1be7a6f32` (EPA-HQ-OW-2023-0222-0704)
- **Split:** `occ_1c197333831ccd1c` (EPA-HQ-OW-2023-0222-0521)
- **Matched by containment only:** 6 of 289

## Adjudication

- Items: 599 (base 289, evidence_status 12, issue_primary 61, issue_secondary 55, keep 116, kind 5, span 61)
- Decided by: claude-code 310, default 289
- Unmatched occurrences kept: 73; dropped: 43
- Indeterminate items: 0
- Adjudicated occurrences: 362
- Adjudication file SHA-256: `bd56d663410278ea734dccfd3eee666d877cb7d806ff2027be09570fe137cfdf`

## Pass 2: groups

- Reviewed groups: 349

## Pass 3: pair labels

Pairs labeled by both: 400 (cross_issue_recommendation 173, random_cross_issue 10, within_issue 217); labeled by one only: 0. Distinct groups touched: 262.

| Measure | Value | Threshold | Status |
|---|---|---|---|
| κ, six labels | 0.698 (95% CI 0.585 to 0.810; n = 400) | ≥ 0.6 | at or above |
| κ, collapsed (conflict / compatible / other) | 0.698 (95% CI 0.585 to 0.810; n = 400) | — | — |
| Raw agreement, six labels | 376/400 = 0.940 | — | — |
| Raw agreement, collapsed | 376/400 = 0.940 | — | — |

Method: Cohen's kappa; 95% interval from the large-sample SE of Fleiss, Cohen and Everitt (1969), kappa ± 1.96·SE, clipped to [−1, 1]. Pairs share groups, so they aren't independent (AM-11): the interval is too narrow.

Confusion matrix (six labels; rows A, columns B):

| A \ B | EQUIVALENT | DIRECT_CONFLICT | PARTIAL_OR_QUALIFIED_CONFLICT | RELATED_COMPATIBLE | UNRELATED | INDETERMINATE |
|---|---|---|---|---|---|---|
| EQUIVALENT | 0 | 0 | 0 | 0 | 0 | 0 |
| DIRECT_CONFLICT | 0 | 2 | 0 | 0 | 0 | 0 |
| PARTIAL_OR_QUALIFIED_CONFLICT | 0 | 0 | 0 | 0 | 0 | 0 |
| RELATED_COMPATIBLE | 0 | 0 | 0 | 30 | 1 | 0 |
| UNRELATED | 0 | 0 | 0 | 23 | 344 | 0 |
| INDETERMINATE | 0 | 0 | 0 | 0 | 0 | 0 |

## Timing (assumption A-05)

From Label Studio's `lead_time` (seconds with the task open; may include idle time). Page-equivalent: 2,900 characters of page text, headers excluded.

| Annotator | Pass | Tasks | Minutes | Page-equivalents | Minutes per page | Minutes per task | Edited after submission | No lead time |
|---|---|---|---|---|---|---|---|---|
| `claude-opus` | 1 | 30 | none recorded | 33.54 | undefined | undefined | 0 | 30 |
| `claude-opus` | 3 | 400 | none recorded | 62.63 | undefined | undefined | 0 | 400 |
| `claude-sonnet` | 1 | 30 | none recorded | 33.54 | undefined | undefined | 0 | 30 |
| `claude-sonnet` | 3 | 400 | none recorded | 62.63 | undefined | undefined | 0 | 400 |
