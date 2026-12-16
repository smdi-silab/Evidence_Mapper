# Archived changes

Folders named `YYYY-MM-DD-NNN-name` (specs 001 to 008) come from before OpenSpec. They use the old format: `spec.md` (what and why, owned by the lead), `plan.md` (how) and `tasks.md` (the checklist). They have no `.openspec.yaml`, no delta specs and no `results.md`, and `openspec` and `scripts/check_gate_archive.py` skip them. The date is that of the last commit on `main` that touched the folder before it moved here.

They were moved with `git mv` on 2026-12-16 and their content wasn't changed, so `git log --follow` shows their full history. Because of that, a few relative links inside them still point to the old layout (`specs/NNN-name/`): links to `../../docs/...` and to sibling specs such as `../001-spike-foundation/` don't resolve from here. Read them against the old layout, or at a commit before the move.

Spec 009 (`specs/009-gate-scoring`) joins this folder after the lead's decision (its task T12, ADR 0028). Its final status edit is made before the move.

Changes archived by OpenSpec from now on have the usual OpenSpec layout.
