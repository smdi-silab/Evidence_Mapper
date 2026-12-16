#!/usr/bin/env python3
"""Fail if an archived OpenSpec change that uses the gate schema has no gate decision.

OpenSpec's archive guidance is advisory, so CI runs this check. For every folder in
openspec/changes/archive/ that has a .openspec.yaml (pre-OpenSpec specs have none and
are skipped), the change's schema is read from that file, falling back to the default
in openspec/config.yaml. A gate change passes only if results.md exists and has a
"## Gate decision" section with text in it (HTML comments don't count).

Usage: python3 scripts/check_gate_archive.py [repo-root]
Standard library only, so it runs without the pipeline environment.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SCHEMA_LINE = re.compile(r"^schema:\s*['\"]?([\w-]+)['\"]?\s*(?:#.*)?$", re.MULTILINE)
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def read_schema(path: Path) -> str | None:
    """The top-level `schema:` value of a small YAML file, or None."""
    if not path.is_file():
        return None
    match = SCHEMA_LINE.search(path.read_text(encoding="utf-8"))
    return match.group(1) if match else None


def gate_decision_text(results: Path) -> str:
    """The text under the 'Gate decision' heading, without HTML comments."""
    lines = results.read_text(encoding="utf-8").splitlines()
    body: list[str] = []
    level = 0
    for line in lines:
        heading = HEADING.match(line)
        if level:
            if heading and len(heading.group(1)) <= level:
                break
            body.append(line)
        elif heading and heading.group(2).strip().lower() == "gate decision":
            level = len(heading.group(1))
    return COMMENT.sub("", "\n".join(body)).strip()


def check(root: Path) -> list[str]:
    """Return one problem per archived gate change that lacks a gate decision."""
    default = read_schema(root / "openspec" / "config.yaml") or "spec-driven"
    archive = root / "openspec" / "changes" / "archive"
    problems: list[str] = []
    if not archive.is_dir():
        return problems
    for change in sorted(p for p in archive.iterdir() if p.is_dir()):
        meta = change / ".openspec.yaml"
        if not meta.is_file():
            continue  # pre-OpenSpec spec, or not an OpenSpec change
        if (read_schema(meta) or default) != "gate":
            continue
        results = change / "results.md"
        if not results.is_file():
            problems.append(f"{change.name}: gate change archived without results.md")
        elif not gate_decision_text(results):
            problems.append(f"{change.name}: results.md has no filled-in 'Gate decision' section")
    return problems


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent
    problems = check(root)
    for problem in problems:
        print(f"FAIL {problem}")
    if problems:
        return 1
    print("OK: every archived gate change has a gate decision")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
