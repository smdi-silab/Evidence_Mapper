"""Shared test setup."""

import logging
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fake_annotation import AnnEnv, HoldoutEnv, build_ann_env, build_holdout_env
from fake_freeze import campaign_freeze

from evidence_mapper.config import Settings
from evidence_mapper.log import _HANDLER_NAME

SplitEnv = tuple[Path, str, dict[str, list[str]]]


@pytest.fixture(autouse=True)
def _remove_cli_log_handler() -> Iterator[None]:
    """CLI tests attach the app's log handler to CliRunner's stderr, which closes when the
    invocation ends. Remove it so later tests don't log into a closed stream."""
    yield
    root = logging.getLogger()
    for handler in list(root.handlers):
        if handler.get_name() == _HANDLER_NAME:
            root.removeHandler(handler)


@pytest.fixture
def split_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> SplitEnv:
    """Spec 005: the campaign fixture frozen into a temporary data dir, with the CLI pointed at
    it and the network refused. Returns (data_dir, freeze_id, ids)."""
    data_dir, freeze_id, ids = campaign_freeze(tmp_path)
    for name in Settings.env_names():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EVIDENCE_MAPPER_DATA_DIR", str(data_dir))

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("network request attempted")

    monkeypatch.setattr(httpx.Client, "send", refuse)
    return data_dir, freeze_id, ids


@pytest.fixture
def ann_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> "AnnEnv":
    """Spec 006: the annotation fixture (freeze, split, issue list) with the CLI pointed at it
    and the network refused."""
    env = build_ann_env(tmp_path)
    for name in Settings.env_names():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EVIDENCE_MAPPER_DATA_DIR", str(env.data_dir))

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("network request attempted")

    monkeypatch.setattr(httpx.Client, "send", refuse)
    return env


@pytest.fixture
def holdout_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> "HoldoutEnv":
    """Spec 006 holdout amendment: 25 marked holdout clusters, issue list v1, the rubric
    copied to tmp (so tests can change it), the CLI pointed at it and the network refused."""
    from evidence_mapper.annotate import inputs

    env = build_holdout_env(tmp_path)
    for name in Settings.env_names():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EVIDENCE_MAPPER_DATA_DIR", str(env.data_dir))
    rubric = tmp_path / "annotation-rubric.md"
    rubric.write_text(inputs.RUBRIC_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(inputs, "RUBRIC_PATH", rubric)

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("network request attempted")

    monkeypatch.setattr(httpx.Client, "send", refuse)
    return env
