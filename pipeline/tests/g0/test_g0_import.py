"""g0-unit task 4.3: `g0 import` validates a labels file, records counts and hashes in
reads.json, keeps the labels in data/work/g0/, and reports failing comments by ID only."""

import json
from pathlib import Path
from typing import Any

import g0_freeze_helper
import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from test_g0_grid_cli import _grids, _make_set, _pilots_present
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.evaluation.g0.reads import ReadsFile

runner = CliRunner()
SECRET = "statement words that must stay local"


@pytest.fixture
def env(ann_env: AnnEnv) -> AnnEnv:
    _make_set(ann_env, "dev30", ann_env.main, ann_env.long)
    _make_set(ann_env, "task10", ann_env.rep)
    _pilots_present(ann_env)
    assert runner.invoke(app, ["g0", "grid", f"{ann_env.freeze_id}.dev30"]).exit_code == 0
    g0_freeze_helper.freeze(ann_env)
    return ann_env


def _sid(env: AnnEnv) -> str:
    return f"{env.freeze_id}.dev30"


def _write(env: AnnEnv, name: str, body: dict[str, Any]) -> Path:
    path = env.data_dir / "work" / "g0" / "incoming" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body))
    return path


def _import(env: AnnEnv, unit: str, path: Path, reader: str = "a") -> Any:
    return runner.invoke(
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
            "claude-opus-5-5",
            "--labels",
            str(path),
        ],
    )


def _reads(env: AnnEnv) -> ReadsFile:
    return ReadsFile.model_validate_json(
        (env.data_dir / "manifests" / "g0" / "reads.json").read_text()
    )


def _u2(env: AnnEnv, long_units: dict[str, Any]) -> dict[str, Any]:
    first = _grids(env).comment(env.main).sentences[0].unit_id
    return {
        "set_id": _sid(env),
        "unit": "u2",
        "comments": [
            {
                "comment_id": env.main,
                "units": {
                    first: [
                        {"kind": "claim", "statement": SECRET},
                        {"kind": "recommendation", "statement": SECRET},
                    ]
                },
            },
            {"comment_id": env.long, "units": long_units},
        ],
    }


def test_u2_import_records_counts_and_fails_by_id(env: AnnEnv) -> None:
    bad = {f"{env.long}#s0999": [{"kind": "claim", "statement": SECRET}]}
    path = _write(env, "u2-a-1.json", _u2(env, bad))
    result = _import(env, "u2", path)
    assert result.exit_code == 0, result.output
    assert f"failed {env.long}: {env.long}#s0999: not a unit" in result.output
    assert "1/2 valid, 1 failing, 0 not read" in result.output
    reads_body = (env.data_dir / "manifests" / "g0" / "reads.json").read_text()
    for out in (result.output, reads_body):
        assert SECRET not in out and ANN_SENTINEL not in out
    imp = _reads(env).imports[0]
    assert (imp.unit, imp.reader, imp.model_id) == ("u2", "a", "claude-opus-5-5")
    assert imp.valid == [env.main] and [f.comment_id for f in imp.failed] == [env.long]
    assert (imp.positives.claim, imp.positives.recommendation) == (1, 1)
    assert imp.grids_sha256 and imp.comments_in_file == 2
    kept = env.data_dir / imp.stored
    assert kept.is_file() and kept.read_text() == path.read_text()
    assert imp.stored.startswith(f"work/g0/{_sid(env)}/reads/u2/a/")

    # The same file again: nothing recorded.
    again = _import(env, "u2", path)
    assert again.exit_code == 0 and "Unchanged" in again.output
    assert len(_reads(env).imports) == 1

    # A re-read of the failed comment is accepted; a valid one can't be read again.
    reread = _u2(env, {})
    reread["comments"] = reread["comments"][1:]
    ok = _import(env, "u2", _write(env, "u2-a-2.json", reread))
    assert ok.exit_code == 0 and "2/2 valid, 0 failing" in ok.output
    dup = _import(env, "u2", _write(env, "u2-a-3.json", _u2(env, {})))
    assert dup.exit_code == 1 and f"already read validly for u2/a: {env.main}" in dup.output
    assert len(_reads(env).imports) == 2


