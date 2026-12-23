"""g1r-qwen-review task 5.4: the whole gate on fixtures. Freeze and commit, review through the
page's routes (marks, a reason, a Missing mark, time, done), then score. Fake outputs and
grids; no model call."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from g1r_helper import RUNS, STATEMENT, commit_freeze, freeze, g1r, ready, sentences
from test_annotate_review import http, running

from evidence_mapper.evaluation.g0 import cli as g0_cli
from evidence_mapper.evaluation.g0b import review as rv
from evidence_mapper.evaluation.g1r import cli as g1r_cli

REFUSED = g0_cli.REFUSED


@pytest.fixture
def env(ann_env: AnnEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    return ready(ann_env, tmp_path, monkeypatch)


def test_freeze_review_score(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    out = freeze(monkeypatch)
    assert "10 files hashed, 2 comments" in out
    assert "isn't committed" in g1r("score", code=REFUSED)
    commit_freeze(env)

    server, review = g1r_cli.make_server(g1r_cli.load_ctx())
    lab = review.labels
    with running(server):

        def ok(path: str, body: dict[str, Any]) -> dict[str, Any]:
            code, _, reply = http(server, path, body)
            assert code == 200, (path, body, reply)
            return json.loads(reply)

        html = http(server, f"/?t={server.token}")[2].decode()
        assert STATEMENT in html and "qwen" not in html.lower()
        main, long = rv.keys(lab, env.main), rv.keys(lab, env.long)
        ok("/mark", {"comment_id": env.main, "key": main[0], "mark": "agree"})
        ok("/mark", {"comment_id": env.main, "key": main[1], "mark": "disagree"})  # the rec.
        ok("/reason", {"comment_id": env.main, "key": main[1], "reason": "wrong kind"})
        ok("/mark", {"comment_id": env.main, "key": main[2], "mark": "agree"})
        ok("/missing", {"comment_id": env.main, "sentence": sentences(env, env.main)[1],
                        "kind": "recommendation"})  # fmt: skip
        ok("/time", {"comment_id": env.main, "seconds": 30})
        assert ok("/done", {"comment_id": env.main})["done"] == 1
        assert http(server, "/done", {"comment_id": env.long})[0] == 400  # unmarked
        ok("/mark", {"comment_id": env.long, "key": long[0], "mark": "agree"})
        ok("/time", {"comment_id": env.long, "seconds": 30})
        got = ok("/done", {"comment_id": env.long})
        assert (got["done"], got["total"], got["marked"], got["propositions"]) == (2, 2, 4, 4)

    saved = rv.ReviewFile.model_validate_json((env.data_dir / g1r_cli.REVIEW_FILE).read_text())
    assert rv.complete(saved, lab, [env.main, env.long])
    assert STATEMENT not in json.dumps(saved.model_dump()) and ANN_SENTINEL not in str(saved)

    out = g1r("score")
    assert "D: 2/5, DIRECTIONAL; clears False" in out  # 1 Disagree + 1 Missing; under 150
    assert "Disagree 1, Missing 1; Missing rate 1/5" in out
    assert f"Run agreement with {RUNS[1]}: 6/7" in out
    card = json.loads(g1r_cli.scorecard_path(env.data_dir).read_text())
    d = card["disagree"]
    assert d["reason_counts"]["wrong kind"] == {"x": 1, "n": 1, "value": 1.0}
    assert d["by_kind"]["recommendation"]["x"] == 2 and d["minutes_open"] == 1.0
    assert "never overwritten" in g1r("score", code=REFUSED)
