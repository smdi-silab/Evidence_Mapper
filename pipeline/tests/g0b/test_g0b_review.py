"""g0b-acceptability task 6.1: the lead's review page (`g0b review`): review.json's save and
load round trip, the completeness check, the hash binding to reader A's labels, the refusal
before import, and the page's routes."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from g0b_helper import (
    anchor_grids,
    anchor_sid,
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

REFUSED = g0_cli.REFUSED
STATEMENT = "reader statement shown on the page"


@pytest.fixture
def env(ann_env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    setup(ann_env, monkeypatch)
    freeze(ann_env, monkeypatch)
    return ann_env


def _sentences(env: AnnEnv) -> list[str]:
    return [s.unit_id for s in anchor_grids(env).comment(env.long).sentences]


def _import_a(env: AnnEnv, name: str = "a.json", second: str = "claim") -> None:
    s = _sentences(env)
    body = labels(
        anchor_sid(env),
        {env.long: {s[0]: [("claim", STATEMENT), (second, "two")], s[1]: [("claim", "three")]}},
    )
    import_labels(env, "anchor", "a", write_labels(env, name, body))


def _server(env: AnnEnv) -> tuple[rv.ReviewServer, rv.ReaderLabels, list[str]]:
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
    return server, lab, rs.comment_ids


def _no_serve(monkeypatch: pytest.MonkeyPatch) -> None:
    def stop_at_once(self: object, *args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("http.server.HTTPServer.serve_forever", stop_at_once)


def _saved(env: AnnEnv) -> rv.ReviewFile:
    return rv.ReviewFile.model_validate_json(rv.review_path(env.data_dir).read_text())


def test_refused_before_reader_a_is_imported(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    _no_serve(monkeypatch)
    out = g0b(env, "review", "--no-browser", code=REFUSED)
    assert "reader A's anchor reads aren't all imported" in out
    assert not rv.review_path(env.data_dir).exists()


def test_page_round_trip_and_completeness(env: AnnEnv) -> None:
    _import_a(env)
    server, lab, ids = _server(env)
    s = _sentences(env)
    cid = env.long
    k0, k1, k2 = rv.prop_key(s[0], 0), rv.prop_key(s[0], 1), rv.prop_key(s[1], 0)
    assert rv.keys(lab, cid) == [k0, k1, k2]
    with running(server):
        code, headers, page = http(server, f"/?t={server.token}")
        html = page.decode()
        assert code == 200 and "script-src 'nonce-" in headers["Content-Security-Policy"]
        assert ANN_SENTINEL in html and STATEMENT in html  # text and statements, escaped
        for word in ("opus", "sonnet", "claude", "reader A"):
            assert word not in html.lower().replace("reader a's", "")
        assert "it repeats another proposition listed on the same sentence" in html
        assert http(server, "/mark", {"comment_id": cid, "key": k0, "mark": "agree"}, "x")[0] == 403

        def ok(path: str, body: dict[str, Any]) -> dict[str, Any]:
            code, _, reply = http(server, path, {"comment_id": cid, **body})
            assert code == 200, (path, body, reply)
            return json.loads(reply)

        ok("/mark", {"key": k0, "mark": "agree"})
        ok("/mark", {"key": k1, "mark": "disagree"})
        ok("/reason", {"key": k1, "reason": "repeat on this sentence"})
        m1 = ok("/missing", {"sentence": s[1], "kind": "recommendation"})["missing"]["id"]
        m2 = ok("/missing", {"sentence": s[0], "kind": "claim"})["missing"]["id"]
        ok("/unmissing", {"id": m2})
        ok("/time", {"seconds": 12.5})
        # Next comment is refused while a proposition has no mark.
        code, _, reply = http(server, "/done", {"comment_id": cid})
        assert code == 400 and "1 propositions" in json.loads(reply)["error"]
        assert not rv.complete(_saved(env), lab, ids)
        got = ok("/mark", {"key": k2, "mark": "agree"})
        assert got["marked"] == got["propositions"] == 3
        assert ok("/done", {})["done"] == 1

        for path, body in (
            ("/mark", {"comment_id": "nope", "key": k0, "mark": "agree"}),
            ("/mark", {"comment_id": cid, "key": f"{s[0]}/9", "mark": "agree"}),
            ("/mark", {"comment_id": cid, "key": k0, "mark": "maybe"}),
            ("/reason", {"comment_id": cid, "key": k0, "reason": "other"}),  # an Agree
            ("/reason", {"comment_id": cid, "key": k1, "reason": "nope"}),
            ("/missing", {"comment_id": cid, "sentence": f"{cid}#s9999", "kind": "claim"}),
            ("/missing", {"comment_id": cid, "sentence": s[0], "kind": "both"}),
            ("/unmissing", {"comment_id": cid, "id": m2}),
            ("/time", {"comment_id": cid, "seconds": -1}),
        ):
            assert http(server, path, body)[0] == 400, (path, body)
        html = http(server, f"/?t={server.token}")[2].decode()
        assert f"data-cid='{cid}' data-done='1'" in html

    saved = _saved(env)
    assert rv.complete(saved, lab, ids)
    cr = saved.comments[cid]
    assert {k: m.mark.value for k, m in cr.marks.items()} == {
        k0: "agree",
        k1: "disagree",
        k2: "agree",
    }
    assert (
        cr.marks[k1].reason is not None and cr.marks[k1].reason.value == "repeat on this sentence"
    )
    assert [(m.id, m.sentence, m.kind.value) for m in cr.missing] == [(m1, s[1], "recommendation")]
    assert cr.seconds_open == 12.5
    body = rv.review_path(env.data_dir).read_text()
    assert ANN_SENTINEL not in body and STATEMENT not in body
    # The saved review loads again against the same labels.
    again = rv.load_review(env.data_dir, saved.set_id, saved.grids_sha256, lab)
    assert again.comments[cid].marks == cr.marks


def test_changed_labels_refuse_the_old_review(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    """Reader A's labels change after the review began (a superseding re-read): refused."""
    _import_a(env)
    server, lab, _ = _server(env)  # writes review.json, bound to the first labels file
    server.httpd.server_close()
    reads = g0b_cli.load_reads(env.data_dir)
    old = reads.imports[-1]
    body = (env.data_dir / old.stored).read_text() + "\n"
    sha = hashlib.sha256(body.encode()).hexdigest()
    stored = old.stored.rsplit("/", 1)[0] + f"/{sha[:16]}.json"
    (env.data_dir / stored).write_text(body)
    reads.imports[-1] = old.model_copy(update={"labels_sha256": sha, "stored": stored})
    g0b_cli.reads_path(env.data_dir).write_text(reads.model_dump_json(indent=2))
    _no_serve(monkeypatch)
    out = g0b(env, "review", "--no-browser", code=REFUSED)
    assert "different reader A labels" in out and env.long in out


def test_command_serves_and_prints_ids_and_counts_only(
    env: AnnEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _import_a(env)
    _no_serve(monkeypatch)
    out = g0b(env, "review", "--no-browser")
    assert "http://127.0.0.1:" in out and "Review page stopped: 0 of 1 comments done" in out
    assert "0 of 3 propositions marked" in out
    assert STATEMENT not in out
    assert rv.review_path(env.data_dir).is_file()
