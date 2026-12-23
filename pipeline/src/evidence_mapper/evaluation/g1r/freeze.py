"""The G1r freeze manifest (g1r-qwen-review design Decision 4; gate.md "Frozen before the
holdout check"). G0's and G0b's pattern.

`g1r freeze` writes `data/manifests/g1r/frozen.json` once (exclusive create), from a clean
working tree; committing it is the freeze. It holds the code commit and:

- **files, with hashes:** run 1's outputs and manifest, runs 2 and 3's outputs (run
  agreement), G0's dev30 grids, `docs/g1r/lead-review.md`, `docs/g0b/reader-u2m.md`, rubric
  v1.1 and `evaluation/g1r/constants.py`;
- **settings:** the run IDs, the split, the excluded comments and the comment IDs reviewed;
- **scoring:** the D definition, the bootstrap B and seed, the run-agreement formula and the
  reasons; **thresholds:** `gate.md`'s values.

Stop criterion 1 is checked whenever the configuration is built: run 1's outputs and
manifest, the grids and G0b's freeze must have `constants.py`'s hashes (`gate.md`'s).

`g1r review` and `g1r score` call `check` (the configuration now equals the freeze) and
`check_committed` (the freeze is tracked by git and unchanged: stop criterion 2). Messages
name roles, paths and keys only.
"""

from __future__ import annotations

import subprocess
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from evidence_mapper.annotate import inputs as ann_inputs
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation.g0.freeze import FreezeError, FrozenFile, _rel, check_clean
from evidence_mapper.evaluation.g1r import constants as k
from evidence_mapper.split.manifest import GitInfo
from evidence_mapper.split.text import sha256_file

__all__ = [
    "FreezeError",
    "check",
    "check_clean",
    "check_committed",
    "current_config",
    "make_freeze",
    "write_freeze",
]

FREEZE_VERSION = "v1"
CODE = REPO_ROOT / "pipeline" / "src" / "evidence_mapper"
INSTRUCTIONS = {
    "instructions:lead-review": REPO_ROOT / "docs" / "g1r" / "lead-review.md",
    "instructions:reader-u2m": REPO_ROOT / "docs" / "g0b" / "reader-u2m.md",
}
CONSTANTS = CODE / "evaluation" / "g1r" / "constants.py"


class G1rConfig(BaseModel):
    """What is frozen, apart from when and from which commit."""

    model_config = ConfigDict(extra="forbid")

    set_id: str  # dev30
    files: list[FrozenFile]
    settings: dict[str, str]
    scoring: dict[str, str]
    thresholds: dict[str, str]


