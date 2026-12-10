"""The experiment design check every run makes (spec 007 FR-5, AC-5).

A run records the design's version, its last commit and its SHA-256, read as spec 005 reads
them (`split.manifest.git_info`). It refuses to start when the design file has uncommitted
changes, or when its Status line doesn't name a frozen version this code knows. A later
amendment (v1.1, ...) is recorded in an ADR and then added to `FROZEN_DESIGN_VERSIONS`.
"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel

from evidence_mapper.config import REPO_ROOT
from evidence_mapper.split.manifest import DESIGN_DOC, git_info

FROZEN_DESIGN_VERSIONS: tuple[str, ...] = ("v1",)

_STATUS = re.compile(r"^- \*\*Status:\*\* Frozen (v\d+(?:\.\d+)*)\b", re.MULTILINE)


class DesignRefusal(Exception):
    """The design isn't committed, or isn't a frozen version. Nothing was called."""


class DesignInfo(BaseModel):
    path: str = DESIGN_DOC
    version: str
    commit: str
    sha256: str


def design_version(text: str) -> str | None:
    m = _STATUS.search(text)
    return m.group(1) if m else None


def check_design(repo: Path = REPO_ROOT) -> DesignInfo:
    path = repo / DESIGN_DOC
    if not path.is_file():
        raise DesignRefusal(f"No experiment design at {DESIGN_DOC}")
    git = git_info(repo)
    if git.design_dirty:
        raise DesignRefusal(f"{DESIGN_DOC} has uncommitted changes: commit it first")
    if not git.design_commit or not git.design_sha256:
        raise DesignRefusal(f"{DESIGN_DOC} isn't committed")
    version = design_version(path.read_text(encoding="utf-8"))
    if version not in FROZEN_DESIGN_VERSIONS:
        raise DesignRefusal(
            f"{DESIGN_DOC} is {version or 'not frozen'}; runs need a frozen version "
            f"({', '.join(FROZEN_DESIGN_VERSIONS)})"
        )
    return DesignInfo(version=version, commit=git.design_commit, sha256=git.design_sha256)
