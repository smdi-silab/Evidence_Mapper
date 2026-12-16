# Tasks 009: Gate scoring and the go / narrow / stop report

- **Spec:** [spec.md](spec.md) · **Plan:** [plan.md](plan.md)
- **Status:** Implemented; T12 (the lead's decision) pending

Work top to bottom, one task at a time. Tick each when done; commit after each task or small group.

## Build
- [x] **T1:** `evaluation/gate_inputs.py`: load and hash-check every input; `gate check` (covers FR-1, AC-1)
- [x] **T2:** `evaluation/uncertainty.py`: DEFF, n_eff, fallbacks, adjusted Wilson, bootstrap, concentration (covers FR-9, AC-5, AC-6)
- [x] **T3:** `evaluation/verdict.py`: §8.1 rows, readings, verdicts, §8.3 outcome (covers FR-10, FR-12, AC-7, AC-8)
- [x] **T4:** `evaluation/gate_scores.py`: extraction (both duplicate rules), canonicalization, retrieval, relationships, rarity (covers FR-2 to FR-6, AC-2 to AC-4)
- [x] **T5:** `gate_scores.py`: validity, stability, cost, scope, evidence, issue coverage (covers FR-7, FR-8)
- [x] **T6:** `run holdout c-p2`: C's P2 on the drawn pool, guarded, budget $1 (covers plan decision 4)
- [x] **T7:** `evaluation/judgments.py` and `docs/gate-judging-agent.md`: `gate judge-tasks`, `judge-import`, `review`, `judge-adopt`, `review-log` (covers FR-11, AC-11)
- [x] **T8:** `evaluation/gate_report.py`: `gate score` (scorecard, detail file), `gate report [--check]` with marker blocks and leak check (covers FR-13 to FR-16, AC-9, AC-10)

## Run
- [x] **T9:** C's P2 on the pool (estimate first; budget $1) *(done 2026-12-11 ahead of T7 and T8: estimate $0.1867, measured $0.1575, 258 calls)*
- [x] **T10:** Judging agent; import; **the lead reviews the "no" judgments**; adopt; log time
- [x] **T11:** `gate score`; `gate report`; Claude Code writes the prose, error taxonomy and draft recommendation
- [ ] **T12:** **The lead decides**; ADR 0028, register entry, report status line
- [x] **T13:** Docs: CLAUDE.md commands, `docs/architecture.md`, spec status

## Definition of done
- [x] AC-1 to AC-11 have passing tests
- [x] `ruff check`, `ruff format --check` and `pytest` pass
- [ ] ADR 0027 accepted (done 2026-12-11); ADR 0028 records the decision
- [x] Spec status set to Implemented
