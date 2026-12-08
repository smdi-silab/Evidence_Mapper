"""The holdout log: batch hours, stopping points and file hashes (spec 006 FR-15, FR-16).

`data/manifests/annotation/<freeze-id>.holdout/holdout-log.json` is committed. It holds IDs,
split orders, counts by kind, hours and dates, never text or labels beyond counts by kind.

- **Batches (FR-15):** the hours the annotator reports for a batch's pass 1, next to its
  page-equivalents (task characters / 2,900), its claim and recommendation counts, and Label
  Studio's time-open total, a secondary figure that may include idle time (spec Q8).
- **Stops (design v1 §4):** floor 30, target 75 or ceiling 100 clusters. Recorded only once a
  logged batch reaches split order 20; never raised; never below the clusters already built
  (plan decision 3). No model output or score is read.
- **Files:** hashes of the gitignored holdout groups, flags and review files (FR-17), so the
  pool spec can check what it reads.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from evidence_mapper.annotate.inputs import AnnotateError, manifests_dir
from evidence_mapper.annotate.tasks import CHARS_PER_PAGE, Batch, TaskManifest

StopName = Literal["floor", "target", "ceiling"]
STOPS: dict[str, int] = {"floor": 30, "target": 75, "ceiling": 100}
CHECK_ORDER = 20  # the batch that reaches this order times the work (design v1 §4)


class HoursEntry(BaseModel):
    hours: float
    logged_at: str


class BatchLog(BaseModel):
    batch: int
    first_order: int
    last_order: int
    hours: float
    logged_at: str
    page_equivalents: float
    claims: int
    recommendations: int
    lead_time_seconds: float
    lead_time_tasks: int
    history: list[HoursEntry] = []


class StopRecord(BaseModel):
    at: StopName
    clusters: int
    recorded_at: str


class HoldoutLog(BaseModel):
    set_id: str
    batches: list[BatchLog] = []
    stops: list[StopRecord] = []
    files: dict[str, str] = {}

    def current_stop(self) -> int | None:
        return self.stops[-1].clusters if self.stops else None


def log_path(data_dir: Path, set_id: str) -> Path:
    return manifests_dir(data_dir, set_id) / "holdout-log.json"


def load_log(data_dir: Path, set_id: str) -> HoldoutLog:
    path = log_path(data_dir, set_id)
    if not path.is_file():
        return HoldoutLog(set_id=set_id)
    return HoldoutLog.model_validate_json(path.read_text(encoding="utf-8"))


def write_log(data_dir: Path, log: HoldoutLog) -> Path:
    path = log_path(data_dir, log.set_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(log.model_dump(mode="json"), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return path


def _now(now: datetime | None) -> str:
    return (now or datetime.now(UTC)).isoformat(timespec="seconds")


def batch_of(manifest: TaskManifest, n: int) -> Batch:
    for b in manifest.batches or []:
        if b.batch == n:
            return b
    raise AnnotateError(f"Set {manifest.set_id} has no batch {n}")


def batch_page_equivalents(manifest: TaskManifest, batch: Batch) -> float:
    chars = sum(manifest.task(cid).page_chars for cid in batch.comment_ids)
    return round(chars / CHARS_PER_PAGE, 3)


def log_batch(
    log: HoldoutLog,
    manifest: TaskManifest,
    n: int,
    hours: float,
    *,
    kinds: dict[str, tuple[int, int]],
    lead_times: dict[str, float | None],
    now: datetime | None = None,
) -> BatchLog:
    """Record (or re-record) a batch's hours. `kinds` maps each comment to its (claims,
    recommendations) count from the import; `lead_times` maps each imported comment to Label
    Studio's lead time. Every comment of the batch must be imported."""
    if hours <= 0:
        raise AnnotateError("--hours must be more than 0")
    batch = batch_of(manifest, n)
    missing = [cid for cid in batch.comment_ids if cid not in lead_times]
    if missing:
        raise AnnotateError(
            f"Batch {n} isn't imported yet ({len(missing)} of its tasks have no records): "
            "export the Label Studio project and run `annotate import` first"
        )
    timed = [lead_times[cid] for cid in batch.comment_ids if lead_times[cid] is not None]
    entry = BatchLog(
        batch=n,
        first_order=batch.first_order,
        last_order=batch.last_order,
        hours=hours,
        logged_at=_now(now),
        page_equivalents=batch_page_equivalents(manifest, batch),
        claims=sum(kinds.get(cid, (0, 0))[0] for cid in batch.comment_ids),
        recommendations=sum(kinds.get(cid, (0, 0))[1] for cid in batch.comment_ids),
        lead_time_seconds=round(sum(t for t in timed if t is not None), 3),
        lead_time_tasks=len(timed),
    )
    old = next((b for b in log.batches if b.batch == n), None)
    if old is not None:
        entry.history = [*old.history, HoursEntry(hours=old.hours, logged_at=old.logged_at)]
    log.batches = sorted([b for b in log.batches if b.batch != n] + [entry], key=lambda b: b.batch)
    return entry


def record_stop(
    log: HoldoutLog, manifest: TaskManifest, at: str, now: datetime | None = None
) -> StopRecord:
    """Record the stopping point (design v1 §4; FR-15)."""
    if at not in STOPS:
        raise AnnotateError(f"--at must be one of {', '.join(STOPS)}")
    if not any(b.last_order >= CHECK_ORDER for b in log.batches):
        raise AnnotateError(
            f"A stop is picked after the batch that reaches order {CHECK_ORDER} is imported and "
            "logged with `annotate batch-log`"
        )
    clusters = STOPS[at]
    current = log.current_stop()
    if current is not None and clusters > current:
        raise AnnotateError(
            f"The stop can be lowered, never raised: it is {current} clusters, {at} is {clusters}"
        )
    built = len(manifest.tasks)
    if clusters < built:
        raise AnnotateError(
            f"{built} clusters are already built; a stop at {at} ({clusters}) would be below them"
        )
    record = StopRecord(at=at, clusters=clusters, recorded_at=_now(now))  # type: ignore[arg-type]
    log.stops.append(record)
    return record
