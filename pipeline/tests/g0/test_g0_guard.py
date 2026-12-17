"""g0-unit task 2.1: the guard every `g0` command runs first (design Decision 1; AM-06).

The fixture has three dev clusters (main, long, rep with a member) and one holdout cluster.
Here dev30 is {main}, the pilot set is {rep}, and the fresh set is the first dev cluster in
split order that neither holds (fresh_n = 1): long.
"""

import pytest
from fake_annotation import AnnEnv
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.evaluation.g0.guard import (
    G0Refusal,
    G0Sets,
    Scope,
    allowed,
    check_comments,
    check_set,
)
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import splits_dir

runner = CliRunner()
SETS = G0Sets(dev30="dev30", pilot=("pilot",), fresh_n=1)


def _index(env: AnnEnv) -> SplitIndex:
    return SplitIndex.load(split_path(splits_dir(env.data_dir), env.split_id))


def _make_set(env: AnnEnv, name: str, *ids: str) -> None:
    result = runner.invoke(
        app,
        ["annotate", "tasks", env.split_id, *ids, "--set", name, "--issues", str(env.issues_path)],
    )
    assert result.exit_code == 0, result.output


@pytest.fixture
def env(ann_env: AnnEnv) -> AnnEnv:
    _make_set(ann_env, "dev30", ann_env.main)
    _make_set(ann_env, "pilot", ann_env.rep)
    return ann_env


def test_g0_group_is_registered() -> None:
    result = runner.invoke(app, ["g0", "--help"])
    assert result.exit_code == 0, result.output
    assert "unit gate" in result.output


def test_three_groups_derived_from_sets_and_split_order(env: AnnEnv) -> None:
    ok = allowed(env.data_dir, _index(env), SETS)
    assert ok.ids(Scope.DEV30) == [env.main]
    assert ok.ids(Scope.PILOT) == [env.rep]
    assert ok.ids(Scope.FRESH) == [env.long]
    assert env.holdout not in ok.scope


def test_holdout_comment_is_refused(env: AnnEnv) -> None:
    with pytest.raises(G0Refusal) as info:
        check_comments(env.data_dir, _index(env), [env.main, env.holdout], sets=SETS)
    assert env.holdout in str(info.value)
    assert "holdout side" in str(info.value)


def test_holdout_set_is_refused_by_name(env: AnnEnv) -> None:
    with pytest.raises(G0Refusal) as info:
        check_set(env.data_dir, _index(env), "holdout", sets=SETS)
    assert "holdout set" in str(info.value)


def test_pilot_comment_only_for_smoke(env: AnnEnv) -> None:
    index = _index(env)
    with pytest.raises(G0Refusal) as info:
        check_comments(env.data_dir, index, [env.rep], sets=SETS)
    assert "smoke runs only" in str(info.value)
    assert check_comments(env.data_dir, index, [env.rep], smoke=True, sets=SETS) == [env.rep]


def test_dev30_and_fresh_accepted(env: AnnEnv) -> None:
    got = check_comments(env.data_dir, _index(env), [env.main, env.long], sets=SETS)
    assert got == [env.main, env.long]
    assert check_set(env.data_dir, _index(env), "dev30", sets=SETS) == [env.main]


def test_dev_comment_outside_the_groups_is_refused(env: AnnEnv) -> None:
    sets = G0Sets(dev30="dev30", pilot=("pilot",), fresh_n=0)
    with pytest.raises(G0Refusal) as info:
        check_comments(env.data_dir, _index(env), [env.long], sets=sets)
    assert "not in dev30" in str(info.value)


def test_non_representative_is_refused(env: AnnEnv) -> None:
    with pytest.raises(G0Refusal) as info:
        check_comments(env.data_dir, _index(env), [env.member], smoke=True, sets=SETS)
    assert "representative" in str(info.value)
