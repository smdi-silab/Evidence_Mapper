"""Spec 006 reviewed-draft holdout amendment (FR-19 to FR-24; AC-23 to AC-30; ADR 0024).
Made-up text only (fixture `holdout_env`)."""

import json
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import holdout_flow as hf
import pytest
from fake_annotation import HoldoutEnv, occ_fields
from test_annotate_holdout import SMALL_STOPS, _merge_claims

from evidence_mapper.annotate import adjudicate as adj_mod
from evidence_mapper.annotate import groups as groups_mod
from evidence_mapper.annotate import holdout as holdout_mod
from evidence_mapper.annotate import ls_import
from evidence_mapper.annotate import review as rv

DRAFT = rv.DRAFT_ANNOTATOR


def labels(
    env: HoldoutEnv,
    *,
    sentinel: str = "",
    evidence: bool = False,
    statement: dict[str, str] | None = None,
    skip: set[str] = frozenset(),  # type: ignore[assignment]
) -> Path:
    """A labels file for every built task: one claim and one recommendation per comment, with
    the same fields `holdout_flow.export_all` puts in its export. With `evidence`, each
    comment also gets an evidence region linked to its claim."""
    statement = statement or {}
    comments = []
    for cid, _ in hf.all_task_texts(env):
        if cid in skip:
            continue
        regions: list[dict[str, Any]] = [
            {
                "key": "c",
                "label": "CLAIM",
                "quote": "criteria are too strict",
                "fields": occ_fields(
                    issue="ISS-CRIT", statement=statement.get(cid, f"{sentinel} Too strict.")
                ),
            },
            {
                "key": "r",
                "label": "RECOMMENDATION",
                "quote": "EPA should delay the rule",
                "fields": occ_fields(
                    issue="ISS-COST",
                    rec=True,
                    statement=f"{sentinel} Delay.",
                    notes=f"{sentinel} note",
                ),
            },
        ]
        if evidence:
            regions.append(
                {
                    "key": "e",
                    "label": "EVIDENCE",
                    "quote": "Holdout comment",
                    "fields": {
                        "source_type": ["attachment_content"],
                        "included": ["included"],
                        "link_basis": ["inferred"],
                    },
                    "relations": [{"label": "evidence_for", "to": "c"}],
                }
            )
        comments.append({"comment_id": cid, "regions": regions})
    path = rv.labels_path(env.data_dir, env.set_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"set_id": env.set_id, "comments": comments}), encoding="utf-8")
    return path


def draft_and_import(env: HoldoutEnv, **kw: Any) -> None:
    labels(env, **kw)
    r = hf.cli("draft", env.set_id)
    assert r.exit_code == 0, r.output
    draft = rv.draft_path(env.data_dir, env.set_id)
    args = ["--set", env.set_id, "--pass", "1", "--annotator", DRAFT, "--replace"]
    r = hf.cli("import", str(draft), *args)
    assert r.exit_code == 0, r.output


def answer_all(env: HoldoutEnv, batch: int, answer: str = "agree") -> None:
    items = rv.draft_items(env.data_dir, env.set_id)
    review = rv.load_review(env.data_dir, env.set_id, batch)
    from evidence_mapper.annotate import tasks as tasks_mod

    manifest = tasks_mod.load_task_manifest(env.data_dir, env.set_id)
    cids = next(b.comment_ids for b in manifest.batches or [] if b.batch == batch)
    for oid, it in items.items():
        if it.occurrence.comment_id in cids:
            review.items[oid] = rv.ItemAnswer(
                answer=answer, item_sha256=it.sha256, answered_at="2099-01-01T00:00:00+00:00"
            )  # type: ignore[arg-type]
    rv.write_review(env.data_dir, review)


@contextmanager
def running(server: rv.ReviewServer) -> Iterator[rv.ReviewServer]:
    t = threading.Thread(target=server.httpd.serve_forever, daemon=True)
    t.start()
    try:
        yield server
    finally:
        server.httpd.shutdown()
        server.httpd.server_close()


def http(
    server: rv.ReviewServer, path: str, body: dict[str, Any] | None = None, token: str | None = None
) -> tuple[int, dict[str, str], bytes]:
    host, port = server.httpd.server_address[:2]
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"http://{host}:{port}{path}", data=data)
    if body is not None:
        req.add_header("Content-Type", "application/json")
        req.add_header("X-Review-Token", server.token if token is None else token)
    try:
        with urllib.request.urlopen(req) as resp:  # noqa: S310 (localhost test server)
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers), err.read()


# AC-23: drafts import like an export; the retired import stays in the log


