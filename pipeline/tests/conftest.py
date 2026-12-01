"""Shared test setup."""

import logging
from collections.abc import Iterator

import pytest

from evidence_mapper.log import _HANDLER_NAME


@pytest.fixture(autouse=True)
def _remove_cli_log_handler() -> Iterator[None]:
    """CLI tests attach the app's log handler to CliRunner's stderr, which closes when the
    invocation ends. Remove it so later tests don't log into a closed stream."""
    yield
    root = logging.getLogger()
    for handler in list(root.handlers):
        if handler.get_name() == _HANDLER_NAME:
            root.removeHandler(handler)
