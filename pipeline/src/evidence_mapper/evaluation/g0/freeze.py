"""The G0 freeze manifest (g0-unit design Decision 7; gate.md "Frozen before the holdout
check"; task 5.5).

`g0 freeze <set-id>` writes `data/manifests/g0/frozen.json` once (exclusive create), from a
clean working tree; committing it is the freeze. It holds:

- the code commit;
- the SHA-256 of every file G0's scored results depend on: the grid code (`grid.py` and the
  splitter, `extraction/baseline.py`), the set's grids file, the anchor order, the reader and
  lead instructions (`docs/g0/`), rubric v1.1, the set's issue list, the Qwen3 32B prompts
  (`g0-u2@v1` to `g0-u4@v1`, and `e1@v1` as frozen in `frozen-step5.json`), their exported
  output schemas and the output limits file;
- the settings: model ID, temperature, reasoning effort, retries, call size, output cap,
  chunker and grid versions;
- the Claude readers (by model alias; each read records its exact model ID in `reads.json`);
- the scoring parameters: AM-02's thresholds, the U2 matching rule, the bootstrap's B and seed
  and the shuffle baseline's permutations and seed.

Every scored command (`g0 validity` without `--smoke`, `g0 import`, `g0 anchor`, `g0 score`)
calls `check`, which rebuilds this configuration from the files and code as they are now and
refuses on any difference, naming the roles and paths only. Scored validity runs also refuse
a dirty working tree, as step 7 did.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from evidence_mapper.annotate import inputs as ann_inputs
from evidence_mapper.annotate.match import CONTAINMENT_MIN, JACCARD_MIN
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation.g0 import grid as g
from evidence_mapper.evaluation.g0 import validity as v
from evidence_mapper.evaluation.g0.tasks import Unit
from evidence_mapper.extraction.chunk import CHUNKER_VERSION
from evidence_mapper.models.limits import LIMITS_FILE, load_limits
from evidence_mapper.models.output_schemas import schema_path
from evidence_mapper.models.prices import runs_manifest_dir
from evidence_mapper.models.prompts import prompt_path
from evidence_mapper.split.manifest import GitInfo
from evidence_mapper.split.text import sha256_file

FREEZE_VERSION = "v1"
READERS = {"a": "opus", "b": "sonnet"}  # ADR 0020; exact IDs are recorded per read
BOOTSTRAP_B = 10_000
BOOTSTRAP_SEED = 20261217  # fixed before any scored run (the freeze date)
SHUFFLE_PERMUTATIONS = 1_000
SHUFFLE_SEED = 20261218
U2_MATCHING = "sum over (sentence, kind) of min(count_A, count_B); statements not compared"
INSTRUCTION_FILES = ("reader-u1", "reader-u2", "reader-u3", "reader-u4", "lead-u2")
G0_CODE = REPO_ROOT / "pipeline" / "src" / "evidence_mapper"


class FreezeError(Exception):
    """No freeze, a changed configuration, or a dirty tree. Nothing was run."""


class FrozenFile(BaseModel):
    model_config = ConfigDict(frozen=True)

    role: str
    root: str  # "repo" (the repository) or "data" (the data directory)
    path: str  # relative to its root
    sha256: str


class G0Config(BaseModel):
    """What is frozen, apart from when and from which commit."""

    model_config = ConfigDict(extra="forbid")

    set_id: str
    files: list[FrozenFile]
    settings: dict[str, str]
    readers: dict[str, str]
    scoring: dict[str, str]


class FrozenG0(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = FREEZE_VERSION
    created_at: str
    code_commit: str
    worktree_clean: bool
    config: G0Config


def frozen_path(data_dir: Path) -> Path:
    return data_dir / "manifests" / "g0" / "frozen.json"


def _rel(path: Path, root: Path) -> str:
    """Relative to its root; absolute only for a file outside it (tests' copies)."""
    p, r = path.resolve(), root.resolve()
    return p.relative_to(r).as_posix() if p.is_relative_to(r) else p.as_posix()


def _files(data_dir: Path, set_id: str, issue_list_version: str) -> list[tuple[str, str, Path]]:
    """(role, root, absolute path) of every frozen file, in a fixed order."""
    g0_dir = data_dir / "manifests" / "g0"
    repo: list[tuple[str, Path]] = [
        ("grid_code", G0_CODE / "evaluation" / "g0" / "grid.py"),
        ("splitter", G0_CODE / "extraction" / "baseline.py"),
        *((f"instructions:{n}", REPO_ROOT / "docs" / "g0" / f"{n}.md") for n in INSTRUCTION_FILES),
        ("rubric", ann_inputs.RUBRIC_PATH),
        *((f"prompt:{u}", prompt_path(v.PROMPTS[u])) for u in Unit),
        ("schema:e1", schema_path("e1_output")),
        ("schema:u2", schema_path("g0_u2_output")),
        ("schema:u3,u4", schema_path("g0_labels_output")),
    ]
    data: list[tuple[str, Path]] = [
        ("grids", g0_dir / f"{set_id}.grids.json"),
        ("anchor_order", g0_dir / "anchor.json"),
        ("issue_list", data_dir / "manifests" / "issues" / f"issues.{issue_list_version}.json"),
        ("output_limits", runs_manifest_dir(data_dir) / LIMITS_FILE),
    ]
    return [(r, "repo", p) for r, p in repo] + [(r, "data", p) for r, p in data]


def current_config(data_dir: Path, set_id: str, issue_list_version: str) -> G0Config:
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
        "chunker": CHUNKER_VERSION,
        "grid": g.GRID_VERSION,
        "passage_max_chars": str(g.PASSAGE_MAX_CHARS),
        "runs_per_unit": str(v.RUNS),
        "budget_usd": str(v.BUDGET_USD),
        "attempt_ceiling": str(v.ATTEMPT_CEILING),
        **{f"prompt:{u}": v.PROMPTS[u] for u in Unit},
        "rubric_version": ann_inputs.rubric_info().version,
        "issue_list_version": issue_list_version,
    }
    scoring = {
        "am02_jaccard_min": str(JACCARD_MIN),
        "am02_containment_min": str(CONTAINMENT_MIN),
        "u2_matching": U2_MATCHING,
        "bootstrap_b": str(BOOTSTRAP_B),
        "bootstrap_seed": str(BOOTSTRAP_SEED),
        "shuffle_permutations": str(SHUFFLE_PERMUTATIONS),
        "shuffle_seed": str(SHUFFLE_SEED),
    }
    return G0Config(
        set_id=set_id, files=files, settings=settings, readers=dict(READERS), scoring=scoring
    )


