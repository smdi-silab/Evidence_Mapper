"""g1r-qwen-review task 5.1: `g1r review` refuses without a committed freeze, serves with one,
prints counts only, and the page holds no model or reader name."""

from __future__ import annotations

from pathlib import Path

import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from g1r_helper import RUNS, STATEMENT, commit_freeze, freeze, g1r, ready
from test_annotate_review import http, running

from evidence_mapper.evaluation.g0 import cli as g0_cli
from evidence_mapper.evaluation.g1r import cli as g1r_cli
from evidence_mapper.evaluation.g1r import constants as k

REFUSED = g0_cli.REFUSED


@pytest.fixture
def env(ann_env: AnnEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    return ready(ann_env, tmp_path, monkeypatch)


def _no_serve(monkeypatch: pytest.MonkeyPatch) -> None:
    def stop_at_once(self: object, *args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("http.server.HTTPServer.serve_forever", stop_at_once)


def _review_file(env: AnnEnv) -> Path:
    return env.data_dir / g1r_cli.REVIEW_FILE


def test_refused_without_a_freeze_or_its_commit(
    env: AnnEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _no_serve(monkeypatch)
    assert "no G1r freeze" in g1r("review", "--no-browser", code=REFUSED)
    freeze(monkeypatch)
    assert "isn't committed" in g1r("review", "--no-browser", code=REFUSED)
    assert not _review_file(env).exists()


def test_serves_with_a_committed_freeze_and_prints_counts_only(
    env: AnnEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    freeze(monkeypatch)
    commit_freeze(env)
    _no_serve(monkeypatch)
    out = g1r("review", "--no-browser")
    assert "Review: 2 comments, 4 propositions; 0 comments done, 0 propositions marked" in out
    assert "http://127.0.0.1:" in out
    assert "Review page stopped: 0 of 2 comments done, 0 of 4 propositions marked" in out
    assert _review_file(env).is_file()
    body = _review_file(env).read_text()
    assert STATEMENT not in body and ANN_SENTINEL not in body


def test_changed_constant_refused_before_the_page(
    env: AnnEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    freeze(monkeypatch)
    commit_freeze(env)
    monkeypatch.setattr(k, "BOOTSTRAP_SEED", 1)
    _no_serve(monkeypatch)
    assert "scoring.bootstrap_seed" in g1r("review", "--no-browser", code=REFUSED)
    assert not _review_file(env).exists()


def test_page_holds_no_model_or_reader_name(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    freeze(monkeypatch)
    commit_freeze(env)
    server, _ = g1r_cli.make_server(g1r_cli.load_ctx())
    with running(server):
        code, _, page = http(server, f"/?t={server.token}")
    html = page.decode()
    assert code == 200 and STATEMENT in html and ANN_SENTINEL in html  # shown, escaped
    assert k.PAGE_TITLE in html and "docs/g1r/lead-review.md" in html
    low = html.lower()
    for word in ("qwen", "opus", "sonnet", "claude", "reader", "bedrock", "g0b", *RUNS):
        assert word.lower() not in low, word
