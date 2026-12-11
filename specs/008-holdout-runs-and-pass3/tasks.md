# Tasks 008: Holdout variant runs and pass 3

Work in order. Tick each when done; commit after each task or small group.

## Build
- [x] **T1:** `runs/holdout.py`: `HoldoutSelection`, `check_holdout_run` (frozen, used files, design, clean tree), `HoldoutContext` (covers FR-1, AC-1, AC-2)
- [x] **T2:** ~~plumbing in the dev stage runners~~ *(replaced during T1: the holdout path calls the lower-level functions and changes no dev code; drift test `test_real_frozen_configuration_holds`)* (covers FR-1)
- [x] **T3:** `budget.v2.json` (holdout phase, once approved) and the budget gate for holdout runs (covers FR-1, AC-3)
- [x] **T4:** `runs/chain.py`: E1 → items → Q/merge → propositions → retrieval (both modes, K grid) → P2/P1; W for B; model-size ablation guard (covers FR-2)
- [x] **T5:** `run holdout {estimate,c,b-w,a,ablation-1,ablation-4}` commands and `holdout-step7.json` summary (covers FR-1, FR-2)
- [x] **T6:** `annotate/pool.py`: AM-02 mapping, strata S1 to S5, caps for N = 20, seeds, S1 stop, `pool.json` (covers FR-3, FR-4, AC-4, AC-5)
- [x] **T7:** `run holdout b-p1` on the drawn pool (covers FR-2, Open question 1)
- [x] **T8:** `annotate pass3-tasks` (blind tasks, keymap, second-reading file) and `docs/pass3-labeling-agent.md` (covers FR-5, AC-6)
- [x] **T9:** `annotate pass3-import` (covers FR-6, AC-7)
- [x] **T10:** `annotate review-pairs`, `pass3-adopt`, `pass3-log` and `timing` *(changed during T10: see plan §5)* (covers FR-7, FR-8, AC-8, AC-9, Open question 4)

## Run (Bedrock costs; each step prints its estimate first)
- [x] **T11:** Step 7 runs: C × 3, B (W), A, ablations 1 to 4 (lead-approved budget)
- [x] **T12:** Build the pool; B's P1 on it
- [ ] **T13:** Labeling agents (pool and second reading); import both
- [ ] **T14:** Lead reviews positives; apply; adopt; log review time
- [ ] **T15:** Docs: CLAUDE.md commands, `annotation-setup.md`, register status, contamination log entry for the run
