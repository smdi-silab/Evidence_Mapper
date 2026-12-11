"""The holdout log: batch hours, stopping points and file hashes (spec 006 FR-15, FR-16).

`data/manifests/annotation/<freeze-id>.holdout/holdout-log.json` is committed. It holds IDs,
split orders, counts by kind, hours and dates, never text or labels beyond counts by kind.

- **Batches (FR-15):** the hours the annotator reports for a batch's pass 1, next to its
  page-equivalents (task characters / 2,900), its claim and recommendation counts, and Label
  Studio's time-open total, a secondary figure that may include idle time (spec Q8).
- **Stops (design v1 §4):** floor 30, target 75 or ceiling 100 clusters. Recorded only once a
  logged batch reaches split order 20; never raised; never below the clusters already built
  (plan decision 3). No model output or score is read.
- **Early stop (FR-26, ADR 0025):** `adopted` stops at the end of the adopted prefix, below
  the floor if need be, and names the ADR that allows it. Batches built past it are withdrawn.
- **Files:** hashes of the gitignored holdout groups, flags and review files (FR-17), so the
  pool spec can check what it reads.
"""

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, SerializerFunctionWrapHandler, model_serializer

from evidence_mapper.annotate.inputs import AnnotateError, manifests_dir
from evidence_mapper.annotate.tasks import CHARS_PER_PAGE, Batch, TaskManifest
from evidence_mapper.split.manifest import ClusterRecord

StopName = Literal["floor", "target", "ceiling", "adopted"]
STOPS: dict[str, int] = {"floor": 30, "target": 75, "ceiling": 100}
CHECK_ORDER = 20  # the batch that reaches this order times the work (design v1 §4)


class HoursEntry(BaseModel):
    hours: float
    logged_at: str


