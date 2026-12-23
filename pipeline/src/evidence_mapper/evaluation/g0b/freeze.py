"""The G0b freeze manifest (g0b design Decision 8; gate.md "Frozen before the holdout check";
task 5.6). G0's pattern (`evaluation/g0/freeze.py`).

`g0b freeze` writes `data/manifests/g0b/frozen.json` once (exclusive create), from a clean
working tree; committing it is the freeze. It holds the code commit and:

- the SHA-256 of G0's grid code (`grid.py`, `extraction/baseline.py`), reused unchanged; the
  anchor order and the anchor grids; G0's dev30 grids file; the reader and lead instructions
  (`docs/g0b/`); `evaluation/g0b/constants.py` (the review wording, reasons, seeds and
  thresholds); rubric v1.1 and issue list v1; prompt `g0-u2@v2`, schema `g0_u2_output.v1` and
  the output limits file;
- the settings (model ID, temperature, reasoning effort, retries, call size, output cap,
  grid version, ceilings), the Claude readers by alias, the scoring parameters and
  `gate.md`'s thresholds.

Every scored command (`g0b import`, scored `g0b validity`, `g0b review`, `g0b score`) calls
`check`, which rebuilds this configuration as it is now and refuses on any difference,
naming roles and paths only. Scored validity runs and `score` also refuse a dirty tree.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from evidence_mapper.annotate import inputs as ann_inputs
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation.g0 import grid as g
from evidence_mapper.evaluation.g0 import validity as v
from evidence_mapper.evaluation.g0.freeze import FreezeError, FrozenFile, _rel, check_clean
from evidence_mapper.evaluation.g0b import constants as k
from evidence_mapper.evaluation.g0b import validity as bv
from evidence_mapper.models.limits import LIMITS_FILE, load_limits
from evidence_mapper.models.output_schemas import schema_path
from evidence_mapper.models.prices import runs_manifest_dir
from evidence_mapper.models.prompts import prompt_path
from evidence_mapper.split.manifest import GitInfo
from evidence_mapper.split.text import sha256_file

__all__ = ["FreezeError", "check", "check_clean", "current_config", "make_freeze", "write_freeze"]

FREEZE_VERSION = "v1"
CODE = REPO_ROOT / "pipeline" / "src" / "evidence_mapper"
INSTRUCTION_FILES = ("reader-u2m", "lead-review")


class G0bConfig(BaseModel):
    """What is frozen, apart from when and from which commit."""

    model_config = ConfigDict(extra="forbid")

    set_id: str  # dev30, for A and V
    anchor_set_id: str
    files: list[FrozenFile]
    settings: dict[str, str]
    readers: dict[str, str]
    scoring: dict[str, str]
    thresholds: dict[str, str]


class FrozenG0b(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = FREEZE_VERSION
    created_at: str
    code_commit: str
    worktree_clean: bool
    config: G0bConfig


def frozen_path(data_dir: Path) -> Path:
    return data_dir / "manifests" / "g0b" / "frozen.json"


def _files(data_dir: Path, set_id: str, issue_list_version: str) -> list[tuple[str, str, Path]]:
    """(role, root, absolute path) of every frozen file, in a fixed order."""
    g0b_dir = data_dir / "manifests" / "g0b"
    repo: list[tuple[str, Path]] = [
        ("grid_code", CODE / "evaluation" / "g0" / "grid.py"),
        ("splitter", CODE / "extraction" / "baseline.py"),
        *((f"instructions:{n}", REPO_ROOT / "docs" / "g0b" / f"{n}.md") for n in INSTRUCTION_FILES),
        ("constants", CODE / "evaluation" / "g0b" / "constants.py"),
        ("rubric", ann_inputs.RUBRIC_PATH),
        ("prompt:u2m", prompt_path(bv.PROMPT)),
        ("schema:u2", schema_path("g0_u2_output")),
    ]
    data: list[tuple[str, Path]] = [
        ("dev30_grids", data_dir / "manifests" / "g0" / f"{set_id}.grids.json"),
        ("anchor_order", g0b_dir / "anchor.json"),
        ("anchor_grids", g0b_dir / "anchor.grids.json"),
        ("issue_list", data_dir / "manifests" / "issues" / f"issues.{issue_list_version}.json"),
        ("output_limits", runs_manifest_dir(data_dir) / LIMITS_FILE),
    ]
    return [(r, "repo", p) for r, p in repo] + [(r, "data", p) for r, p in data]


def current_config(
    data_dir: Path, set_id: str, anchor_set_id: str, issue_list_version: str
) -> G0bConfig:
    """The configuration as the files and code are now. Raises `FreezeError` naming any
    missing file."""
    files, missing = [], []
    for role, root, path in _files(data_dir, set_id, issue_list_version):
        if not path.is_file():
            missing.append(f"{role}: {path}")
            continue
        base = REPO_ROOT if root == "repo" else data_dir
        files.append(
            FrozenFile(role=role, root=root, path=_rel(path, base), sha256=sha256_file(path))
        )
    if missing:
        raise FreezeError("Missing:\n  " + "\n  ".join(missing))
    cap = load_limits(runs_manifest_dir(data_dir) / LIMITS_FILE).cap(v.CAP_STAGE, v.MODEL_ID)
    settings = {
        "model_id": v.MODEL_ID,
        "temperature": "0.0",
        "reasoning_effort": v.e1_mod.REASONING_EFFORT,
        "max_retries": str(v.MAX_RETRIES),
        "max_output_tokens": str(cap),
        "call_max_chars": str(v.CALL_MAX_CHARS),
        "output_schema": v.SCHEMAS[bv.UNIT][0],
        "grid": g.GRID_VERSION,
        "prompt": bv.PROMPT,
        "runs": str(bv.RUNS),
        "budget_usd": str(bv.BUDGET_USD),
        "attempt_ceiling": str(bv.ATTEMPT_CEILING),
        "rubric_version": ann_inputs.rubric_info().version,
        "issue_list_version": issue_list_version,
    }
    scoring = {
        "u2_matching": k.U2_MATCHING,
        "d_definition": k.D_DEFINITION,
        "bootstrap_b": str(k.BOOTSTRAP_B),
        "bootstrap_seed_a": str(k.BOOTSTRAP_SEED_A),
        "bootstrap_seed_d": str(k.BOOTSTRAP_SEED_D),
        "shuffle_permutations": str(k.SHUFFLE_PERMUTATIONS),
        "shuffle_seed": str(k.SHUFFLE_SEED),
        "reasons": "; ".join(r.value for r in k.Reason),
    }
    thresholds = {
        "a_lower_min": str(k.A_LOWER_MIN),
        "v_min": str(k.V_MIN),
        "d_max": str(k.D_MAX),
        "a_min_positives": str(k.A_MIN_POSITIVES),
        "a_comments": str(k.A_COMMENTS),
        "v_min_calls": str(k.V_MIN_CALLS),
        "d_min_propositions": str(k.D_MIN_PROPOSITIONS),
        "d_min_comments": str(k.D_MIN_COMMENTS),
    }
    return G0bConfig(
        set_id=set_id,
        anchor_set_id=anchor_set_id,
        files=files,
        settings=settings,
        readers=dict(k.READERS),
        scoring=scoring,
        thresholds=thresholds,
    )


def make_freeze(config: G0bConfig, git: GitInfo) -> FrozenG0b:
    if not git.code_commit:
        raise FreezeError("No code commit: the freeze needs a git checkout")
    if not git.worktree_clean:
        raise FreezeError("The working tree has uncommitted changes: commit them first")
    return FrozenG0b(
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        code_commit=git.code_commit,
        worktree_clean=True,
        config=config,
    )


def write_freeze(data_dir: Path, frozen: FrozenG0b) -> Path:
    """Exclusive create: an existing freeze is never overwritten."""
    path = frozen_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as f:
            f.write(frozen.model_dump_json(indent=2) + "\n")
    except FileExistsError:
        raise FreezeError(f"Refused: {path} exists; the G0b freeze is never overwritten") from None
    return path


def load_freeze(data_dir: Path) -> FrozenG0b:
    path = frozen_path(data_dir)
    if not path.is_file():
        raise FreezeError(
            f"No G0b freeze at {path}; scored commands come after `g0b freeze` "
            "(smoke runs and --estimate-only don't need it)"
        )
    return FrozenG0b.model_validate_json(path.read_text(encoding="utf-8"))


def differences(frozen: G0bConfig, now: G0bConfig) -> list[str]:
    """What changed, by role, key and path: never file contents."""
    out: list[str] = []
    for name in ("set_id", "anchor_set_id"):
        if getattr(frozen, name) != getattr(now, name):
            out.append(f"{name}: frozen {getattr(frozen, name)}, now {getattr(now, name)}")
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
    for name in ("settings", "readers", "scoring", "thresholds"):
        da, db = getattr(frozen, name), getattr(now, name)
        for key in sorted(set(da) | set(db)):
            if da.get(key) != db.get(key):
                out.append(f"{name}.{key}: frozen {da.get(key)!r}, now {db.get(key)!r}")
    return out


def check(data_dir: Path, set_id: str, anchor_set_id: str, issue_list_version: str) -> FrozenG0b:
    """Refuse unless the configuration now equals the freeze."""
    frozen = load_freeze(data_dir)
    now = current_config(data_dir, set_id, anchor_set_id, issue_list_version)
    problems = differences(frozen.config, now)
    if problems:
        raise FreezeError(
            "Refused: the configuration differs from the G0b freeze (a change after the "
            "first scored run needs an ADR and a new freeze):\n  " + "\n  ".join(problems)
        )
    return frozen