def test_ac23_draft_import_equals_export_import(holdout_env: HoldoutEnv, tmp_path: Path) -> None:
    env = holdout_env
    assert hf.batch(env, 3).exit_code == 0
    assert hf.batch(env, 2).exit_code == 0
    r = hf.import_all(env, tmp_path)
    assert r.exit_code == 0, r.output
    lead = adj_mod.load_raw(env.data_dir, env.set_id, "lead")
    lead_entry = ls_import.load_import_manifest(env.data_dir, env.set_id).imports["lead.pass1"]

    r = hf.cli("retire-import", env.set_id, "--annotator", "lead", "--reason", "Replaced.")
    assert r.exit_code == 0, r.output
    draft_and_import(env)
    draft = adj_mod.load_raw(env.data_dir, env.set_id, DRAFT)

    def strip(records: list[Any]) -> list[dict[str, Any]]:
        out = [r.model_dump(mode="json") for r in records]
        for d in out:
            d.pop("annotator")
        return out

    assert strip(draft.occurrences) == strip(lead.occurrences)
    assert strip(draft.evidence_links) == strip(lead.evidence_links)
    assert adj_mod.pass1_annotators(env.data_dir, env.set_id) == [DRAFT]
    manifest = ls_import.load_import_manifest(env.data_dir, env.set_id)
    assert [x.annotator for x in manifest.retired] == ["lead"]
    assert manifest.retired[0].files == lead_entry.files  # hashes kept, committed
    assert manifest.retired[0].reason == "Replaced."
    assert not ls_import.raw_path(env.data_dir, env.set_id, "lead", 1, "occurrences").exists()


def test_ac23_retire_refusals(holdout_env: HoldoutEnv, tmp_path: Path) -> None:
    env = holdout_env
    assert hf.batch(env, 2).exit_code == 0
    r = hf.cli("retire-import", env.set_id, "--annotator", "lead", "--reason", "x")
    assert r.exit_code != 0 and "no pass 1 import from lead" in r.output