def make_freeze(config: G0Config, git: GitInfo) -> FrozenG0:
    if not git.code_commit:
        raise FreezeError("No code commit: the freeze needs a git checkout")
    if not git.worktree_clean:
        raise FreezeError("The working tree has uncommitted changes: commit them first")
    return FrozenG0(
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        code_commit=git.code_commit,
        worktree_clean=True,
        config=config,
    )


def write_freeze(data_dir: Path, frozen: FrozenG0) -> Path:
    """Exclusive create: an existing freeze is never overwritten."""
    path = frozen_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as f:
            f.write(frozen.model_dump_json(indent=2) + "\n")
    except FileExistsError:
        raise FreezeError(f"Refused: {path} exists; the G0 freeze is never overwritten") from None
    return path


def load_freeze(data_dir: Path) -> FrozenG0:
    path = frozen_path(data_dir)
    if not path.is_file():
        raise FreezeError(
            f"No G0 freeze at {path}; scored commands come after `g0 freeze` "
            "(smoke runs and --estimate-only don't need it)"
        )
    return FrozenG0.model_validate_json(path.read_text(encoding="utf-8"))


def differences(frozen: G0Config, now: G0Config) -> list[str]:
    """What changed, by role, key and path: never file contents."""
    out: list[str] = []
    if frozen.set_id != now.set_id:
        out.append(f"set: frozen for {frozen.set_id}, not {now.set_id}")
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
    for name in ("settings", "readers", "scoring"):
        da, db = getattr(frozen, name), getattr(now, name)
        for k in sorted(set(da) | set(db)):
            if da.get(k) != db.get(k):
                out.append(f"{name}.{k}: frozen {da.get(k)!r}, now {db.get(k)!r}")
    return out


def check(data_dir: Path, set_id: str, issue_list_version: str) -> FrozenG0:
    """Refuse unless the configuration now equals the freeze."""
    frozen = load_freeze(data_dir)
    problems = differences(frozen.config, current_config(data_dir, set_id, issue_list_version))
    if problems:
        raise FreezeError(
            "Refused: the configuration differs from the G0 freeze (a change after the freeze "
            "needs an ADR and a new freeze):\n  " + "\n  ".join(problems)
        )
    return frozen


def check_clean(git: GitInfo) -> None:
    if not git.worktree_clean:
        raise FreezeError(
            "Refused: the working tree has uncommitted changes; scored runs need a clean tree "
            "(commit the previous run's manifest first)"
        )
