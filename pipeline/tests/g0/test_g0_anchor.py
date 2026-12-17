"""g0-unit task 6.1: the lead's anchor page (`g0 anchor`): lead.json's save and load round
trip, the replacement log and its stop rules (gate.md stop criterion 3), the page's routes,
and the command's refusals."""

import json
from pathlib import Path
from typing import Any

import g0_freeze_helper
import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from test_annotate_review import http, running
from test_g0_grid_cli import _grids, _make_set, _pilots_present
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.evaluation.g0 import anchor as a
from evidence_mapper.evaluation.g0 import cli as g0cli
from evidence_mapper.evaluation.g0.grid import AnchorFile, AnchorRule, RankedComment

runner = CliRunner()


def _anchor(sizes: list[int], k: int) -> AnchorFile:
    order = [RankedComment(comment_id=f"c{i}", sentences=n) for i, n in enumerate(sizes)]
    return AnchorFile(
        set_id="F.dev30",
        grids_sha256="g" * 64,
        rule=AnchorRule(),
        order=order,
        anchor=[r.comment_id for r in order[:k]],
        anchor_sentences=sum(sizes[:k]),
        skipped=[],
        reached_min_total=True,
    )


def _lead(af: AnchorFile) -> a.LeadFile:
    return a.new_lead(af, "h" * 64, af.grids_sha256)


# --- replacements (stop criterion 3) ---


def test_replacement_takes_the_next_unused_comment_and_is_logged() -> None:
    af = _anchor([6, 9, 9, 11, 38, 180], k=4)
    lead = _lead(af)
    rep = a.replace(lead, af, "c1")
    assert (rep.replaced, rep.by, rep.anchor_sentences) == ("c1", "c4", 6 + 38 + 9 + 11)
    assert lead.anchor == ["c0", "c4", "c2", "c3"]  # same position
    rep = a.replace(lead, af, "c4")  # a replacement can itself be replaced
    assert rep.by == "c5" and lead.anchor == ["c0", "c5", "c2", "c3"]
    assert [r.replaced for r in lead.replacements] == ["c1", "c4"]
    assert lead.stopped is None


def test_a_third_replacement_stops_the_anchor() -> None:
    af = _anchor([6, 9, 9, 11, 12, 14], k=3)
    lead = _lead(af)
    a.replace(lead, af, "c0")
    a.replace(lead, af, "c1")
    with pytest.raises(a.AnchorStopped, match="stop criterion 3"):
        a.replace(lead, af, "c2")
    assert lead.stopped is not None and "number 3" in lead.stopped.reason
    assert lead.anchor == ["c3", "c4", "c2"] and len(lead.replacements) == 2
    with pytest.raises(a.AnchorStopped, match="stopped"):  # stays stopped
        a.replace(lead, af, "c3")


def test_a_replacement_over_360_sentences_is_not_made_and_stops_the_anchor() -> None:
    af = _anchor([50, 60, 70, 255], k=3)  # 180 now; swapping c0 for c3 gives 385
    lead = _lead(af)
    with pytest.raises(a.AnchorStopped):
        a.replace(lead, af, "c0")
    assert lead.anchor == ["c0", "c1", "c2"] and lead.replacements == []
    assert lead.stopped is not None and "385" in lead.stopped.reason
    exact = _anchor([50, 60, 70, 230], k=3)  # 360 exactly is allowed
    lead = _lead(exact)
    assert a.replace(lead, exact, "c0").anchor_sentences == 360


def test_no_comment_left_stops_and_an_unknown_comment_changes_nothing() -> None:
    af = _anchor([6, 9], k=2)
    lead = _lead(af)
    with pytest.raises(a.AnchorError) as err:
        a.replace(lead, af, "c9")
    assert not isinstance(err.value, a.AnchorStopped) and lead.stopped is None
    with pytest.raises(a.AnchorStopped, match="no comment is left"):
        a.replace(lead, af, "c0")


# --- lead.json round trip ---