def test_draft_quote_not_found_or_ambiguous_refused(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    assert hf.batch(env, 2).exit_code == 0
    path = labels(env)
    data = json.loads(path.read_text())
    data["comments"][0]["regions"][0]["quote"] = "not in the text at all"
    data["comments"][1]["regions"][0]["quote"] = "o"  # repeats
    path.write_text(json.dumps(data))
    r = hf.cli("draft", env.set_id)
    assert r.exit_code != 0
    assert "quote not found" in r.output and "give nth" in r.output
    assert not rv.draft_path(env.data_dir, env.set_id).exists()
    data["comments"][0]["regions"][0]["quote"] = "criteria are too strict"
    data["comments"][1]["regions"][0]["nth"] = 1
    path.write_text(json.dumps(data))
    assert hf.cli("draft", env.set_id).exit_code == 0
    # A built task left out of the labels file is refused.
    labels(env, skip={env.reps[1]})
    r = hf.cli("draft", env.set_id)
    assert r.exit_code != 0 and "built but not in the labels file" in r.output


# AC-24: the server saves answers with hashes, needs the token, and is local only


def test_ac24_answer_saved_with_hash_token_and_localhost(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    assert hf.batch(env, 2).exit_code == 0
    draft_and_import(env)
    server = rv.batch_server(env.data_dir, env.set_id, 1)
    assert server.httpd.server_address[0] == "127.0.0.1"
    items = rv.draft_items(env.data_dir, env.set_id)
    oid = sorted(items)[0]
    with running(server):
        assert http(server, "/")[0] == 403  # no token
        assert http(server, "/?t=wrong")[0] == 403
        code, headers, page = http(server, f"/?t={server.token}")
        assert code == 200 and "script-src 'nonce-" in headers["Content-Security-Policy"]
        assert b"Agree" in page
        assert http(server, "/answer", {"id": oid, "answer": "agree"}, token="wrong")[0] == 403
        assert http(server, "/answer", {"id": "nope", "answer": "agree"})[0] == 400
        code, _, body = http(server, "/answer", {"id": oid, "answer": "not_sure", "note": "Hm."})
        assert code == 200 and json.loads(body)["answered"] == 1
        cid = items[oid].occurrence.comment_id
        code, _, _ = http(
            server, "/comment", {"comment_id": cid, "missed": "A list.", "done": True}
        )
        assert code == 200
    review = rv.load_review(env.data_dir, env.set_id, 1)
    saved = review.items[oid]
    assert (saved.answer, saved.note, saved.item_sha256) == ("not_sure", "Hm.", items[oid].sha256)
    assert review.comments[cid].missed == "A list." and review.comments[cid].done


# AC-25: an answer to an item that was redrafted counts as unreviewed


def test_ac25_redrafted_item_is_unreviewed(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    assert hf.batch(env, 2).exit_code == 0
    draft_and_import(env)
    answer_all(env, 1)
    assert rv.apply_review(env.data_dir, env.set_id).unreviewed == []
    draft_and_import(env, statement={env.reps[0]: "Too strict, redrafted."})
    outcome = rv.apply_review(env.data_dir, env.set_id)
    assert len(outcome.unreviewed) == 1
    assert outcome.batches[0].unreviewed == 1 and outcome.batches[0].superseded == 1


# AC-26: applying the review


def test_ac26_apply_agree_unsure_disagree_missed(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    assert hf.batch(env, 2).exit_code == 0
    draft_and_import(env, evidence=True)
    raw_before = adj_mod.raw_hashes(env.data_dir, env.set_id, [DRAFT])
    items = rv.draft_items(env.data_dir, env.set_id)
    c1, c2 = env.reps[0], env.reps[1]

    def item(cid: str, kind: str) -> rv.Item:
        return next(
            it
            for it in items.values()
            if it.occurrence.comment_id == cid and it.occurrence.kind == kind
        )

    agree, unsure = item(c1, "claim"), item(c1, "recommendation")
    disagree, unanswered = item(c2, "claim"), item(c2, "recommendation")
    assert disagree.evidence  # its evidence link goes with it
    review = rv.BatchReview(set_id=env.set_id, batch=1)
    for it, ans, note in ((agree, "agree", None), (unsure, "not_sure", "Which rule?")):
        review.items[it.occurrence.occurrence_id] = rv.ItemAnswer(
            answer=ans, note=note, item_sha256=it.sha256, answered_at="t"
        )  # type: ignore[arg-type]
    review.items[disagree.occurrence.occurrence_id] = rv.ItemAnswer(
        answer="disagree",
        note="It is a recommendation.",
        item_sha256=disagree.sha256,
        answered_at="t",
    )
    review.comments[c2] = rv.CommentReview(missed="The second sentence.")
    rv.write_review(env.data_dir, review)

    r = hf.cli("review-apply", env.set_id)
    assert r.exit_code == 0, r.output
    assert "1 agree, 1 disagree, 1 not sure, 1 unreviewed" in r.output
    out = rv.apply_review(env.data_dir, env.set_id)
    got = {o.occurrence_id: o for o in out.occurrences}
    assert got[agree.occurrence.occurrence_id] == agree.occurrence
    u = got[unsure.occurrence.occurrence_id]
    assert u.uncertain and u.notes is not None and u.notes.endswith("review: Which rule?")
    assert disagree.occurrence.occurrence_id not in got
    assert all(e.occurrence_id != disagree.occurrence.occurrence_id for e in out.evidence_links)
    assert agree.evidence and agree.evidence[0] in out.evidence_links
    assert out.unreviewed == [unanswered.occurrence.occurrence_id]
    kinds = {e.kind: e for e in out.redraft}
    assert kinds["disagree"].occurrence_id == disagree.occurrence.occurrence_id
    assert kinds["missed"].comment_id == c2
    saved = json.loads(rv.redraft_path(env.data_dir, env.set_id).read_text())
    assert len(saved["entries"]) == 2
    # Handled entries drop off the list.
    rv.handled_path(env.data_dir, env.set_id).write_text(
        json.dumps({"handled": [kinds["missed"].key]})
    )
    assert [e.kind for e in rv.apply_review(env.data_dir, env.set_id).redraft] == ["disagree"]
    assert adj_mod.raw_hashes(env.data_dir, env.set_id, [DRAFT]) == raw_before


# AC-27: adopt --reviewed waits for every answer


def test_ac27_adopt_reviewed_refuses_unanswered_then_succeeds(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    assert hf.batch(env, 2).exit_code == 0
    draft_and_import(env)
    items = rv.draft_items(env.data_dir, env.set_id)
    answer_all(env, 1)
    review = rv.load_review(env.data_dir, env.set_id, 1)
    left = sorted(items)[0]
    del review.items[left]
    rv.write_review(env.data_dir, review)
    r = hf.cli("adopt", env.set_id, "--reviewed")
    assert r.exit_code != 0 and left in r.output
    answer_all(env, 1)
    r = hf.cli("adopt", env.set_id, "--reviewed")
    assert r.exit_code == 0, r.output
    ref = adj_mod.load_adjudicated_occurrences(env.data_dir, env.set_id)
    reviewed = rv.apply_review(env.data_dir, env.set_id).occurrences
    assert [o.model_copy(update={"annotator": DRAFT}) for o in ref] == reviewed
    assert adj_mod.adoption_current(env.data_dir, env.set_id)
    summary = json.loads(adj_mod.adoption_path(env.data_dir, env.set_id).read_text())
    assert summary["source"] == "reviewed" and summary["review"]["agree"] == len(items)
    # Changing an answer afterwards makes the adoption stale.
    review = rv.load_review(env.data_dir, env.set_id, 1)
    review.items[left] = review.items[left].model_copy(update={"answer": "disagree"})
    rv.write_review(env.data_dir, review)
    assert not adj_mod.adoption_current(env.data_dir, env.set_id)
    assert hf.cli("adopt", env.set_id, "--reviewed", "--annotator", "x").exit_code != 0


# AC-28: the batch log holds review counts and the review file's hash


def test_ac28_batch_log_review_counts_and_hash(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    assert hf.batch(env, 2).exit_code == 0
    draft_and_import(env)
    answer_all(env, 1)
    r = hf.cli("batch-log", env.set_id, "--batch", "1", "--hours", "0.5", "--note", "Review time.")
    assert r.exit_code == 0, r.output
    log = holdout_mod.load_log(env.data_dir, env.set_id)
    entry = log.batches[0]
    assert entry.review is not None and entry.note == "Review time."
    assert (entry.review.drafted, entry.review.agree, entry.review.unreviewed) == (4, 4, 0)
    assert entry.review.review_sha256 == rv.review_sha256(env.data_dir, env.set_id, 1)


def test_batch_log_without_review_keeps_its_bytes(holdout_env: HoldoutEnv, tmp_path: Path) -> None:
    env = holdout_env
    assert hf.batch(env, 2).exit_code == 0
    assert hf.import_all(env, tmp_path).exit_code == 0
    assert hf.log_batch(env, 1, 1.0).exit_code == 0
    raw = json.loads(holdout_mod.log_path(env.data_dir, env.set_id).read_text())
    assert "review" not in raw["batches"][0] and "note" not in raw["batches"][0]


# AC-29: the pass 2 page writes the files groups-review checks


def test_ac29_groups_page_answers_pass_groups_review(
    holdout_env: HoldoutEnv, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(holdout_mod, "STOPS", SMALL_STOPS)
    env = holdout_env
    hf.to_pass2(env, tmp_path)
    assert hf.cli("groups", env.set_id, "--proposer", "lead").exit_code == 0
    _merge_claims(env, [(0, 1), (2, 3)])
    assert hf.cli("groups", env.set_id).exit_code == 0
    gf = groups_mod.load_groups(env.data_dir, env.set_id)
    assert gf is not None
    multi = groups_mod.multi_member(gf)
    single = [str(g.group_id) for g in gf.groups if len(g.members) == 1]
    groups_mod.write_flags(
        env.data_dir,
        groups_mod.FlagsFile(
            set_id=env.set_id, pairs=[groups_mod.FlagPair(a=single[0], b=single[1])]
        ),
    )
    server = rv.groups_server(env.data_dir, env.set_id)
    with running(server):
        code, _, page = http(server, f"/?t={server.token}")
        assert code == 200 and b"Keep" in page
        assert http(server, "/group", {"id": multi[0], "decision": "kept", "note": ""})[0] == 400
        assert (
            http(server, "/group", {"id": multi[0], "decision": "kept", "note": "Same."})[0] == 200
        )
        assert http(server, "/pair", {"id": 0, "decision": "kept", "note": "Related."})[0] == 200
        r = hf.cli("groups-review", env.set_id, "--reviewer", "lead")
        assert r.exit_code != 0 and multi[1] in r.output  # FR-17 names the unanswered group
        code, _, body = http(
            server, "/group", {"id": multi[1], "decision": "changed", "note": "Split."}
        )
        assert code == 200 and json.loads(body) == {"answered": 3, "total": 3}
    r = hf.cli("groups-review", env.set_id, "--reviewer", "lead")
    assert r.exit_code == 0, r.output
    # A Change goes on the redraft list.
    assert [e.kind for e in rv._group_redrafts(env.data_dir, env.set_id, set())] == ["group"]


# AC-30: escaping


def test_ac30_page_escapes_script_sentinel(holdout_env: HoldoutEnv) -> None:
    env = holdout_env
    assert hf.batch(env, 2).exit_code == 0
    evil = "<script>alert('SENTINEL-XSS')</script>"
    draft_and_import(env, sentinel=evil)
    page, _, _ = rv.render_batch_page(env.data_dir, env.set_id, 1, "tok", "nonce")
    assert evil not in page
    assert "&lt;script&gt;alert(&#x27;SENTINEL-XSS&#x27;)&lt;/script&gt;" in page
