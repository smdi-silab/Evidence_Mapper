"""g0b-acceptability tasks 7.2 and 8.1: `g0b score`'s refusals, and a dry run on the fixture
from start to finish (anchor rule, grid, tasks, import, validity, review file, score) with
fake readers and `models/fake.py`. The scorecard holds no text."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from g0b_helper import (
    anchor_grids,
    anchor_sid,
    dev30_grids,
    dev30_sid,
    freeze,
    g0b,
    import_labels,
    labels,
    setup,
    write_labels,
)
from test_annotate_review import http, running

from evidence_mapper.evaluation.g0 import cli as g0_cli
from evidence_mapper.evaluation.g0b import cli as g0b_cli
from evidence_mapper.evaluation.g0b import review as rv
from evidence_mapper.evaluation.g0b.tasks import G0bSet
from evidence_mapper.models.client import ModelRequest, Turn
from evidence_mapper.models.fake import FakeAdapter

REFUSED = g0_cli.REFUSED
STATEMENT = "statement text that must not reach the scorecard"


def _answer(req: ModelRequest, turns: list[Turn]) -> str:
    return '{"units": []}'


@pytest.fixture
def env(ann_env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    setup(ann_env, monkeypatch)
    g0b(ann_env, "tasks", "--set", "dev30")
    g0b(ann_env, "tasks", "--set", "anchor")
    freeze(ann_env, monkeypatch)
    fake = FakeAdapter(_answer)
    monkeypatch.setattr(g0_cli, "_adapter", lambda settings: fake)
    return ann_env


def _import_all(env: AnnEnv) -> None:
    d = [s.unit_id for s in dev30_grids(env).comment(env.main).sentences]
    a = [s.unit_id for s in anchor_grids(env).comment(env.long).sentences]
    dev_a = labels(dev30_sid(env), {env.main: {d[0]: [("claim", STATEMENT)]}})
    dev_b = labels(
        dev30_sid(env), {env.main: {d[0]: [("claim", "x")], d[1]: [("recommendation", "y")]}}
    )
    anc = labels(anchor_sid(env), {env.long: {a[0]: [("claim", STATEMENT), ("claim", "z")]}})
    import_labels(env, "dev30", "a", write_labels(env, "dev-a.json", dev_a))
    import_labels(env, "dev30", "b", write_labels(env, "dev-b.json", dev_b))
    import_labels(env, "anchor", "a", write_labels(env, "anc-a.json", anc))


def _review_all(env: AnnEnv, *, finish: bool) -> None:
    ctx = g0b_cli.load_ctx(env.split_id)
    rs = g0b_cli.read_set(ctx, G0bSet.anchor)
    lab = g0b_cli.anchor_labels(ctx, rs)
    sha = g0b_cli.sha256_file(rs.grids_path)
    tasks = {b.record.comment_id: b for b in g0b_cli.build(ctx, rs.comment_ids)}
    server = rv.review_server(
        env.data_dir,
        lambda: rv.load_review(env.data_dir, rs.set_id, sha, lab),
        lab,
        rs.comment_ids,
        tasks,
        rs.grids,
    )
    a = [s.unit_id for s in anchor_grids(env).comment(env.long).sentences]
    with running(server):

        def post(path: str, body: dict[str, Any]) -> None:
            code, _, reply = http(server, path, {"comment_id": env.long, **body})
            assert code == 200, reply

        post("/mark", {"key": rv.prop_key(a[0], 0), "mark": "agree"})
        if finish:
            post("/mark", {"key": rv.prop_key(a[0], 1), "mark": "disagree"})
            post("/reason", {"key": rv.prop_key(a[0], 1), "reason": "repeat on this sentence"})
            post("/missing", {"sentence": a[0], "kind": "recommendation"})
            post("/time", {"seconds": 30})
            post("/done", {})


def test_dry_run_and_refusals(env: AnnEnv) -> None:
    # Before any read: refused.
    out = g0b(env, "score", code=REFUSED)
    assert "dev30/a isn't fully imported" in out
    _import_all(env)
    # Reads in, review not started: refused.
    out = g0b(env, "score", code=REFUSED)
    assert "the review isn't complete" in out and "0 of 2 propositions marked" in out
    _review_all(env, finish=False)
    out = g0b(env, "score", code=REFUSED)
    assert "1 of 2 propositions marked" in out
    _review_all(env, finish=True)
    # Validity runs (fake), then the score.
    for n in ("1", "2", "3"):
        g0b(env, "validity", "--run", n, "--budget-usd", "0.5")
    out = g0b(env, "score")
    assert "Decision rule (A, V and D all clear): False" in out
    path = env.data_dir / "manifests" / "g0b" / "scorecard.json"
    body = path.read_text()
    for text in (body, out):
        assert ANN_SENTINEL not in text and STATEMENT not in text
    card = json.loads(body)
    # A: a and b share (s1, claim): matched 1; n_a 1, n_b 2 -> F1 2/3; under 100: DIRECTIONAL.
    a = card["agreement"]
    assert (a["f1"]["x"], a["f1"]["n"], a["status"]) == (2, 3, "DIRECTIONAL")
    # V: 3 runs of valid empty answers; under 150 calls: DIRECTIONAL.
    v = card["validity"]
    assert v["valid"]["x"] == v["valid"]["n"] > 0 and v["complete_runs"] == 3
    assert v["status"] == "DIRECTIONAL" and v["wilson_adjusted"]["n"] == v["distinct_calls"]
    # D: 1 Disagree + 1 Missing over 2 propositions + 1 Missing = 2/3.
    d = card["disagree"]
    assert (d["d"]["x"], d["d"]["n"]) == (2, 3)
    assert d["reason_counts"]["repeat on this sentence"]["x"] == 1
    assert d["minutes_open"] == 0.5 and d["status"] == "DIRECTIONAL"
    assert card["reader_models"]["anchor/a"] == ["claude-opus-5-5"]
    assert card["reader_models"]["dev30/b"] == ["claude-sonnet-5-5"]
    assert {"frozen", "review", "reads", "anchor_grids"} <= set(card["inputs"])
    assert len(card["run_manifests"]) == 3 and card["passes"] is False
    # Never overwritten.
    out = g0b(env, "score", code=REFUSED)
    assert "never overwritten" in out