def test_lead_file_round_trip_and_binding(tmp_path: Path) -> None:
    af = _anchor([6, 9, 9], k=2)
    lead = _lead(af)
    labels = lead.labels("c0")
    labels.propositions.append(
        a.Proposition(id="q1", sentence="c0#s0001", kind="claim", added_at="t")  # type: ignore[arg-type]
    )
    labels.done, labels.seconds_open = True, 42.5
    a.replace(lead, af, "c1")
    a.save_lead(tmp_path, lead)
    again = a.load_lead(tmp_path, af, "h" * 64, af.grids_sha256)
    assert again == lead
    assert not a.complete(again)  # c2 isn't done
    again.labels("c2").done = True
    assert a.complete(again)
    with pytest.raises(a.AnchorError, match="different anchor order"):
        a.load_lead(tmp_path, af, "x" * 64, af.grids_sha256)
    with pytest.raises(a.AnchorError, match="different grids file"):
        a.load_lead(tmp_path, af, "h" * 64, "x" * 64)


def test_a_stopped_anchor_is_never_complete() -> None:
    af = _anchor([6, 9], k=1)
    lead = _lead(af)
    lead.labels("c0").done = True
    assert a.complete(lead)
    lead.stopped = a.Stop(at="t", reason="r")
    assert not a.complete(lead)


# --- the page and the command, on the annotation fixture ---


@pytest.fixture
def env(ann_env: AnnEnv) -> AnnEnv:
    _make_set(ann_env, "dev30", ann_env.main, ann_env.long)
    _make_set(ann_env, "task10", ann_env.rep)
    _pilots_present(ann_env)
    assert runner.invoke(app, ["g0", "grid", f"{ann_env.freeze_id}.dev30"]).exit_code == 0
    g0_freeze_helper.freeze(ann_env)
    return ann_env


def _anchor_file(env: AnnEnv) -> AnchorFile:
    path = env.data_dir / "manifests" / "g0" / "anchor.json"
    return AnchorFile.model_validate_json(path.read_text())


def _server(env: AnnEnv) -> tuple[a.ReviewServer, AnchorFile]:
    root = env.data_dir
    af = _anchor_file(env)
    s = g0cli.load_set(root, af.set_id)
    built = {b.record.comment_id: b for b in g0cli.load_texts(root, s)}
    grids = {c.comment_id: c for c in _grids(env).comments}
    asha = g0cli.sha256_file(g0cli.anchor_path(root))
    gsha = g0cli.sha256_file(g0cli.grids_path(root, s.set_id))
    server = a.anchor_server(root, lambda: a.load_lead(root, af, asha, gsha), built, grids)
    return server, af


def _cli(*args: str) -> Any:
    return runner.invoke(app, ["g0", "anchor", *args])


