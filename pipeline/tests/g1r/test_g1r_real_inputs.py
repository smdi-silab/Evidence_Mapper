"""g1r-qwen-review task 3.2: on the real inputs, run 1 gives gate.md's counts (Stage and
inputs): 28 comments, 33 calls, 180 propositions (115 claims, 65 recommendations), and 26
comments with at least one proposition. Skipped where `data/work/` isn't present (CI).

Counts only: nothing here prints a statement or comment text.
"""

from __future__ import annotations

import json

import pytest

from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation.g0.grid import GridsFile
from evidence_mapper.evaluation.g1r import constants as k
from evidence_mapper.evaluation.g1r import labels as lb

DATA = REPO_ROOT / "data"
OUTPUTS = DATA / "work" / "runs" / k.RUN_ID / "g0-outputs.json"
GRIDS = DATA / "manifests" / "g0" / "EPA-HQ-OW-2023-0222.v1.dev30.grids.json"
TASKS = DATA / "manifests" / "annotation" / "EPA-HQ-OW-2023-0222.v1.dev30" / "tasks.json"

pytestmark = pytest.mark.skipif(not OUTPUTS.is_file(), reason="data/work/ isn't present")


def test_run1_counts_match_gate() -> None:
    assert lb.outputs_sha256(OUTPUTS) == k.OUTPUTS_SHA256
    dev30 = [t["comment_id"] for t in json.loads(TASKS.read_text())["tasks"]]
    ids = [c for c in dev30 if c not in k.EXCLUDED]
    assert len(dev30) == 30 and len(ids) == k.N_COMMENTS == 28
    gf = GridsFile.model_validate_json(GRIDS.read_text())
    grids = {c.comment_id: c for c in gf.comments}
    assert sum(len(grids[c].sentences) for c in ids) == 187
    calls = json.loads(OUTPUTS.read_text())["calls"]
    assert sum(1 for c in calls if c["comment_id"] in ids) == 33
    lab = lb.qwen_labels(OUTPUTS, grids, ids)
    assert lb.counts(lab) == {
        "comments": 28,
        "propositions": 180,
        "claims": 115,
        "recommendations": 65,
        "comments_with_propositions": 26,
    }