class FrozenG1r(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = FREEZE_VERSION
    created_at: str
    code_commit: str
    worktree_clean: bool
    config: G1rConfig


def frozen_path(data_dir: Path) -> Path:
    return data_dir / "manifests" / "g1r" / "frozen.json"


def outputs_path(data_dir: Path, run_id: str) -> Path:
    return data_dir / "work" / "runs" / run_id / "g0-outputs.json"


def run_manifest_path(data_dir: Path, run_id: str) -> Path:
    return data_dir / "manifests" / "runs" / f"{run_id}.json"


def grids_path(data_dir: Path, set_id: str) -> Path:
    """G0's committed dev30 grids, reused unchanged."""
    return data_dir / "manifests" / "g0" / f"{set_id}.grids.json"


def g0b_frozen_path(data_dir: Path) -> Path:
    return data_dir / "manifests" / "g0b" / "frozen.json"


def _files(data_dir: Path, set_id: str) -> list[tuple[str, str, Path]]:
    """(role, root, absolute path) of every frozen file, in a fixed order."""
    data: list[tuple[str, Path]] = [
        ("outputs:run1", outputs_path(data_dir, k.RUN_ID)),
        ("manifest:run1", run_manifest_path(data_dir, k.RUN_ID)),
        *(
            (f"outputs:run{n}", outputs_path(data_dir, rid))
            for n, rid in enumerate(k.COMPARISON_RUN_IDS, start=2)
        ),
        ("dev30_grids", grids_path(data_dir, set_id)),
        ("g0b_frozen", g0b_frozen_path(data_dir)),
    ]
    repo: list[tuple[str, Path]] = [
        *INSTRUCTIONS.items(),
        ("rubric", ann_inputs.RUBRIC_PATH),
        ("constants", CONSTANTS),
    ]
    return [(r, "data", p) for r, p in data] + [(r, "repo", p) for r, p in repo]


EXPECTED = {  # stop criterion 1: role -> the constant holding gate.md's hash
    "outputs:run1": "OUTPUTS_SHA256",
    "manifest:run1": "MANIFEST_SHA256",
    "dev30_grids": "GRIDS_SHA256",
    "g0b_frozen": "G0B_FROZEN_SHA256",
}


def current_config(data_dir: Path, set_id: str, comment_ids: list[str]) -> G1rConfig:
    """The configuration as the files and code are now. Raises `FreezeError` naming any
    missing file, and on any input whose hash isn't gate.md's (stop criterion 1)."""
    files, missing = [], []
    for role, root, path in _files(data_dir, set_id):
        if not path.is_file():
            missing.append(f"{role}: {path}")
            continue
        base = REPO_ROOT if root == "repo" else data_dir
        files.append(
            FrozenFile(role=role, root=root, path=_rel(path, base), sha256=sha256_file(path))
        )
    if missing:
        raise FreezeError("Missing:\n  " + "\n  ".join(missing))
    by_role = {f.role: f for f in files}
    changed = [
        f"{role}: {by_role[role].path} doesn't have gate.md's hash"
        for role, name in EXPECTED.items()
        if by_role[role].sha256 != getattr(k, name)
    ]
    if changed:
        raise FreezeError(
            "Refused: stop criterion 1, the inputs changed (nothing is re-run within G1r):\n  "
            + "\n  ".join(changed)
        )
    settings = {
        "split_id": k.SPLIT_ID,
        "run_id": k.RUN_ID,
        "comparison_run_ids": "; ".join(k.COMPARISON_RUN_IDS),
        "excluded": "; ".join(k.EXCLUDED),
        "comment_ids": "; ".join(comment_ids),
        "n_comments": str(len(comment_ids)),
        "rubric_version": ann_inputs.rubric_info().version,
    }
    scoring = {
        "d_definition": k.D_DEFINITION,
        "bootstrap_b": str(k.BOOTSTRAP_B),
        "bootstrap_seed": str(k.BOOTSTRAP_SEED),
        "run_agreement": k.RUN_AGREEMENT,
        "reasons": "; ".join(k.REASONS),
    }
    thresholds = {
        "d_max": str(k.D_MAX),
        "d_min_propositions": str(k.D_MIN_PROPOSITIONS),
        "d_min_comments_reviewed": str(k.D_MIN_COMMENTS_REVIEWED),
        "d_min_comments_with": str(k.D_MIN_COMMENTS_WITH),
        "timebox": k.TIMEBOX,
    }
    return G1rConfig(
        set_id=set_id, files=files, settings=settings, scoring=scoring, thresholds=thresholds
    )


def make_freeze(config: G1rConfig, git: GitInfo) -> FrozenG1r:
    if not git.code_commit:
        raise FreezeError("No code commit: the freeze needs a git checkout")
    if not git.worktree_clean:
        raise FreezeError("The working tree has uncommitted changes: commit them first")
    return FrozenG1r(
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        code_commit=git.code_commit,
        worktree_clean=True,
        config=config,
    )


def write_freeze(data_dir: Path, frozen: FrozenG1r) -> Path:
    """Exclusive create: an existing freeze is never overwritten."""
    path = frozen_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as f:
            f.write(frozen.model_dump_json(indent=2) + "\n")
    except FileExistsError:
        raise FreezeError(f"Refused: {path} exists; the G1r freeze is never overwritten") from None
    return path


def load_freeze(data_dir: Path) -> FrozenG1r:
    path = frozen_path(data_dir)
    if not path.is_file():
        raise FreezeError(
            f"Refused: no G1r freeze at {path}; `g1r review` and `g1r score` come after "
            "`g1r freeze` and its commit (stop criterion 2)"
        )
    return FrozenG1r.model_validate_json(path.read_text(encoding="utf-8"))


def differences(frozen: G1rConfig, now: G1rConfig) -> list[str]:
    """What changed, by role, key and path: never file contents."""
    out: list[str] = []
    if frozen.set_id != now.set_id:
        out.append(f"set_id: frozen {frozen.set_id}, now {now.set_id}")
    a = {f.role: f for f in frozen.files}
    b = {f.role: f for f in now.files}
    for role in sorted(set(a) | set(b)):
        fa, fb = a.get(role), b.get(role)
        if fa is None or fb is None:
            out.append(f"{role}: {'added' if fa is None else 'no longer listed'}")
        elif (fa.root, fa.path) != (fb.root, fb.path):
            out.append(f"{role}: path {fa.path} is now {fb.path}")
        elif fa.sha256 != fb.sha256:
            out.append(f"{role}: {fa.path} changed")
    for name in ("settings", "scoring", "thresholds"):
        da, db = getattr(frozen, name), getattr(now, name)
        for key in sorted(set(da) | set(db)):
            if da.get(key) != db.get(key):
                if key == "comment_ids":
                    out.append(f"{name}.{key}: changed")
                else:
                    out.append(f"{name}.{key}: frozen {da.get(key)!r}, now {db.get(key)!r}")
    return out


def check(data_dir: Path, set_id: str, comment_ids: list[str]) -> FrozenG1r:
    """Refuse unless the configuration now equals the freeze."""
    frozen = load_freeze(data_dir)
    now = current_config(data_dir, set_id, comment_ids)
    problems = differences(frozen.config, now)
    if problems:
        raise FreezeError(
            "Refused: the configuration differs from the G1r freeze (a change after the "
            "review starts needs an ADR and a new freeze):\n  " + "\n  ".join(problems)
        )
    return frozen


def _git(cwd: Path, *args: str) -> int:
    try:
        return subprocess.run(
            ["git", *args], cwd=cwd, capture_output=True, check=False, timeout=30
        ).returncode
    except (OSError, subprocess.SubprocessError):
        return -1


def check_committed(data_dir: Path) -> None:
    """Stop criterion 2: the freeze must be tracked by git with no change, staged or not,
    since its last commit."""
    path = frozen_path(data_dir)
    if not path.is_file():
        load_freeze(data_dir)  # raises the "no freeze" refusal
    cwd = path.parent
    if _git(cwd, "ls-files", "--error-unmatch", path.name) != 0:
        raise FreezeError(
            f"Refused: {path} isn't committed; commit it first (stop criterion 2: the review "
            "starts only after the freeze is committed)"
        )
    if _git(cwd, "diff", "--quiet", "HEAD", "--", path.name) != 0:
        raise FreezeError(f"Refused: {path} has changes since its commit (stop criterion 2)")
