# ADR 0022: Holdout annotation by one person in parallel, stopping points, and a stratified pass 3 pool with weighted rates

- **Status:** Accepted
- **Date:** 2026-12-08
- **Register:** AM-03, AM-04, AM-05, AM-06, AM-11, A-05; experiment design v0.3 §3.3, §4, §5.3, §6.2, §6.3, §8.1 and §10 items 9 to 16; related to ADRs 0019, 0020, 0021

## Context
ADR 0019 made the lead the only holdout annotator, working as time allows and in parallel with development, and left annotation time unmeasured. ADR 0021 capped dev pass 3 and noted that the design's holdout pool estimate looked several times too low. Experiment design v0.2 still assumed two holdout annotators with adjudication, a dual-labeled κ sample, sequential holdout annotation (§10 item 3, option a), about 150 holdout occurrences and a 400 to 600 pair pass 3.

The `dev30` set (Claude annotations, development only, ADR 0020) measured what v0.2 had assumed:
- 362 occurrences in 33.54 page-equivalents, 10.8 per page-equivalent, against v0.2's assumed 1.2.
- 349 groups, 6 of them with more than one member.
- A pass 3 pool of 5,491 cross-comment pairs before cross-issue claim pairs.
- 2 conflicts in 400 labeled pairs, one in the recommendation stratum and one in the within-issue claim stratum.

From split and freeze metadata alone, the first 100 holdout clusters come to 89.5 page-equivalents and are projected to hold about 800 to 1,350 occurrences. That is about 27 to 72 hours for one person, and a pass 3 pool of tens of thousands of pairs. Experiment design v0.3 (Claude in chat, D-04) proposed eight changes to handle this.

## Decision
The lead confirmed experiment design v0.3 §10 items 9 to 16 on 2026-12-08:

9. **Parallel holdout annotation** (§3.3 option b, replacing §10 item 3): after reading any holdout comment, the lead doesn't review dev model output, approve prompt or threshold changes on the basis of output, or suggest prompt changes. Process approvals and config freezes are still allowed. Exceptions go in the contamination log.
10. **Self-check instead of adjudication between people** (§4):
    - At the end of passes 2 and 3, the lead re-reads every multi-member group and every pair labeled as a conflict or `EQUIVALENT`, and records each change with its reason.
    - 50 seeded pass 3 pairs are labeled a second time, blind, at least two days after the first labeling. The result is reported as "same annotator, two readings", never as agreement between people.
11. **Pre-registered stopping points** (§4): a floor of 30 clusters, a target of 75 and a ceiling of 100, taken in split order.
    - After the batch that reaches order 20, Claude (chat) re-projects the time needed from measured rates.
    - The lead then picks a stop from time alone and records it. The pick can be lowered later but never raised.
    - No model output or score informs the choice.
12. **Stratified holdout pass 3 pool** (§5.3.2):
    - S1 holds variant C's predicted merges and conflicts plus flagged pairs, labeled exhaustively. If S1 is larger than 400 pairs, work stops for a decision.
    - S2 holds other variants' predictions (up to 100), S3 retrieval candidates by rank band (up to 200), S4 within-issue pairs by kind (up to 250), and S5 a cross-issue sample (50, never weighted into a rate).
    - Same-comment pairs are dropped. Each pair belongs to one stratum. Seeds, pools and draws are recorded.
    - The lead labels every pair alone, blind to variant and stratum. Claude never labels holdout pairs.
13. **Weighted rates** (§6.2, §6.3): recall-type rates weight each labeled pair by its stratum's pool ÷ drawn.
    - C's gate precisions come from S1 and stay exact.
    - The dependence-adjusted variance is extended to weights, with fallbacks fixed in advance.
    - Every weighted rate is reported with its raw and weighted numerator and denominator.
14. **Distinct-unit floors** (§8.1): kept unchanged. The one window to revise them is closed.
15. **Conflict counting unit** (§5.3.2, §8.1): AM-05's "≥ 30 genuine conflicts" counts labeled group pairs, never expanded occurrence pairs or weighted estimates. Every §8.1 minimum counts raw labeled items.
16. **Annotation-time assumptions** (§4), until the first holdout batch measures real times:
    - Pass 1: 2 minutes per page-equivalent, plus 1 to 2 minutes per occurrence.
    - Pass 2: 0.25 to 0.5 minutes per occurrence.
    - Pass 3: 0.5 to 1 minute per pair.

## Consequences
- **Holdout annotation can start once the design is frozen as v1,** alongside step 5. The lead must keep to item 9's restriction from the first holdout comment read.
- **Fewer conflicts than AM-05 asks for is the expected outcome.** At dev30's rate, the sampled strata would hold about 3 conflicts. Unless C predicts many genuine conflicts, direct-conflict precision will likely be DIRECTIONAL. It can still FAIL. The gate report adds how rare conflicts were, as a finding (§8.1).
- **Recall-type rates are estimates from a stratified sample.** The gate report labels them so and gives each stratum's pool and draw.
- **The gate report states** that the reference labels come from one person, with no adjudication between people and no holdout κ (§9).
- **New pipeline code is needed** for the holdout pool, the strata, the weights and the weighted variance. It needs a spec (or an amendment to spec 006 FR-7) before it is built.
- **The self-check re-reads only positive labels.** It can remove wrong positives but can't find missed ones, so any error it leaves runs in one direction. Watch this when interpreting recall.

## Alternatives considered
- **Keep sequential holdout annotation (option a):** safer against contamination, but it delays the gate until step 5 is frozen, and the lead is the only annotator.
- **Label every within-issue pair:** about 17,000 to 47,000 pairs, far beyond what one person can label.
- **A larger pass 3 budget to reach 30 conflicts by sampling:** about 6,000 pairs at dev30's 0.5% rate, 7.5 times the chosen budget.
- **Count conflicts as expanded occurrence pairs:** one docket-wide disagreement would meet the minimum and add no information.
- **Claude as a second holdout reader:** declined in ADR 0019 because of MI-04 and AM-06.
