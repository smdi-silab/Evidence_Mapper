"""`evidence-mapper g0 ...`: the G0 unit gate (change `g0-unit`, design Decision 1).

Every command runs the guard in `guard.py` before it reads any text. Terminal output holds
IDs, counts, hashes and costs only (SP-01).
"""

from __future__ import annotations

from pathlib import Path

import typer

from evidence_mapper.config import Settings
from evidence_mapper.evaluation.g0.guard import G0Refusal
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import splits_dir

REFUSED = 2

g0_app = typer.Typer(
    help="G0, the unit gate: grids, reader reads, validity runs and scoring (g0-unit).",
    no_args_is_help=True,
)


def fail(err: Exception | str, code: int = 1) -> typer.Exit:
    typer.echo(str(err), err=True)
    return typer.Exit(code=code)


def refused(err: G0Refusal) -> typer.Exit:
    return fail(err, REFUSED)


def load_index(data_dir: Path, split_id: str) -> SplitIndex:
    path = split_path(splits_dir(data_dir), split_id)
    if not path.is_file():
        raise fail(f"No split manifest at {path}")
    return SplitIndex.load(path)


def data_dir() -> Path:
    return Settings().data_dir