def _no_serve(monkeypatch: pytest.MonkeyPatch) -> None:
    def stop_at_once(self: object, *args: object, **kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("http.server.HTTPServer.serve_forever", stop_at_once)


def test_fixture_has_an_anchor(env: AnnEnv) -> None:
    assert _anchor_file(env).anchor, "the fixture's dev30 needs at least one anchor comment"


def test_page_saves_every_click_and_shows_only_escaped_text(env: AnnEnv) -> None:
    server, af = _server(env)
    cid = af.anchor[0]
    sentences = [s.unit_id for s in _grids(env).comment(cid).sentences]
    with running(server):
        code, headers, page = http(server, f"/?t={server.token}")
        assert code == 200 and "script-src 'nonce-" in headers["Content-Security-Policy"]
        html = page.decode()
        assert ANN_SENTINEL in html  # the comment text is shown, escaped
        assert "<comment_data" not in html and "lead.json" not in html
        assert http(server, "/?t=wrong")[0] == 403
        assert http(server, "/add", {"comment_id": cid}, token="wrong")[0] == 403

        code, _, body = http(
            server, "/add", {"comment_id": cid, "sentence": sentences[0], "kind": "claim"}
        )
        assert code == 200
        q1 = json.loads(body)["proposition"]["id"]
        ok = http(
            server, "/add", {"comment_id": cid, "sentence": sentences[0], "kind": "recommendation"}
        )
        q2 = json.loads(ok[2])["proposition"]["id"]
        note = f"  {ANN_SENTINEL}   words "
        assert (
            http(server, "/statement", {"comment_id": cid, "id": q2, "statement": note})[0] == 200
        )
        assert http(server, "/remove", {"comment_id": cid, "id": q1})[0] == 200
        assert http(server, "/time", {"comment_id": cid, "seconds": 14.2})[0] == 200
        assert http(server, "/time", {"comment_id": cid, "seconds": 9999})[0] == 200  # capped
        code, _, body = http(server, "/done", {"comment_id": cid})
        assert code == 200 and json.loads(body)["done"] == 1

        # Refusals: unknown comment, sentence, kind, proposition; bad seconds.
        for path, req in (
            ("/add", {"comment_id": "nope", "sentence": sentences[0], "kind": "claim"}),
            ("/add", {"comment_id": cid, "sentence": f"{cid}#s9999", "kind": "claim"}),
            ("/add", {"comment_id": cid, "sentence": sentences[0], "kind": "both"}),
            ("/remove", {"comment_id": cid, "id": q1}),
            ("/time", {"comment_id": cid, "seconds": -1}),
        ):
            assert http(server, path, req)[0] == 400, (path, req)

        # The page reloads with what was saved.
        html = http(server, f"/?t={server.token}")[2].decode()
        assert f"data-cid='{cid}' data-done='1'" in html

    lead = json.loads(a.lead_path(env.data_dir).read_text())
    got = lead["comments"][cid]
    assert got["done"] is True and got["seconds_open"] == 14.2 + a.MAX_TICK_SECONDS
    assert [(p["id"], p["sentence"], p["kind"]) for p in got["propositions"]] == [
        (q2, sentences[0], "recommendation")
    ]
    assert got["propositions"][0]["statement"] == f"{ANN_SENTINEL} words"


def test_command_serves_and_prints_ids_and_counts_only(
    env: AnnEnv, monkeypatch: pytest.MonkeyPatch
) -> None:
    _no_serve(monkeypatch)
    r = _cli("--no-browser")
    assert r.exit_code == 0, r.output
    assert "http://127.0.0.1:" in r.output and "Anchor page stopped: 0 of" in r.output
    assert ANN_SENTINEL not in r.output
    assert a.lead_path(env.data_dir).is_file()  # the start is on record


def test_command_replace_logs_and_then_stops(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    af = _anchor_file(env)
    cid = af.anchor[0]
    spare = [r.comment_id for r in af.order if r.comment_id not in af.anchor]
    r = _cli("--replace", "EPA-not-in-anchor")
    assert r.exit_code == 2 and "not in the current anchor" in r.output
    assert not a.lead_path(env.data_dir).exists()  # nothing saved
    r = _cli("--replace", cid)
    assert r.exit_code == 2  # the fixture's anchor order has no spare comment
    assert spare == [] and "no comment is left" in r.output
    lead = json.loads(a.lead_path(env.data_dir).read_text())
    assert lead["stopped"] is not None
    _no_serve(monkeypatch)
    r = _cli("--no-browser")
    assert r.exit_code == 2 and "the anchor stopped" in r.output


def test_command_refuses_once_a_scorecard_exists(env: AnnEnv) -> None:
    (env.data_dir / "manifests" / "g0" / "scorecard.draft.json").write_text("{}")
    r = _cli("--no-browser")
    assert r.exit_code == 2 and "scorecard" in r.output


def test_command_refuses_a_changed_configuration(env: AnnEnv) -> None:
    path = env.data_dir / "manifests" / "g0" / "anchor.json"
    path.write_text(path.read_text().replace('"take": 8', '"take": 9'))
    r = _cli("--no-browser")
    assert r.exit_code == 2
