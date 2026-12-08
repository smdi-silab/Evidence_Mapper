"""Fixture freeze, split, issue list and Label Studio exports for spec 006 tests.

Only made-up text. Bodies and attachment pages carry sentinel strings, so tests can check that
no comment text reaches committed files, stdout or logs (AC-11). The body of the main comment
holds a character outside the Basic Multilingual Plane: Label Studio 1.23.2 exports code-point
offsets (measured in the setup check, T1b), and a UTF-16 reading would shift every later span.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fake_api import pdf_bytes
from fake_docket import FakeComment
from fake_freeze import build_freeze

from evidence_mapper.split.manifest import (
    ClusterRecord,
    GitInfo,
    Member,
    SectionRecord,
    SplitManifest,
    SplitParams,
    split_path,
)
from evidence_mapper.split.strata import Stratum
from evidence_mapper.split.text import load_freeze, splits_dir

ANN_SENTINEL = "SENTINEL-ANNOT-TEXT-7c2d"
FISH = "\U0001f41f"  # outside the BMP: two UTF-16 code units, one Python character

BODY = (
    f"{ANN_SENTINEL} The proposed oxygen criteria are too strict {FISH} for small utilities. "
    "EPA should extend the compliance schedule by ten years because costs are high."
)
ATT1 = [
    "Page one says the monitoring record covers only one summer season.",
    None,  # no text layer
    "Page three says sturgeon need more oxygen in the spawning reach.",
]
ATT2 = ["Second attachment first page about ammonia limits.", "Its last page about costs."]
LONG_PAGES = 18
LONG_SECTIONS = [(2, 3), (17, 17)]


@dataclass
class AnnEnv:
    data_dir: Path
    freeze_id: str
    split_id: str
    issues_path: Path
    main: str  # body + two attachments (AC-1)
    long: str  # an 18-page attachment with registered sections (AC-3)
    rep: str  # a cluster's representative
    member: str  # a non-representative member of that cluster
    holdout: str  # a holdout representative
    ids: dict[str, str] = field(default_factory=dict)


def _write_split(data_dir: Path, freeze_id: str, clusters: list[dict[str, Any]]) -> str:
    freeze = load_freeze(data_dir, freeze_id)
    stratum = Stratum(length="x", attachment=False, submitter="individual", long_attachment=False)
    records = [
        ClusterRecord(
            cluster_id=f"cl:{c['members'][0]}",
            representative=c["members"][0],
            size=len(c["members"]),
            members=[
                Member(comment_id=m, clustering_text_sha256="0" * 64, attachment_sha256=[])
                for m in c["members"]
            ],
            stratum=stratum,
            stratum_key=stratum.key,
            side=c["side"],
            order=c.get("order", i),
            annotate=c.get("annotate", False),
            sections=c.get("sections", {}),
        )
        for i, c in enumerate(clusters)
    ]
    split_id = f"{freeze_id}.split1"
    manifest = SplitManifest(
        split_id=split_id,
        freeze_id=freeze_id,
        freeze_manifest_sha256=freeze.manifest_sha256,
        created_at="2099-05-01T00:00:00+00:00",
        tool_version="0.1.0",
        git=GitInfo(),
        params=SplitParams(
            seed=1,
            shingle_words=5,
            sketch_size=256,
            threshold=0.9,
            holdout_share="3/5",
            length_buckets=[200, 1000, 5000],
            long_attachment_pages=15,
            targets={},
            clustering_text="v1",
            normalization="v1",
            submitter_groups={},
        ),
        review_sha256="0" * 64,
        sections_sha256=None,
        counts={},
        skipped_merges=[],
        clusters=records,
    )
    path = split_path(splits_dir(data_dir), split_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    return split_id


ISSUES = {
    "version": "v0",
    "source": "fixture",
    "issues": [
        {"id": "ISS-CRIT", "label": "Criteria values", "definition": "Made up."},
        {"id": "ISS-COST", "label": "Costs", "definition": "Made up."},
    ],
}


def build_ann_env(tmp_path: Path) -> AnnEnv:
    main = FakeComment(700, body=BODY, attachments=["pdf", "pdf"])
    long_c = FakeComment(701, body=f"{ANN_SENTINEL} See attached.", attachments=["pdf"])
    rep = FakeComment(702, body=f"{ANN_SENTINEL} I support the proposed criteria.")
    member = FakeComment(703, body=f"{ANN_SENTINEL} I support the proposed criteria!")
    holdout = FakeComment(704, body=f"{ANN_SENTINEL} Holdout text never read.")
    files = {
        main.file_name(1): pdf_bytes(ATT1),
        main.file_name(2): pdf_bytes(ATT2),
        long_c.file_name(1): pdf_bytes(
            [f"Long page {n} on river flows and dissolved oxygen." for n in range(1, 19)]
        ),
    }
    data_dir, freeze_id = build_freeze(tmp_path, [main, long_c, rep, member, holdout], files)
    freeze = load_freeze(data_dir, freeze_id)
    long_att = freeze.comments[long_c.id].attachments[0].attachment_id
    split_id = _write_split(
        data_dir,
        freeze_id,
        [
            {"members": [main.id], "side": "dev"},
            {
                "members": [long_c.id],
                "side": "dev",
                "sections": {long_att: SectionRecord(pages=LONG_SECTIONS)},
            },
            {"members": [rep.id, member.id], "side": "dev"},
            {"members": [holdout.id], "side": "holdout"},
        ],
    )
    issues_path = data_dir / "manifests" / "issues" / "issues.v0.json"
    issues_path.parent.mkdir(parents=True, exist_ok=True)
    issues_path.write_text(json.dumps(ISSUES, indent=2), encoding="utf-8")
    return AnnEnv(
        data_dir=data_dir,
        freeze_id=freeze_id,
        split_id=split_id,
        issues_path=issues_path,
        main=main.id,
        long=long_c.id,
        rep=rep.id,
        member=member.id,
        holdout=holdout.id,
    )


# Label Studio exports (shape of label-studio 1.23.2; see plan 006)


def utf16(text: str, i: int) -> int:
    """UTF-16 code units before Python offset `i`, as JS counts them. Label Studio 1.23.2 does
    NOT export these (it exports code points); tests use this to build a wrong export."""
    return len(text[:i].encode("utf-16-le")) // 2


@dataclass
class R:
    """One region to put in an export: `find` locates it in the task text (nth occurrence),
    or `span` gives Python offsets directly. `fields` maps control names to a string
    (TextArea) or a list (Choices)."""

    rid: str
    label: str
    find: str = ""
    nth: int = 0
    fields: dict[str, Any] = field(default_factory=dict)
    span: tuple[int, int] | None = None

    def offsets(self, text: str) -> tuple[int, int]:
        if self.span is not None:
            return self.span
        pos = -1
        for _ in range(self.nth + 1):
            pos = text.index(self.find, pos + 1)
        return pos, pos + len(self.find)


def occ_fields(
    *,
    statement: str = "A statement.",
    issue: str = "ISS-CRIT",
    evidence: str = "NO_EVIDENCE_IDENTIFIED",
    rec: bool = False,
    **extra: Any,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "statement": statement,
        "issue_primary": [issue],
        "evidence_status": [evidence],
    }
    if rec:
        out |= {
            "action_value": "extend",
            "action_status": ["explicit"],
            "target_value": "schedule",
            "target_status": ["explicit"],
            "actor_value": "EPA",
            "actor_status": ["explicit"],
        }
    out.update(extra)
    return out


EVIDENCE_FIELDS = {
    "source_type": ["attachment_content"],
    "included": ["included"],
    "link_basis": ["inferred"],
}


def export_task(
    comment_id: str,
    text: str,
    regions: list[R],
    relations: list[tuple[str, str, str]] = (),  # type: ignore[assignment]
    *,
    lead_time: float = 60.0,
    created_at: str = "2099-05-02T10:00:00Z",
    updated_at: str = "2099-05-02T10:00:00Z",
    cancelled: list[bool] | None = None,
) -> dict[str, Any]:
    result: list[dict[str, Any]] = []
    for r in regions:
        s, e = r.offsets(text)
        result.append(
            {
                "id": r.rid,
                "from_name": "region",
                "to_name": "text",
                "type": "labels",
                "origin": "manual",
                "value": {"start": s, "end": e, "text": text[s:e], "labels": [r.label]},
            }
        )
        for name, v in r.fields.items():
            kind = "choices" if isinstance(v, list) else "textarea"
            value: dict[str, Any] = {"start": s, "end": e}
            value |= {"choices": v} if kind == "choices" else {"text": [v]}
            result.append(
                {
                    "id": r.rid,
                    "from_name": name,
                    "to_name": "text",
                    "type": kind,
                    "origin": "manual",
                    "value": value,
                }
            )
    for label, a, b in relations:
        result.append(
            {"from_id": a, "to_id": b, "type": "relation", "direction": "right", "labels": [label]}
        )
    annotations = [
        {
            "id": 1,
            "completed_by": 1,
            "result": result,
            "was_cancelled": False,
            "lead_time": lead_time,
            "created_at": created_at,
            "updated_at": updated_at,
        }
    ]
    for i, c in enumerate(cancelled or []):
        annotations.append({**annotations[0], "id": 2 + i, "was_cancelled": c})
    return {"id": 1, "data": {"comment_id": comment_id, "text": text}, "annotations": annotations}


def write_export(path: Path, tasks: list[dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")
    return path


# Holdout fixture (spec 006 FR-12 to FR-18)

HOLDOUT_CLUSTERS = 25
HOLDOUT_LONG_ORDER = 3  # its representative has an 18-page attachment with sections
HOLDOUT_PAIR_ORDER = 1  # a cluster of two: representative and member
ISSUES_V1 = {**ISSUES, "version": "v1"}


@dataclass
class HoldoutEnv:
    data_dir: Path
    freeze_id: str
    split_id: str
    issues_path: Path
    dev: str  # a dev representative
    reps: list[str]  # holdout representatives by split order (index 0 is order 1)
    member: str  # the non-representative member of the order-1 cluster
    unmarked: str  # a holdout representative after the marked prefix

    @property
    def set_id(self) -> str:
        return f"{self.freeze_id}.holdout"


def build_holdout_env(tmp_path: Path) -> HoldoutEnv:
    """One dev cluster, 25 marked holdout clusters (orders 1 to 25) and one unmarked holdout
    cluster (order 26). Made-up text with sentinels."""
    dev = FakeComment(800, body=f"{ANN_SENTINEL} Dev comment about costs.")
    reps = [
        FakeComment(
            810 + k,
            body=f"{ANN_SENTINEL} Holdout comment {k} says criteria are too strict. "
            f"EPA should delay the rule {k}.",
            attachments=["pdf"] if k == HOLDOUT_LONG_ORDER else [],
        )
        for k in range(1, HOLDOUT_CLUSTERS + 1)
    ]
    member = FakeComment(899, body=f"{ANN_SENTINEL} Holdout comment 1 copy.")
    unmarked = FakeComment(898, body=f"{ANN_SENTINEL} Unmarked holdout comment.")
    long_rep = reps[HOLDOUT_LONG_ORDER - 1]
    files = {
        long_rep.file_name(1): pdf_bytes(
            [f"Holdout long page {n} on dissolved oxygen." for n in range(1, LONG_PAGES + 1)]
        )
    }
    data_dir, freeze_id = build_freeze(tmp_path, [dev, *reps, member, unmarked], files)
    freeze = load_freeze(data_dir, freeze_id)
    long_att = freeze.comments[long_rep.id].attachments[0].attachment_id
    clusters: list[dict[str, Any]] = [{"members": [dev.id], "side": "dev", "order": 1}]
    for k, c in enumerate(reps, start=1):
        members = [c.id, member.id] if k == HOLDOUT_PAIR_ORDER else [c.id]
        entry: dict[str, Any] = {
            "members": members,
            "side": "holdout",
            "order": k,
            "annotate": True,
        }
        if k == HOLDOUT_LONG_ORDER:
            entry["sections"] = {long_att: SectionRecord(pages=LONG_SECTIONS)}
        clusters.append(entry)
    clusters.append({"members": [unmarked.id], "side": "holdout", "order": HOLDOUT_CLUSTERS + 1})
    split_id = _write_split(data_dir, freeze_id, clusters)
    issues_path = data_dir / "manifests" / "issues" / "issues.v1.json"
    issues_path.parent.mkdir(parents=True, exist_ok=True)
    issues_path.write_text(json.dumps(ISSUES_V1, indent=2), encoding="utf-8")
    return HoldoutEnv(
        data_dir=data_dir,
        freeze_id=freeze_id,
        split_id=split_id,
        issues_path=issues_path,
        dev=dev.id,
        reps=[c.id for c in reps],
        member=member.id,
        unmarked=unmarked.id,
    )
