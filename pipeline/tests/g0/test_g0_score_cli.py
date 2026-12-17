"""g0-unit task 7.4: `g0 score` refuses until the anchor is complete and every read is imported,
and a fixture run writes a scorecard with numerators, denominators, intervals, seeds and
hashes, and no text (SP-01). Validity runs use `models/fake.py`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import g0_freeze_helper
import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from test_g0_grid_cli import _grids, _make_set, _pilots_present
from test_g0_validity_cli import _answer
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.evaluation.g0 import anchor as a
from evidence_mapper.evaluation.g0 import cli as g0_cli
from evidence_mapper.evaluation.g0.grid import AnchorFile
from evidence_mapper.evaluation.g0.score import Scorecard, Status
from evidence_mapper.models.fake import FakeAdapter

runner = CliRunner()
SECRET = "statement words that must stay local"


@pytest.fixture
def env(ann_env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    _make_set(ann_env, "dev30", ann_env.main, ann_env.long)
    _make_set(ann_env, "task10", ann_env.rep)
    _pilots_present(ann_env)
    assert runner.invoke(app, ["g0", "grid", f"{ann_env.freeze_id}.dev30"]).exit_code == 0
    g0_freeze_helper.freeze(ann_env)
    monkeypatch.setattr(g0_cli, "git_info", lambda: g0_freeze_helper.CLEAN)
    monkeypatch.setattr(g0_cli, "_adapter", lambda settings: FakeAdapter(_answer))
    return ann_env


def _sid(env: AnnEnv) -> str:
    return f"{env.freeze_id}.dev30"


def _score(env: AnnEnv) -> Any:
    result = runner.invoke(app, ["g0", "score", _sid(env)])
    assert ANN_SENTINEL not in result.output and SECRET not in result.output
    return result


def _label_anchor(env: AnnEnv, *, done: bool = True) -> None:
    """The lead's labels: a claim on each anchor comment's first sentence."""
    root = env.data_dir
    af = AnchorFile.model_validate_json(g0_cli.anchor_path(root).read_text())
    lead = a.new_lead(
        af,
        g0_cli.sha256_file(g0_cli.anchor_path(root)),
        g0_cli.sha256_file(g0_cli.grids_path(root, _sid(env))),
    )
    grids = _grids(env)
    for cid in lead.anchor:
        c = lead.labels(cid)
        first = grids.comment(cid).sentences[0].unit_id
        c.propositions.append(
            a.Proposition(id="q1", sentence=first, kind="claim", statement=SECRET, added_at="t")  # type: ignore[arg-type]
        )
        c.done, c.seconds_open = done, 30.0
    a.save_lead(root, lead)


def _write(env: AnnEnv, name: str, body: dict[str, Any]) -> Path:
    path = env.data_dir / "work" / "g0" / "incoming" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body))
    return path


def _bodies(env: AnnEnv, reader: str) -> dict[str, dict[str, Any]]:
    """One labels file per unit, covering both comments. Reader b differs a little."""
    grids = _grids(env)
    sid = _sid(env)
    fields = {
        "statement": SECRET,
        "issue_primary": ["ISS-COST"],
        "evidence_status": ["NO_EVIDENCE_IDENTIFIED"],
    }
    u1 = {
        "set_id": sid,
        "comments": [
            {
                "comment_id": env.main,
                "regions": [
                    {
                        "key": "o1",
                        "label": "RECOMMENDATION",
                        "quote": "EPA should extend the compliance schedule by ten years",
                        "fields": fields,
                    }
                ],
            },
            {"comment_id": env.long, "regions": []},
        ],
    }
    out: dict[str, dict[str, Any]] = {"u1": u1}
    u2_comments, u3_comments, u4_comments = [], [], []
    for cid in (env.main, env.long):
        g = grids.comment(cid)
        s = [x.unit_id for x in g.sentences]
        p = [x.unit_id for x in g.passages]
        props = {s[0]: [{"kind": "claim", "statement": SECRET}]}
        if reader == "b" and len(s) > 1:
            props[s[1]] = [{"kind": "recommendation", "statement": SECRET}]
        u2_comments.append({"comment_id": cid, "units": props})
        u3 = {u: "none" for u in s} | {s[0]: "claim"}
        if reader == "b" and len(s) > 1:
            u3[s[1]] = "recommendation"
        u3_comments.append({"comment_id": cid, "labels": u3})
        u4_comments.append({"comment_id": cid, "labels": {u: "none" for u in p} | {p[0]: "claim"}})
    out["u2"] = {"set_id": sid, "unit": "u2", "comments": u2_comments}
    out["u3"] = {"set_id": sid, "unit": "u3", "comments": u3_comments}
    out["u4"] = {"set_id": sid, "unit": "u4", "comments": u4_comments}
    return out


def _import_all(env: AnnEnv, *, skip: tuple[str, str] | None = None) -> None:
    for reader, model in (("a", "claude-opus-5-5"), ("b", "claude-sonnet-5-5")):
        for unit, body in _bodies(env, reader).items():
            if (unit, reader) == skip:
                continue
            path = _write(env, f"{unit}-{reader}.json", body)
            result = runner.invoke(
                app,
                [
                    "g0",
                    "import",
                    _sid(env),
                    "--unit",
                    unit,
                    "--reader",
                    reader,
                    "--model-id",
                    model,
                    "--labels",
                    str(path),
                ],
            )
            assert result.exit_code == 0, result.output
            assert "2/2 valid" in result.output, result.output


def test_refuses_before_the_anchor_is_labeled_or_complete(env: AnnEnv) -> None:
    _import_all(env)
    result = _score(env)
    assert result.exit_code == g0_cli.REFUSED and "no lead.json" in result.output
    _label_anchor(env, done=False)
    result = _score(env)
    assert result.exit_code == g0_cli.REFUSED and "isn't complete" in result.output
    assert not g0_cli.scorecard_path(env.data_dir).exists()


def test_refuses_while_a_read_is_missing(env: AnnEnv) -> None:
    _label_anchor(env)
    _import_all(env, skip=("u3", "b"))
    result = _score(env)
    assert result.exit_code == g0_cli.REFUSED
    assert "u3/b isn't fully imported: 2 comments not read" in result.output
    assert not g0_cli.scorecard_path(env.data_dir).exists()


def test_fixture_run_writes_a_scorecard_without_text(env: AnnEnv) -> None:
    _label_anchor(env)
    _import_all(env)
    run = runner.invoke(
        app, ["g0", "validity", _sid(env), "--unit", "u3", "--run", "1", "--budget-usd", "1"]
    )
    assert run.exit_code == 0, run.output

    result = _score(env)
    assert result.exit_code == 0, result.output
    path = g0_cli.scorecard_path(env.data_dir)
    body = path.read_text()
    assert ANN_SENTINEL not in body and SECRET not in body
    assert "compliance schedule" not in body
    card = Scorecard.model_validate_json(body)

    # Every unit has A with its numerator, denominator and interval.
    by = {m.unit: m for m in card.agreement}
    assert set(by) == {"u1", "u2", "u3", "u4"}
    u1 = by["u1"]
    assert (u1.matched, u1.n_a, u1.n_b) == (1, 1, 1)  # same quote from both readers
    assert (u1.f1.x, u1.f1.n) == (2, 2)
    u2 = by["u2"]
    assert u2.n_a == 2 and u2.n_b >= u2.n_a and u2.matched == 2
    assert u2.status == Status.directional  # 2 comments, far under 100 positives
    assert u2.interval is not None and u2.interval.b == 10_000
    assert u2.shuffle is not None and u2.shuffle.permutations == 1_000
    assert by["u3"].kappa is not None and by["u1"].kappa is None
    assert card.seeds == {
        "bootstrap_b": 10_000,
        "bootstrap_seed": 20261217,
        "shuffle_permutations": 1_000,
        "shuffle_seed": 20261218,
    }

    # V from the one fake run; the others weren't run.
    v = {m.unit: m for m in card.validity}
    assert v["u3"].runs and v["u3"].valid.n > 0 and v["u3"].valid.x == v["u3"].valid.n
    assert v["u3"].status == Status.directional  # under 150 calls
    assert v["u1"].status == Status.not_measured and not v["u1"].clears

    # G on the anchor; U1 takes U2's.
    gap = {m.unit: m for m in card.gap}
    assert gap["u2"].gap is not None and gap["u2"].gap.lead_positives == len(card.anchor.comments)
    assert gap["u1"].from_unit == "u2" and gap["u1"].gap == gap["u2"].gap

    assert card.finest_clearing_unit is None  # nothing qualifies on 2 comments
    assert set(card.inputs) >= {"frozen", "grids", "anchor_order", "lead", "reads"}
    assert card.reader_models["u2/a"] == ["claude-opus-5-5"]
    assert len(card.run_manifests) == 1
    assert card.resolution_note  # the fixture has no adjudicated set

    # Never overwritten; the anchor page now refuses too.
    again = _score(env)
    assert again.exit_code == g0_cli.REFUSED and "never overwritten" in again.output
    page = runner.invoke(app, ["g0", "anchor", "--no-browser"])
    assert page.exit_code == g0_cli.REFUSED and "scorecard exists" in page.output


def test_a_stopped_anchor_is_scored_with_g_not_measured(env: AnnEnv) -> None:
    """Stop criterion 3: the anchor stopped, so it will never be complete. Scoring goes ahead
    (blindness no longer matters) and G is NOT_MEASURED for every unit (fallback 3)."""
    _label_anchor(env, done=False)
    root = env.data_dir
    lead = json.loads(a.lead_path(root).read_text())
    lead["stopped"] = {"at": "t", "reason": "a third replacement"}
    a.lead_path(root).write_text(json.dumps(lead))
    _import_all(env)
    result = _score(env)
    assert result.exit_code == 0, result.output
    card = Scorecard.model_validate_json(g0_cli.scorecard_path(root).read_text())
    assert card.anchor.stopped
    assert all(g.status == Status.not_measured and not g.clears for g in card.gap)
