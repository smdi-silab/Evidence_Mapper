"""Run manifests (spec 007 FR-5, AC-6).

Each run writes `data/manifests/runs/<run-id>.json` (committed: IDs, hashes and numbers only,
SP-01) with exclusive create, so a run ID is never reused. Model outputs, rendered inputs and
score reports go to the gitignored `data/work/runs/<run-id>/`; the manifest records each
report's SHA-256, so a report released later can be checked against it (FR-12).
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from evidence_mapper.annotate.inputs import IssueList, RubricInfo
from evidence_mapper.annotate.tasks import manifest_path as task_manifest_path
from evidence_mapper.models.client import CallRecord
from evidence_mapper.models.prices import runs_manifest_dir
from evidence_mapper.runs.design import DesignInfo
from evidence_mapper.runs.guard import DevSelection
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import Freeze, sha256_file, splits_dir

RUN_ID_PREFIX = "run-"


class RunManifestError(Exception):
    pass


def run_work_dir(data_dir: Path, run_id: str) -> Path:
    """Gitignored: rendered inputs, model outputs, call records and score reports."""
    return data_dir / "work" / "runs" / run_id


def make_run_id(stage: str, label: str, now: datetime) -> str:
    """`run-<UTC time>-<stage>-<label>`; label is a short model or variant tag."""
    safe = "".join(ch if ch.isalnum() else "-" for ch in label.lower()).strip("-")
    return f"{RUN_ID_PREFIX}{now.astimezone(UTC):%Y%m%dT%H%M%SZ}-{stage}-{safe}"


class Hashed(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    sha256: str


class Versioned(BaseModel):
    model_config = ConfigDict(frozen=True)

    version: str
    sha256: str


class Inputs(BaseModel):
    freeze: Hashed
    split: Hashed
    sets: list[Hashed]
    comment_ids: list[str]
    rubric: Versioned
    issue_list: Versioned
    challenge_set: Hashed | None = None


class CodeInfo(BaseModel):
    commit: str | None
    worktree_clean: bool | None
    tool_version: str


class ModelInfo(BaseModel):
    model_id: str | None
    adapter: str | None
    parameters: dict[str, float | int | str | None]


class CallStats(BaseModel):
    calls: int = 0
    attempts: int = 0
    retries: int = 0
    schema_valid: int = 0
    errors: dict[str, int] = {}
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms_total: int = 0


class CostInfo(BaseModel):
    price_file_sha256: str | None
    budget_usd: Decimal | None
    estimated_usd: Decimal | None
    measured_usd: Decimal | None


class Timings(BaseModel):
    started_at: str
    finished_at: str
    wall_ms: int


class RunManifest(BaseModel):
    """Every FR-5 field. No text: IDs, hashes, versions, parameters and numbers."""

    model_config = ConfigDict(extra="forbid")

    run_id: str
    phase: str | None
    stage: str
    variant: str
    inputs: Inputs
    design: DesignInfo
    code: CodeInfo
    prompts: list[Hashed] = []
    model: ModelInfo
    thresholds: dict[str, float] = {}
    k: int | None = None
    seeds: dict[str, int | str] = {}
    versions: dict[str, str] = Field(
        default_factory=dict, description="chunker, span verifier, normalization, schemas, ..."
    )
    calls: CallStats
    counts: dict[str, int] = Field(
        default_factory=dict, description="e.g. spans by status, occurrences, rejected"
    )
    cost: CostInfo
    timings: Timings
    reports: dict[str, str] = Field(default_factory=dict, description="report name -> SHA-256")
    notes: str | None = None


def inputs_for(
    data_dir: Path,
    freeze: Freeze,
    index: SplitIndex,
    selection: DevSelection,
    rubric: RubricInfo,
    issues: IssueList,
    challenge_set: Hashed | None = None,
) -> Inputs:
    return Inputs(
        freeze=Hashed(id=freeze.freeze_id, sha256=freeze.manifest_sha256),
        split=Hashed(
            id=index.split_id, sha256=sha256_file(split_path(splits_dir(data_dir), index.split_id))
        ),
        sets=[
            Hashed(id=sid, sha256=sha256_file(task_manifest_path(data_dir, sid)))
            for sid in selection.set_ids
        ],
        comment_ids=list(selection.comment_ids),
        rubric=Versioned(version=rubric.version, sha256=rubric.sha256),
        issue_list=Versioned(version=issues.version, sha256=issues.sha256),
        challenge_set=challenge_set,
    )


def call_stats(records: list[CallRecord]) -> CallStats:
    errors = Counter(r.error for r in records if r.error is not None)
    return CallStats(
        calls=len(records),
        attempts=sum(r.attempts for r in records),
        retries=sum(r.retries for r in records),
        schema_valid=sum(1 for r in records if r.schema_valid),
        errors=dict(sorted(errors.items())),
        input_tokens=sum(r.input_tokens for r in records),
        output_tokens=sum(r.output_tokens for r in records),
        latency_ms_total=sum(r.latency_ms for r in records),
    )


def dump_manifest(manifest: RunManifest) -> str:
    return json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"


def manifest_path(data_dir: Path, run_id: str) -> Path:
    return runs_manifest_dir(data_dir) / f"{run_id}.json"


def write_manifest(data_dir: Path, manifest: RunManifest) -> Path:
    """Exclusive create: an existing run ID is refused and nothing changes."""
    if not manifest.run_id.startswith(RUN_ID_PREFIX):
        raise RunManifestError(f"Run IDs start with {RUN_ID_PREFIX!r}")
    path = manifest_path(data_dir, manifest.run_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as f:
            f.write(dump_manifest(manifest))
    except FileExistsError:
        raise RunManifestError(f"Run {manifest.run_id} already exists") from None
    return path


def load_manifest(data_dir: Path, run_id: str) -> RunManifest:
    path = manifest_path(data_dir, run_id)
    if not path.is_file():
        raise RunManifestError(f"No run manifest for {run_id}")
    return RunManifest.model_validate_json(path.read_text(encoding="utf-8"))


def write_call_records(data_dir: Path, run_id: str, records: list[CallRecord]) -> Path:
    """Per-call records (no text) go next to the run's outputs in the work dir."""
    path = run_work_dir(data_dir, run_id) / "calls.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(r.model_dump_json() + "\n" for r in records), encoding="utf-8")
    return path
