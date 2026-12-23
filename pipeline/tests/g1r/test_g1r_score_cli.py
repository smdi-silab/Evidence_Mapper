"""g1r-qwen-review task 5.3: `g1r score` writes the scorecard once, from a clean tree and the
committed freeze, holding counts, ratios, hashes and minutes open, and no statement or text.
It refuses an incomplete review (naming the comments) and an existing scorecard."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from g1r_helper import (
    DIRTY,
    RUNS,
    STATEMENT,
    commit_freeze,
    complete_review,
    freeze,
    g1r,
    ready,
)

from evidence_mapper.evaluation.g0 import cli as g0_cli
from evidence_mapper.evaluation.g1r import cli as g1r_cli

REFUSED = g0_cli.REFUSED


@pytest.fixture
def env(ann_env: AnnEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    ready(ann_env, tmp_path, monkeypatch)
    freeze(monkeypatch)
    commit_freeze(ann_env)
    return ann_env


def test_refused_before_and_during_the_review(env: AnnEnv) -> None:
    assert "no review yet" in g1r("score", code=REFUSED)
    g1r_cli.make_server(g1r_cli.load_ctx())[0].httpd.server_close()  # the page was opened
    out = g1r("score", code=REFUSED)
    assert "the review isn't complete (2 of 2 comments)" in out
    assert f"{env.main}: 3 propositions unmarked, not marked done" in out
    assert f"{env.long}: 1 propositions unmarked, not marked done" in out
    assert not g1r_cli.scorecard_path(env.data_dir).exists()


def test_dirty_tree_refused(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    complete_review(env)
    monkeypatch.setattr(g1r_cli, "git_info", lambda: DIRTY)
    assert "uncommitted changes" in g1r("score", code=REFUSED)


def test_scorecard_written_once_with_no_text(env: AnnEnv) -> None:
    complete_review(env, disagree=1)
    out = g1r("score")
    assert "D: 2/5, DIRECTIONAL; clears False" in out
    assert "Disagree 1, Missing 1; Missing rate 1/5" in out
    assert f"Run agreement with {RUNS[1]}: 6/7" in out  # run 2: one claim fewer
    assert f"Run agreement with {RUNS[2]}: 6/8" in out  # run 3: one kind changed
    path = g1r_cli.scorecard_path(env.data_dir)
    body = path.read_text()
    assert STATEMENT not in body and ANN_SENTINEL not in body and "statement" not in body
    card = json.loads(body)
    assert card["run_id"] == RUNS[0] and card["comment_ids"] == [env.main, env.long]
    d = card["disagree"]
    assert (d["d"]["x"], d["d"]["n"], d["status"]) == (2, 5, "DIRECTIONAL")
    assert d["minutes_open"] == 2.0 and d["missing_rate"] == {"x": 1, "n": 5, "value": 0.2}
    assert {"frozen", "review", "outputs:run1", "dev30_grids"} <= set(card["inputs"])
    assert card["seeds"] == {"bootstrap_b": 10_000, "bootstrap_seed": 20261224}
    assert card["passes"] is False
    assert "never overwritten" in g1r("score", code=REFUSED)
    assert path.read_text() == body
