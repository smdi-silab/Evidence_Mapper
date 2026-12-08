"""Inputs and paths for annotation (spec 006).

- The issue list (TX-05): `data/manifests/issues/issues.<version>.json`, committed, holding
  `{version, source, issues: [{id, label, definition}]}`. `UNMAPPED` is always available and may
  not be defined in the file.
- The rubric: only its version (from the `Status:` line) and its SHA-256 are read.
- A *set* names one batch of annotated comments: `<freeze-id>.<name>`, for example
  `EPA-HQ-OW-2023-0222.v1.task10`.

Paths: committed outputs (IDs, hashes, numbers) under data/manifests/annotation/<set-id>/;
local files with comment text under data/work/annotation/<set-id>/; annotation records under
data/annotations/dev/<set-id>/, or data/annotations/holdout/<set-id>/ for the holdout set.
The latter two are gitignored (data/*).

Holdout (FR-12 to FR-18, amendment 2026-12-08): the set named `holdout` (set ID
`<freeze-id>.holdout`) is the holdout set; every other set is a dev set. `is_holdout` decides,
and `refuse_holdout` / `require_holdout` guard the commands that serve only one side.
"""

import re
from pathlib import Path

from pydantic import BaseModel, Field, field_validator

from evidence_mapper.annotate.models import UNMAPPED
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.split.text import SplitInputError, sha256_file

RUBRIC_PATH = REPO_ROOT / "docs" / "annotation-rubric.md"
ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9_.-]*$"
SET_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")
HOLDOUT_SET_NAME = "holdout"


class AnnotateError(SplitInputError):
    """An annotation input is missing, inconsistent or refused. Messages hold IDs only."""


class Issue(BaseModel):
    id: str = Field(pattern=ID_PATTERN)
    label: str = Field(min_length=1)
    definition: str = ""


class IssueList(BaseModel):
    version: str = Field(pattern=r"^v\d+(\.\d+)*$")
    source: str
    issues: list[Issue] = Field(min_length=1)
    sha256: str = ""

    @field_validator("issues")
    @classmethod
    def _unique(cls, issues: list[Issue]) -> list[Issue]:
        ids = [i.id for i in issues]
        if len(set(ids)) != len(ids):
            raise ValueError("issue IDs must be unique")
        if UNMAPPED in ids:
            raise ValueError(f"{UNMAPPED} is always available; don't define it")
        return issues

    def choices(self) -> list[str]:
        """Every value an occurrence may carry as its issue, `UNMAPPED` last."""
        return [i.id for i in self.issues] + [UNMAPPED]


def load_issue_list(path: Path) -> IssueList:
    if not path.is_file():
        raise AnnotateError(f"No issue list at {path}")
    try:
        issues = IssueList.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as err:
        raise AnnotateError(f"Issue list {path.name} is invalid: {err}") from None
    expected = f"issues.{issues.version}.json"
    if path.name != expected:
        raise AnnotateError(f"Issue list {issues.version} must be in a file named {expected}")
    return issues.model_copy(update={"sha256": sha256_file(path)})


class RubricInfo(BaseModel):
    version: str
    sha256: str


def rubric_info(path: Path | None = None) -> RubricInfo:
    """The rubric's version, from its `Status:` line (for example `Draft v0.1` -> `v0.1`).
    `RUBRIC_PATH` is read at call time, so tests can point it at a copy."""
    path = path or RUBRIC_PATH
    if not path.is_file():
        raise AnnotateError(f"No rubric at {path}")
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("- **Status:**"):
            m = re.search(r"\bv(\d+(?:\.\d+)*)\b", line)
            if m:
                return RubricInfo(version=f"v{m.group(1)}", sha256=sha256_file(path))
    raise AnnotateError(f"No version in the Status line of {path.name}")


def set_id(freeze_id: str, name: str) -> str:
    if not SET_NAME_PATTERN.match(name):
        raise AnnotateError(f"Set name {name!r} must be lowercase letters, digits and hyphens")
    return f"{freeze_id}.{name}"


def is_holdout(set_id: str) -> bool:
    """True for the holdout set, `<freeze-id>.holdout` (FR-12)."""
    return set_id.rsplit(".", 1)[-1] == HOLDOUT_SET_NAME


def refuse_holdout(set_id: str, command: str) -> None:
    """Dev-only commands refuse the holdout set (FR-17)."""
    if is_holdout(set_id):
        raise AnnotateError(f"`annotate {command}` is for dev sets only; {set_id} is the holdout")


def require_holdout(set_id: str, command: str) -> None:
    """Holdout-only commands refuse dev sets (FR-12)."""
    if not is_holdout(set_id):
        raise AnnotateError(
            f"`annotate {command}` is for the holdout set only (named {HOLDOUT_SET_NAME!r}); "
            f"{set_id} is a dev set"
        )


def manifests_dir(data_dir: Path, set_id: str) -> Path:
    """Committed: IDs, hashes, offsets, counts, timings and the agreement report."""
    return data_dir / "manifests" / "annotation" / set_id


def configs_dir(data_dir: Path) -> Path:
    return data_dir / "manifests" / "annotation" / "configs"


def work_dir(data_dir: Path, set_id: str) -> Path:
    """Local, gitignored: Label Studio task files, exports and review pages (comment text)."""
    return data_dir / "work" / "annotation" / set_id


def annotations_dir(data_dir: Path, set_id: str) -> Path:
    """Local, gitignored: annotation records, under `holdout/` for the holdout set (FR-12)."""
    side = "holdout" if is_holdout(set_id) else "dev"
    return data_dir / "annotations" / side / set_id


def adjudication_path(data_dir: Path, set_id: str) -> Path:
    """Local, gitignored: reasons are free text and may quote a comment. Its hash is committed."""
    return annotations_dir(data_dir, set_id) / "adjudication.json"
