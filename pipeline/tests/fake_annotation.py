"""Fixture freeze, split, issue list and Label Studio exports for spec 006 tests.

Only made-up text. Bodies and attachment pages carry sentinel strings, so tests can check that
no comment text reaches committed files, stdout or logs (AC-11). The body of the main comment
holds a character outside the Basic Multilingual Plane, so Label Studio's UTF-16 offsets
differ from Python's (plan 006).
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
            order=i,
            annotate=False,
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
