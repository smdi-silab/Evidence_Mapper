"""Dev score reports (spec 007 FR-12, AC-10; ADR 0022 item 9).

A report is written only to the gitignored `data/work/runs/<run-id>/`, as JSON (for rules and
analysis) and Markdown (for reading after holdout annotation ends). Its SHA-256 is added to
the committed run manifest. Adding a report name is allowed; changing the hash of one
already recorded is refused, so a released report can always be checked.

Terminal output names the run, the report path and its hash, never a score.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from evidence_mapper.runs.manifest import (
    RunManifestError,
    dump_manifest,
    load_manifest,
    manifest_path,
    run_work_dir,
)

BANNER = "Development only. Targets are Claude's annotations (ADR 0020). Never gate results."


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def render_markdown(title: str, scores: dict[str, Any]) -> str:
    body = json.dumps(scores, indent=2, sort_keys=True, default=str)
    return f"# {title}\n\n**{BANNER}**\n\n```json\n{body}\n```\n"


def write_report(data_dir: Path, run_id: str, name: str, scores: dict[str, Any]) -> dict[str, str]:
    """Write `<name>.json` and `<name>.md` to the run's work dir; return {file: sha256}."""
    out = run_work_dir(data_dir, run_id)
    out.mkdir(parents=True, exist_ok=True)
    payload = {"banner": BANNER, "run_id": run_id, "report": name, "scores": scores}
    texts = {
        f"{name}.json": json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n",
        f"{name}.md": render_markdown(f"{name}: {run_id}", scores),
    }
    hashes = {}
    for filename, text in texts.items():
        (out / filename).write_text(text, encoding="utf-8")
        hashes[filename] = _sha(text)
    return hashes


def attach_reports(data_dir: Path, run_id: str, hashes: dict[str, str]) -> Path:
    """Record report hashes in the committed manifest. Append-only."""
    manifest = load_manifest(data_dir, run_id)
    for name, sha in hashes.items():
        old = manifest.reports.get(name)
        if old is not None and old != sha:
            raise RunManifestError(
                f"Run {run_id} already records a different {name}; reports are never replaced"
            )
    manifest.reports = {**manifest.reports, **hashes}
    path = manifest_path(data_dir, run_id)
    path.write_text(dump_manifest(manifest), encoding="utf-8")
    return path


def summary_lines(data_dir: Path, run_id: str, hashes: dict[str, str]) -> list[str]:
    """What the terminal shows: the run, paths and hashes. No scores."""
    out = run_work_dir(data_dir, run_id)
    return [f"run {run_id}: report {out / name} sha256 {sha[:12]}" for name, sha in hashes.items()]
