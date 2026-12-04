"""Annotation timing (spec 006, FR-9; AC-12; assumption A-05).

From Label Studio's per-annotation `lead_time` (seconds; label-studio 1.23.2), recorded in
the committed import manifest:
- pass 1: minutes per page-equivalent (2,900 characters of page text, headers excluded),
  projected onto the design §4 budget of about 125 page-equivalents. The projection is an
  assumption-laden estimate and is labeled so;
- pass 3: minutes per pair.

Rates use only the tasks that have a `lead_time`; with none, there is no rate (an export
made outside Label Studio, such as the Claude pilot of ADR 0018, has none).

`lead_time` counts time with the task open, which may include idle time. Annotations updated
well after they were created (reopened and saved again) are flagged, because their lead time
may be inflated (plan 006, Risks).
"""

from datetime import datetime

from pydantic import BaseModel

from evidence_mapper.annotate.ls_import import ImportManifest
from evidence_mapper.annotate.tasks import CHARS_PER_PAGE

BUDGET_PAGE_EQUIVALENTS = 125
EDIT_GRACE_SECONDS = 60


class Timing(BaseModel):
    annotator: str
    pass_no: int
    tasks: int
    seconds: float
    page_chars: int
    timed_tasks: int
    timed_page_chars: int
    missing_lead_time: list[str]
    edited: list[str]

    @property
    def minutes(self) -> float:
        return self.seconds / 60

    @property
    def page_equivalents(self) -> float:
        return self.page_chars / CHARS_PER_PAGE

    @property
    def minutes_per_page(self) -> float | None:
        """Over the tasks that have a lead time only; None when none has."""
        if not self.timed_page_chars:
            return None
        return self.minutes / (self.timed_page_chars / CHARS_PER_PAGE)

    @property
    def minutes_per_task(self) -> float | None:
        return self.minutes / self.timed_tasks if self.timed_tasks else None

    @property
    def projected_hours(self) -> float | None:
        mpp = self.minutes_per_page
        return mpp * BUDGET_PAGE_EQUIVALENTS / 60 if mpp is not None else None


def _edited(created: str | None, updated: str | None) -> bool:
    if not created or not updated:
        return False
    try:
        c = datetime.fromisoformat(created.replace("Z", "+00:00"))
        u = datetime.fromisoformat(updated.replace("Z", "+00:00"))
    except ValueError:
        return False
    return (u - c).total_seconds() > EDIT_GRACE_SECONDS


def timings(manifest: ImportManifest) -> list[Timing]:
    out = []
    for key in sorted(manifest.imports):
        entry = manifest.imports[key]
        rows = entry.timing
        item = "comment_id" if entry.pass_no == 1 else "pair_id"
        out.append(
            Timing(
                annotator=entry.annotator,
                pass_no=entry.pass_no,
                tasks=len(rows),
                seconds=sum(float(r["lead_time"] or 0) for r in rows),
                page_chars=sum(int(r["page_chars"]) for r in rows),
                timed_tasks=sum(1 for r in rows if r.get("lead_time") is not None),
                timed_page_chars=sum(
                    int(r["page_chars"]) for r in rows if r.get("lead_time") is not None
                ),
                missing_lead_time=[r[item] for r in rows if r.get("lead_time") is None],
                edited=[r[item] for r in rows if _edited(r.get("created_at"), r.get("updated_at"))],
            )
        )
    return out
