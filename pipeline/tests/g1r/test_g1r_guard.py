"""g1r-qwen-review task 4.1: the guard. G1r's comments are dev30 less the long reports, each
in split1's dev30 set and none holdout. A holdout ID and a long-report ID are refused; the real
list passes."""

from __future__ import annotations

from pathlib import Path

import pytest
from fake_annotation import AnnEnv
from g1r_helper import setup

from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation.g1r import constants as k
from evidence_mapper.evaluation.g1r import guard as gd
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import splits_dir


def _index(data_dir: Path) -> SplitIndex:
    return SplitIndex.load(split_path(splits_dir(data_dir), k.SPLIT_ID))


@pytest.fixture
def env(ann_env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> AnnEnv:
    setup(ann_env)
    monkeypatch.setattr(k, "SPLIT_ID", ann_env.split_id)
    monkeypatch.setattr(k, "EXCLUDED", (ann_env.long,))  # the fixture's long report
    monkeypatch.setattr(k, "N_COMMENTS", 1)
    return ann_env


def test_fixture_list(env: AnnEnv) -> None:
    index = _index(env.data_dir)
    assert gd.comments(env.data_dir, index) == [env.main]
    assert gd.check_ids(env.data_dir, index, [env.main]) == [env.main]


def test_holdout_id_refused(env: AnnEnv) -> None:
    with pytest.raises(gd.G1rRefusal, match=env.holdout):
        gd.check_ids(env.data_dir, _index(env.data_dir), [env.main, env.holdout])


def test_long_report_id_refused(env: AnnEnv) -> None:
    with pytest.raises(gd.G1rRefusal, match=f"{env.long}: a long technical report"):
        gd.check_ids(env.data_dir, _index(env.data_dir), [env.main, env.long])


def test_pilot_and_short_lists_refused(env: AnnEnv) -> None:
    index = _index(env.data_dir)
    with pytest.raises(gd.G1rRefusal, match=env.rep):
        gd.check_ids(env.data_dir, index, [env.main, env.rep])  # a pilot comment
    with pytest.raises(gd.G1rRefusal):
        gd.check_ids(env.data_dir, index, [])


def test_count_and_split_checked(env: AnnEnv, monkeypatch: pytest.MonkeyPatch) -> None:
    index = _index(env.data_dir)
    monkeypatch.setattr(k, "N_COMMENTS", 2)
    with pytest.raises(gd.G1rRefusal, match="1 comments, not 2"):
        gd.comments(env.data_dir, index)
    monkeypatch.setattr(k, "SPLIT_ID", "other.split")
    with pytest.raises(gd.G1rRefusal, match="not other.split"):
        gd.comments(env.data_dir, index)


def test_real_list_passes() -> None:
    """On the committed split and set manifests (no text needed)."""
    data = REPO_ROOT / "data"
    index = _index(data)
    ids = gd.comments(data, index)
    assert len(ids) == 28 and not set(ids) & set(k.EXCLUDED)
    assert gd.check_ids(data, index, ids) == ids