class ReviewCounts(BaseModel):
    """Reviewed-draft holdout (FR-23): how the lead answered a batch's drafted items."""

    drafted: int
    agree: int
    disagree: int
    not_sure: int
    unreviewed: int
    missed_notes: int
    redrafted: int
    review_sha256: str | None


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
    review: ReviewCounts | None = None
    note: str | None = None

    @model_serializer(mode="wrap")
    def _omit_unset(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for key in ("review", "note"):
            if data.get(key) is None:
                data.pop(key, None)  # earlier entries keep their bytes
        return data


class StopRecord(BaseModel):
    at: StopName
    clusters: int
    recorded_at: str
    adr: str | None = None  # FR-26: the ADR that allows an early stop
    withdrawn_batches: list[int] = []

    @model_serializer(mode="wrap")
    def _omit_unset(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("adr") is None:
            data.pop("adr", None)  # earlier entries keep their bytes
        if not data.get("withdrawn_batches"):
            data.pop("withdrawn_batches", None)
        return data


class Pass3ReviewLog(BaseModel):
    """Spec 008 Open question 4: the lead's pass 3 review time, logged like a batch's."""

    hours: float
    logged_at: str
    positives: int
    note: str | None = None


class HoldoutLog(BaseModel):
    set_id: str
    batches: list[BatchLog] = []
    stops: list[StopRecord] = []
    files: dict[str, str] = {}
    pass3_review: Pass3ReviewLog | None = None

    @model_serializer(mode="wrap")
    def _omit_unset(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("pass3_review") is None:
            data.pop("pass3_review", None)  # earlier logs keep their bytes
        return data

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
    review: ReviewCounts | None = None,
    note: str | None = None,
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
        review=review,
        note=note,
    )
    old = next((b for b in log.batches if b.batch == n), None)
    if old is not None:
        entry.history = [*old.history, HoursEntry(hours=old.hours, logged_at=old.logged_at)]
    log.batches = sorted([b for b in log.batches if b.batch != n] + [entry], key=lambda b: b.batch)
    return entry


def adopted_prefix(manifest: TaskManifest, adopted_tasks: int) -> int:
    """The last split order of the batches the adoption covers (FR-26). `manifest` includes
    withdrawn batches. Refuses an adoption that doesn't end on a batch boundary."""
    count = 0
    for b in sorted(manifest.batches or [], key=lambda x: x.batch):
        count += len(b.comment_ids)
        if count == adopted_tasks:
            return b.last_order
        if count > adopted_tasks:
            break
    raise AnnotateError(
        f"The adoption covers {adopted_tasks} tasks, which doesn't end on a batch boundary"
    )


def record_stop(
    log: HoldoutLog,
    manifest: TaskManifest,
    at: str,
    now: datetime | None = None,
    *,
    adr: str | None = None,
    adopted_order: int | None = None,
) -> StopRecord:
    """Record the stopping point (design v1 §4; FR-15). `adopted` (FR-26) stops at
    `adopted_order`, the end of the adopted prefix, and needs `adr`; the caller withdraws the
    batches built past it."""
    if at == "adopted":
        return _record_early_stop(log, adr, adopted_order, now)
    if adr is not None:
        raise AnnotateError("--adr is only for --at adopted")
    if at not in STOPS:
        raise AnnotateError(f"--at must be one of {', '.join([*STOPS, 'adopted'])}")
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


def _record_early_stop(
    log: HoldoutLog, adr: str | None, adopted_order: int | None, now: datetime | None
) -> StopRecord:
    if adr is None or not re.fullmatch(r"\d{4}", adr):
        raise AnnotateError("An early stop names the ADR that allows it: --adr NNNN")
    if adopted_order is None:
        raise AnnotateError("No adopted reference set: run `annotate adopt` first")
    if not any(b.last_order >= CHECK_ORDER for b in log.batches):
        raise AnnotateError(
            f"A stop is picked after the batch that reaches order {CHECK_ORDER} is imported and "
            "logged with `annotate batch-log`"
        )
    past = [b.batch for b in log.batches if b.last_order > adopted_order]
    if not any(b.last_order == adopted_order for b in log.batches):
        raise AnnotateError(f"No logged batch ends at order {adopted_order}, the adopted prefix")
    current = log.current_stop()
    if current is not None and adopted_order > current:
        raise AnnotateError(
            f"The stop can be lowered, never raised: it is {current} clusters, the adopted "
            f"prefix is {adopted_order}"
        )
    if past:
        raise AnnotateError(
            f"Batches past the adopted prefix are logged ({past}): adopt them instead"
        )
    record = StopRecord(at="adopted", clusters=adopted_order, recorded_at=_now(now), adr=adr)
    log.stops.append(record)
    return record


# Timing report (FR-16)


class Totals(BaseModel):
    hours: float
    page_equivalents: float
    occurrences: int

    @property
    def minutes_per_page(self) -> float | None:
        return round(self.hours * 60 / self.page_equivalents, 2) if self.page_equivalents else None

    @property
    def minutes_per_occurrence(self) -> float | None:
        return round(self.hours * 60 / self.occurrences, 2) if self.occurrences else None


def totals(batches: list[BatchLog]) -> Totals:
    return Totals(
        hours=round(sum(b.hours for b in batches), 3),
        page_equivalents=round(sum(b.page_equivalents for b in batches), 3),
        occurrences=sum(b.claims + b.recommendations for b in batches),
    )


def estimated_page_equivalents(
    freeze_manifest: Path, cluster: ClusterRecord, long_pages: int
) -> float:
    """Design v1 §4's metadata estimate for one cluster's representative: body characters /
    2,900, plus attachment pages with text, limited to the DS-03 sections. Reads the freeze
    manifest's metadata rows only, never comment text."""
    rep = cluster.representative
    body = 0
    pages = 0
    for line in freeze_manifest.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row.get("kind") == "comment" and row.get("item_id") == rep:
            body = int(row.get("body_chars") or 0)
        elif row.get("kind") == "attachment" and row.get("comment_id") == rep:
            with_text = row.get("pages_with_text")
            if with_text is None:
                continue
            sec = cluster.sections.get(row["attachment_id"])
            no_text = set(row.get("excluded_pages") or [])
            if sec is not None:
                if not sec.excluded:
                    pages += sum(
                        1 for lo, hi in sec.pages for p in range(lo, hi + 1) if p not in no_text
                    )
            elif (row.get("pages_total") or 0) <= long_pages:
                pages += int(with_text)
    return round(body / CHARS_PER_PAGE + pages, 3)


def remaining_to_stops(
    order: list[str], built: set[str], estimates: dict[str, float], stops: dict[str, int]
) -> dict[str, tuple[int, float]]:
    """For each stop: (clusters still to build, their estimated page-equivalents). `order`
    lists the marked clusters' representatives in split order."""
    out = {}
    for name, clusters in stops.items():
        todo = [rep for rep in order[:clusters] if rep not in built]
        out[name] = (len(todo), round(sum(estimates[r] for r in todo), 3))
    return out


def _f(x: float | None, digits: int = 2) -> str:
    return "—" if x is None else f"{x:.{digits}f}"


def render_timing(
    log: HoldoutLog,
    manifest: TaskManifest,
    remaining: dict[str, tuple[int, float]],
    built_estimate: float,
) -> str:
    """The committed timing report: hours, sizes and counts only (FR-16, FR-18)."""
    built = len(manifest.tasks)
    measured = round(sum(t.page_chars for t in manifest.tasks) / CHARS_PER_PAGE, 3)
    t = totals(log.batches)
    lines = [
        f"# Holdout annotation timing: {log.set_id}",
        "",
        "Spec 006 FR-16; experiment design v1 §4. Hours are as the annotator logged them. "
        "Counts are by kind only; this report holds no comment text and no labels. Claude "
        "(chat) re-projects the stopping points from it; it gives no projected hours itself.",
        "",
        f"- **Rubric:** {manifest.rubric_version}, SHA-256 `{manifest.rubric_sha256}`",
        f"- **Issue list:** {manifest.issue_list_version}, SHA-256 `{manifest.issue_list_sha256}`",
        f"- **Built:** {built} clusters in {len(manifest.batches or [])} batches",
        "- **Stop:** "
        + (
            f"{log.stops[-1].at} ({log.stops[-1].clusters} clusters), recorded "
            f"{log.stops[-1].recorded_at}"
            if log.stops
            else "not recorded yet"
        ),
        "",
        "## Pass 1 by batch",
        "",
        "| Batch | Orders | Hours | Page-equivalents | Claims | Recommendations | "
        "Min / page-eq. | Min / occurrence | Label Studio time open (h) |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for b in log.batches:
        bt = totals([b])
        lines.append(
            f"| {b.batch} | {b.first_order}–{b.last_order} | {_f(b.hours)} | "
            f"{_f(b.page_equivalents)} | {b.claims} | {b.recommendations} | "
            f"{_f(bt.minutes_per_page)} | {_f(bt.minutes_per_occurrence)} | "
            f"{_f(b.lead_time_seconds / 3600)} ({b.lead_time_tasks} tasks) |"
        )
    lines += [
        f"| **All logged** | | {_f(t.hours)} | {_f(t.page_equivalents)} | "
        f"{sum(b.claims for b in log.batches)} | {sum(b.recommendations for b in log.batches)} | "
        f"{_f(t.minutes_per_page)} | {_f(t.minutes_per_occurrence)} | |",
        "",
        "Minutes per page-equivalent = hours × 60 ÷ page-equivalents; minutes per occurrence = "
        "hours × 60 ÷ (claims + recommendations).",
        "",
        "## Still to annotate (estimate)",
        "",
        "Page-equivalents for clusters not yet built are **estimates** from freeze and split "
        "metadata (design v1 §4: body characters ÷ 2,900 plus attachment pages with text, "
        "limited to the DS-03 sections). On the clusters built so far the estimate is "
        f"{_f(built_estimate)} against {_f(measured)} measured from the task text"
        + (f" ({built_estimate / measured:.0%})." if measured else "."),
        "",
        "| Stop | Clusters | Still to build | Estimated page-equivalents |",
        "|---|---:|---:|---:|",
    ]
    for name, clusters in STOPS.items():
        left, pe = remaining[name]
        lines.append(f"| {name} | {clusters} | {left} | {_f(pe)} |")
    if log.pass3_review is not None:
        r = log.pass3_review
        lines += [
            "",
            "## Pass 3 review (spec 008, ADR 0026)",
            "",
            f"The lead reviewed {r.positives} positive labels in {_f(r.hours)} hours "
            f"(logged {r.logged_at}).",
        ]
    return "\n".join(lines) + "\n"


def timing_path(data_dir: Path, set_id: str) -> Path:
    return manifests_dir(data_dir, set_id) / "timing.md"
