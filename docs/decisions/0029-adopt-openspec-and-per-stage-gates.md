# ADR 0029: Adopt OpenSpec and per-stage gates

- **Status:** Accepted (lead, 2026-12-16)
- **Date:** 2026-12-16
- **Register:** no register row covers the development process. Related: ADR 0002 (spike first, with one go / narrow / stop decision at the end), whose single end-of-spike gate this replaces for iteration 2; D-04 (work split), unchanged.

## Context
Specs 001 to 009 used a homegrown spec-driven process: `specs/NNN-name/` with `spec.md`, `plan.md` and `tasks.md`, created from `specs/_templates/`, and the rules in CLAUDE.md. The first feasibility spike ran as one pipeline with one gate at the end (ADR 0002, experiment design §8). Its gate report (spec 009) gives the rule outcome STOP / REFRAME. The lead's decision is pending (ADR 0028).

One gate at the end makes it hard to tell which stage failed, or to change one stage without rerunning everything. The next iteration tests feasibility one stage at a time instead, with a small gate per stage: G0 unit, G1 extraction, G2 attribution, G3 grouping, G4 retrieval, G5 relations (LLM baseline), G5b DeBERTa pair classifier, and G6 end-to-end.

Each gate needs the same pre-registration the spike had: metrics with numerators and denominators, thresholds, stop criteria and a fallback, all fixed before any scored run. The homegrown templates have no place for these, so each spec had to carry them in its own way.

## Decision
The lead decided to:
1. **Adopt OpenSpec** (2.4.1, standalone binary) for all new work. Each piece of work is a change in `openspec/changes/<name>/`. Capability specs in `openspec/specs/` describe how the system behaves now. They are not backfilled: each is created by the first change that touches it. The Claude Code skills are installed in the repo (`.agents/skills/`, linked from `.claude/skills/`).
2. **Make each stage gate one change under a project schema, `gate`.** Its artifacts, in order, are proposal → gate → specs → design → tasks → results.
   - `gate.md` holds the question, the inputs, the metrics with their numerators and denominators, thresholds, stop criteria, the fallback, minimum counts and floors, data, budget, what is frozen, and the decision the gate feeds.
   - `results.md` holds the runs, the measured metrics, a verdict per metric (experiment design §8.2), the gate decision and any deviations.
   - `gate` is the default schema in `openspec/config.yaml`. Non-gate changes use `--schema spec-driven`.
3. **Fix thresholds, stop criteria and the fallback in `gate.md` before the first scored run.** After that, they change only through a new ADR, named in `results.md`.
4. **Archive a gate change only with a gate decision in `results.md`.** OpenSpec's archive guidance is advisory, so CI enforces this with `scripts/check_gate_archive.py`, and CI also runs `openspec validate --all --strict`.
5. **Archive specs 001 to 008 unchanged** in `openspec/changes/archive/YYYY-MM-DD-NNN-name/`, moved with `git mv`. Spec 009 joins them after its T12 decision.
6. **Keep ADRs and the decision register in `docs/`.** The SiLab spec stays the project baseline and moves to `docs/Regulatory_Evidence_Mapper_SiLab_Spec.md`.

## Consequences
- **The artifact order puts pre-registration first.** Until `gate.md` exists, `openspec status` shows `specs` and `tasks` as blocked, and `results.md` comes after `tasks`. The CLI warns rather than refuses when an artifact is written out of order, so review still enforces the order.
- **The rules carry over:** the lead owns requirements and thresholds, and implementation stops when reality disagrees with the docs. They are now in CLAUDE.md's OpenSpec section and in the `context` and `rules` of `openspec/config.yaml`, which OpenSpec gives to every artifact.
- **A gate that only measures, with no behavior change, sets `skip_specs: true`.** Otherwise strict validation rejects a change with no spec deltas.
- **The process depends on an outside tool.** OpenSpec's schema commands are marked experimental, and their behavior may change between versions. Upgrades are deliberate: install a pinned version, run `openspec update` and `openspec schema validate gate`, then review the diff to the skills.
- **CI installs OpenSpec** before it can validate.
- **Some old links don't resolve.** A few relative links inside the archived specs still point to the old `specs/` layout, because their content is kept unchanged (see `openspec/changes/archive/README.md`).
- **Each gate is one more review point for the lead,** whose time is short. Gates are meant to be small.

## Alternatives considered
- **Keep the homegrown process and add a gate section to the spec template.** No new tool, but no enforced artifact order and no validation, and every spec would invent its own layout for the pre-registration.
- **Use OpenSpec's default `spec-driven` schema for gates,** with the pre-registration inside `design.md`. Simpler, but nothing would require a gate to be pre-registered, or ask for results after the runs.
- **Keep one gate at the end of iteration 2.** This repeats the spike's difficulty in tracing a failure to a stage.
