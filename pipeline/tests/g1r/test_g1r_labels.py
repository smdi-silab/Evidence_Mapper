"""g1r-qwen-review task 3.1: the run's outputs as review labels, the binding hash and each
refusal."""

from __future__ import annotations

import json

import pytest
from fake_annotation import AnnEnv
from g1r_helper import (
    RUNS,
    STATEMENT,
    default_props,
    fake_run,
    grids,
    outputs_path,
    sentences,
    setup,
    sha,
)

from evidence_mapper.evaluation.g1r import labels as lb


@pytest.fixture
def env(ann_env: AnnEnv) -> AnnEnv:
    return setup(ann_env)


def test_labels_by_sentence_bound_to_outputs_hash(env: AnnEnv) -> None:
    props = default_props(env)
    lg = sentences(env, env.long)
    props[env.long][lg[1]] = []  # a sentence with none is left out
    fake_run(env, RUNS[0], props)
    path = outputs_path(env, RUNS[0])
    lab = lb.qwen_labels(path, grids(env), [env.main, env.long])
    m = sentences(env, env.main)
    assert [(p.kind.value, p.statement) for p in lab.propositions[env.main][m[0]]] == [
        ("claim", STATEMENT),
        ("recommendation", "two"),
    ]
    assert set(lab.propositions[env.long]) == {lg[0]}
    assert lab.files == {env.main: sha(path), env.long: sha(path)}
    assert lab.failed == []
    assert lb.counts(lab) == {
        "comments": 2,
        "propositions": 4,
        "claims": 3,
        "recommendations": 1,
        "comments_with_propositions": 2,
    }


def test_comments_not_asked_for_are_ignored(env: AnnEnv) -> None:
    fake_run(env, RUNS[0], default_props(env), invalid=(env.long,))
    lab = lb.qwen_labels(outputs_path(env, RUNS[0]), grids(env), [env.main])
    assert list(lab.files) == [env.main]


def test_invalid_call_refused(env: AnnEnv) -> None:
    fake_run(env, RUNS[0], default_props(env), invalid=(env.long,))
    with pytest.raises(lb.LabelsError, match=f"{env.long}: invalid call call-1"):
        lb.qwen_labels(outputs_path(env, RUNS[0]), grids(env), [env.main, env.long])


def test_comment_with_no_call_refused(env: AnnEnv) -> None:
    props = default_props(env)
    del props[env.long]
    fake_run(env, RUNS[0], props)
    with pytest.raises(lb.LabelsError, match=f"{env.long}: no call"):
        lb.qwen_labels(outputs_path(env, RUNS[0]), grids(env), [env.main, env.long])


def test_sentence_outside_grid_refused(env: AnnEnv) -> None:
    props = default_props(env)
    props[env.main][f"{env.main}#s9999"] = [("claim", "x")]
    fake_run(env, RUNS[0], props)
    with pytest.raises(lb.LabelsError, match="outside the comment's grid") as err:
        lb.qwen_labels(outputs_path(env, RUNS[0]), grids(env), [env.main, env.long])
    assert STATEMENT not in str(err.value)


def test_sentence_listed_twice_refused(env: AnnEnv) -> None:
    fake_run(env, RUNS[0], default_props(env))
    path = outputs_path(env, RUNS[0])
    body = json.loads(path.read_text())
    body["calls"].append({**body["calls"][0], "call_id": "call-again"})
    path.write_text(json.dumps(body))
    with pytest.raises(lb.LabelsError, match="listed twice"):
        lb.qwen_labels(path, grids(env), [env.main, env.long])


def test_missing_file_refused(env: AnnEnv) -> None:
    with pytest.raises(lb.LabelsError, match="no outputs file"):
        lb.qwen_labels(outputs_path(env, "nope"), grids(env), [env.main])
