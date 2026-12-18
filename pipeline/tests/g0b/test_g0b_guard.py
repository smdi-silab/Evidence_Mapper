"""g0b-acceptability task 1.2: the guard every `g0b` command runs first (design Decision 1).

The fixture has three dev clusters (main, long, rep with a member) and one holdout cluster.
Here dev30 is {main}, the pilot set is {rep}, and the pool is the rest of the dev clusters:
{long}.
"""

import pytest
from fake_annotation import AnnEnv
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import DEFAULT_DATA_DIR
from evidence_mapper.evaluation.g0b.guard import (
    SPLIT_ID,
    G0bRefusal,
    G0bSets,
    Scope,
    allowed,
    check_comments,
    check_set,
    pool,
)
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import splits_dir

runner = CliRunner()
SETS = G0bSets(dev30="dev30", pilot=("pilot",))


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


def test_g0b_group_is_registered() -> None:
    result = runner.invoke(app, ["g0b", "--help"])
    assert result.exit_code == 0, result.output
    assert "acceptability anchor" in result.output


def test_three_groups_derived_from_sets_and_split(env: AnnEnv) -> None:
    ok = allowed(env.data_dir, _index(env), SETS)
    assert ok.ids(Scope.DEV30) == [env.main]
    assert ok.ids(Scope.PILOT) == [env.rep]
    assert ok.ids(Scope.POOL) == [env.long]
    assert env.holdout not in ok.scope


def test_holdout_comment_is_refused(env: AnnEnv) -> None:
    with pytest.raises(G0bRefusal) as info:
        check_comments(env.data_dir, _index(env), [env.long, env.holdout], sets=SETS)
    assert env.holdout in str(info.value)
    assert "holdout side" in str(info.value)


def test_holdout_set_is_refused_by_name(env: AnnEnv) -> None:
    with pytest.raises(G0bRefusal) as info:
        check_set(env.data_dir, _index(env), "holdout", sets=SETS)
    assert "holdout set" in str(info.value)


def test_pilot_comment_outside_a_smoke_run_is_refused(env: AnnEnv) -> None:
    index = _index(env)
    with pytest.raises(G0bRefusal) as info:
        check_comments(env.data_dir, index, [env.rep], sets=SETS)
    assert "smoke runs only" in str(info.value)
    assert check_comments(env.data_dir, index, [env.rep], smoke=True, sets=SETS) == [env.rep]


def test_scope_is_per_command(env: AnnEnv) -> None:
    index = _index(env)
    with pytest.raises(G0bRefusal) as info:
        check_comments(env.data_dir, index, [env.main], scopes=(Scope.POOL,), sets=SETS)
    assert "dev30" in str(info.value)
    assert check_set(env.data_dir, index, "dev30", sets=SETS) == [env.main]


def test_non_representative_is_refused(env: AnnEnv) -> None:
    with pytest.raises(G0bRefusal) as info:
        check_comments(env.data_dir, _index(env), [env.member], smoke=True, sets=SETS)
    assert "representative" in str(info.value)


def test_committed_pool_has_91_clusters() -> None:
    """The pool built from the committed split and set manifests (metadata only)."""
    index = SplitIndex.load(split_path(splits_dir(DEFAULT_DATA_DIR), SPLIT_ID))
    ids = pool(DEFAULT_DATA_DIR, index)
    assert len(ids) == 91
    assert len(set(ids)) == 91
    ok = allowed(DEFAULT_DATA_DIR, index)
    assert len(ok.ids(Scope.DEV30)) == 30
    assert len(ok.ids(Scope.PILOT)) == 23
    orders = [ok.pool_order[c] for c in ids]
    assert orders == sorted(orders)