def test_reader_chosen_text_is_never_echoed(env: AnnEnv) -> None:
    body = _u2(env, {SECRET: [{"kind": "claim", "statement": "x"}]})
    body["comments"].append({"comment_id": SECRET, "units": {}})
    result = _import(env, "u2", _write(env, "u2.json", body))
    assert result.exit_code == 0, result.output
    assert SECRET not in result.output
    assert SECRET not in (env.data_dir / "manifests" / "g0" / "reads.json").read_text()
    assert "(not an ID): not a unit" in result.output and "failed #2" in result.output


def test_failed_after_reread_is_flagged(env: AnnEnv) -> None:
    for n in (1, 2):
        body = _u2(env, {f"{env.long}#s0999": []})
        if n == 2:
            body["comments"] = body["comments"][1:]
        assert _import(env, "u2", _write(env, f"u2-{n}.json", body)).exit_code == 0
    last = _import(env, "u2", _write(env, "u2-3.json", {**body, "unit": "u2"}))
    assert f"stop criterion 2): {env.long}" in last.output


def test_u3_incomplete_and_envelope_refusal(env: AnnEnv) -> None:
    g = _grids(env)
    labels = {s.unit_id: "claim" for s in g.comment(env.main).sentences}
    body = {
        "set_id": _sid(env),
        "unit": "u3",
        "comments": [
            {"comment_id": env.main, "labels": labels},
            {"comment_id": env.long, "labels": {}},
        ],
    }
    result = _import(env, "u3", _write(env, "u3.json", body), reader="b")
    assert result.exit_code == 0, result.output
    assert f"failed {env.long}: " in result.output and "have no label" in result.output
    wrong = _import(env, "u4", _write(env, "u3b.json", body))
    assert wrong.exit_code == 1 and "unit is u3, not u4" in wrong.output
    assert len(_reads(env).imports) == 1


def test_u1_quotes_become_occurrences(env: AnnEnv) -> None:
    fields = {
        "statement": SECRET,
        "issue_primary": ["ISS-COST"],
        "evidence_status": ["NO_EVIDENCE_IDENTIFIED"],
    }
    body = {
        "set_id": _sid(env),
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
            {
                "comment_id": env.long,
                "regions": [
                    {"key": "o1", "label": "CLAIM", "quote": SECRET, "fields": fields},
                ],
            },
        ],
    }
    result = _import(env, "u1", _write(env, "u1.json", body))
    assert result.exit_code == 0, result.output
    assert f"failed {env.long}: {env.long}: region o1: quote not found" in result.output
    assert SECRET not in result.output
    imp = _reads(env).imports[0]
    assert imp.valid == [env.main] and imp.positives.recommendation == 1
    assert imp.rubric_version == "v1.1" and imp.grids_sha256 is None


def test_bad_model_id_is_refused(env: AnnEnv) -> None:
    path = _write(env, "u2.json", _u2(env, {}))
    result = runner.invoke(
        app,
        [
            "g0",
            "import",
            _sid(env),
            "--unit",
            "u2",
            "--reader",
            "a",
            "--model-id",
            "an opus",
            "--labels",
            str(path),
        ],
    )
    assert result.exit_code == 1 and "model ID" in result.output
    assert not (env.data_dir / "manifests" / "g0" / "reads.json").exists()


def test_supersede_replaces_a_valid_read_and_is_recorded(env: AnnEnv) -> None:
    """The lead's re-read: --supersede lets a file replace comments that already have a valid
    read, and records which and why. Without it the import refuses."""
    assert _import(env, "u2", _write(env, "u2-1.json", _u2(env, {}))).exit_code == 0
    again = _u2(env, {})
    again["comments"] = again["comments"][1:]  # the long comment only
    path = _write(env, "u2-2.json", again)
    assert _import(env, "u2", path).exit_code == 1
    result = runner.invoke(
        app,
        [
            "g0", "import", _sid(env), "--unit", "u2", "--reader", "a",
            "--model-id", "claude-opus-5-5", "--labels", str(path),
            "--supersede", "lead-reread-test",
        ],
    )  # fmt: skip
    assert result.exit_code == 0, result.output
    assert f"replaces the earlier valid read of: {env.long}" in result.output
    imp = _reads(env).imports[-1]
    assert imp.supersedes == [env.long] and imp.supersede_reason == "lead-reread-test"
    from evidence_mapper.evaluation.g0.reads import Reader, coverage
    from evidence_mapper.evaluation.g0.tasks import Unit

    cov = coverage(_reads(env), _sid(env), Unit.u2, Reader.a, [env.main, env.long])
    assert cov.valid[env.long] == imp.labels_sha256  # the latest read is the one used
