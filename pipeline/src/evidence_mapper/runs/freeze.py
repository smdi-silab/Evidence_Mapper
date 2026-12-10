"""The step 5 freeze (spec 007 FR-15, AC-8; AC-11 groundwork).

`run freeze <name> --draft <file>` writes `data/manifests/runs/frozen-<name>.json` with
exclusive create. The draft names the chosen model and its parameters, every prompt, the
thresholds, K, M, seeds, the variant A lexicon and fixed files, the embedding model and its
revision, and for each chosen value the selection that chose it. The freeze:

- checks each named selection exists in `selections.json` and chose the declared value;
- records the SHA-256 of every listed file (prompts, lexicon, schemas, issue list, rubric,
  price file...) and of the design, with the code commit;
- lists the run IDs behind the selections.

Committing the file is the step 5 freeze. Loading a frozen configuration re-hashes every
listed file and fails, naming the file, if any changed (AC-8). `check_config` refuses a
configuration whose hashes differ from a frozen file (AC-11, used by the pilot check).
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from evidence_mapper import __version__
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.models.prices import runs_manifest_dir
from evidence_mapper.runs.design import DesignInfo
from evidence_mapper.runs.select import load_selections
from evidence_mapper.split.manifest import git_info
from evidence_mapper.split.text import sha256_file

FROZEN_PREFIX = "frozen-"


class FreezeError(Exception):
    pass


class ChosenValue(BaseModel):
    """A value and the selection that chose it (None: a fixed setting or a stated default
    recorded in no selection, R8)."""

    model_config = ConfigDict(extra="forbid")

    value: str
    selection_id: str | None = None


class FreezeDraft(BaseModel):
    """What Claude Code declares; the freeze checks it."""

    model_config = ConfigDict(extra="forbid")

    model_id: ChosenValue
    parameters: dict[str, float | int | str | None]
    prompts: dict[str, ChosenValue] = Field(description="role (e1, w, q, p1, p2) -> prompt ID")
    settings: dict[str, ChosenValue] = Field(
        default_factory=dict, description="tau_eq, tau_r, k, m, lexicon version, ..."
    )
    seeds: dict[str, int | str] = {}
    embedding: dict[str, str] = Field(description="model_id and revision")
    versions: dict[str, str] = Field(description="chunker, span verifier, normalization, ...")
    files: dict[str, str] = Field(description="role -> repo-relative path, beyond the prompts")
    notes: str | None = None


class FrozenFile(BaseModel):
    role: str
    path: str
    sha256: str


class FrozenConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    created_at: str
    tool_version: str
    code_commit: str | None
    worktree_clean: bool | None
    design: DesignInfo
    draft: FreezeDraft
    files: list[FrozenFile]
    selections: dict[str, str] = Field(description="selection ID -> report SHA-256")
    run_ids: list[str]


def frozen_path(data_dir: Path, name: str) -> Path:
    return runs_manifest_dir(data_dir) / f"{FROZEN_PREFIX}{name}.json"


def _prompt_rel(prompt_id: str) -> str:
    stem, _, version = prompt_id.partition("@")
    return f"pipeline/prompts/{stem}/{version}.md"


def _listed_files(draft: FreezeDraft) -> dict[str, str]:
    files = {f"prompt:{role}": _prompt_rel(c.value) for role, c in sorted(draft.prompts.items())}
    for role, path in sorted(draft.files.items()):
        files[role] = path
    return files


def make_freeze(
    data_dir: Path,
    name: str,
    draft: FreezeDraft,
    design: DesignInfo,
    *,
    root: Path = REPO_ROOT,
    now: datetime | None = None,
) -> tuple[Path, FrozenConfig]:
    if not name or not all(ch.isalnum() or ch in "-_" for ch in name):
        raise FreezeError(f"Freeze name {name!r} must be letters, digits, hyphens")
    selections = {s.selection_id: s for s in load_selections(data_dir)}
    chosen = [("model", draft.model_id)]
    chosen += [(f"prompt:{r}", c) for r, c in sorted(draft.prompts.items())]
    chosen += [(f"setting:{k}", c) for k, c in sorted(draft.settings.items())]
    problems = []
    used: dict[str, str] = {}
    run_ids: set[str] = set()
    for label, c in chosen:
        if c.selection_id is None:
            continue
        sel = selections.get(c.selection_id)
        if sel is None:
            problems.append(f"{label}: no selection {c.selection_id}")
        elif sel.choice != c.value:
            problems.append(f"{label}: {c.selection_id} chose {sel.choice}, not {c.value}")
        else:
            used[sel.selection_id] = sel.report_sha256 or ""
            run_ids.update(r for o in sel.options for r in o.run_ids)
    files = []
    for role, rel in _listed_files(draft).items():
        path = root / rel
        if not path.is_file():
            problems.append(f"{role}: no file {rel}")
            continue
        files.append(FrozenFile(role=role, path=rel, sha256=sha256_file(path)))
    if problems:
        raise FreezeError("Freeze refused:\n" + "\n".join(f"  {p}" for p in problems))
    git = git_info(root)
    config = FrozenConfig(
        name=name,
        created_at=(now or datetime.now(UTC)).astimezone(UTC).isoformat(),
        tool_version=__version__,
        code_commit=git.code_commit,
        worktree_clean=git.worktree_clean,
        design=design,
        draft=draft,
        files=files,
        selections=dict(sorted(used.items())),
        run_ids=sorted(run_ids),
    )
    out = frozen_path(data_dir, name)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with out.open("x", encoding="utf-8") as f:
            f.write(json.dumps(config.model_dump(mode="json"), indent=2, sort_keys=True) + "\n")
    except FileExistsError:
        raise FreezeError(f"{out.name} already exists; a freeze is never overwritten") from None
    return out, config


def load_frozen(data_dir: Path, name: str, *, root: Path = REPO_ROOT) -> FrozenConfig:
    """Load a frozen configuration and verify every listed file (AC-8)."""
    path = frozen_path(data_dir, name)
    if not path.is_file():
        raise FreezeError(f"No frozen configuration {path.name}")
    config = FrozenConfig.model_validate_json(path.read_text(encoding="utf-8"))
    changed = []
    for f in config.files:
        target = root / f.path
        if not target.is_file():
            changed.append(f"{f.path} ({f.role}) is missing")
        elif sha256_file(target) != f.sha256:
            changed.append(f"{f.path} ({f.role}) changed since the freeze")
    if changed:
        raise FreezeError(
            f"Frozen configuration {name} doesn't hold:\n" + "\n".join(f"  {c}" for c in changed)
        )
    return config


def config_sha256(draft: FreezeDraft) -> str:
    """A hash over a configuration's declared values (model, parameters, prompts, settings,
    seeds, embedding, versions), for comparing a run's configuration with a freeze."""
    data = draft.model_dump(mode="json", exclude={"notes", "files"})
    for c in [data["model_id"], *data["prompts"].values(), *data["settings"].values()]:
        c.pop("selection_id", None)
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode("utf-8")).hexdigest()


def check_config(
    data_dir: Path, name: str, draft: FreezeDraft, *, root: Path = REPO_ROOT
) -> FrozenConfig:
    """Refuse a configuration that differs from the frozen one (AC-11)."""
    frozen = load_frozen(data_dir, name, root=root)
    if config_sha256(draft) != config_sha256(frozen.draft):
        raise FreezeError(f"The configuration differs from frozen {name}; refused")
    if _listed_files(draft) != _listed_files(frozen.draft):
        raise FreezeError(f"The configuration's files differ from frozen {name}; refused")
    return frozen
