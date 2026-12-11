"""`evidence-mapper gate ...`: holdout gate scoring and the gate report (spec 009; plan 009 §7).

Terminal output holds paths, hashes and counts only (SP-01). Holdout scores go to the
committed scorecard and report, never to the terminal.
"""

from __future__ import annotations

from typing import Annotated

import typer

from evidence_mapper.config import REPO_ROOT, Settings
from evidence_mapper.evaluation import gate_inputs as gi

REFUSED = 2

gate_app = typer.Typer(
    help="Holdout gate scoring and the go / narrow / stop report (spec 009).",
    no_args_is_help=True,
)

SplitArg = Annotated[str, typer.Argument(help="Split ID, e.g. EPA-HQ-OW-2023-0222.v1.split1.")]


def _fail(err: Exception | str, code: int = 1) -> typer.Exit:
    typer.echo(str(err), err=True)
    return typer.Exit(code=code)


def load_inputs(settings: Settings, split_id: str) -> gi.GateInputs:
    try:
        inp = gi.load(settings.data_dir, REPO_ROOT, split_id)
        gi.check_mapping(inp, gi.mapped(inp))
    except gi.GateInputError as err:
        raise _fail(err, REFUSED) from None
    return inp


@gate_app.command("check")
def check_command(ctx: typer.Context, split_id: SplitArg) -> None:
    """Load every scoring input and check it against its committed hash (FR-1, AC-1)."""
    inp = load_inputs(ctx.obj, split_id)
    typer.echo(
        f"inputs ok: {len(inp.hashes)} files hash-checked; {len(inp.comment_ids)} comments; "
        f"{len(inp.chains)} step 7 entries; {len(inp.pass3)} pass 3 pairs; "
        "re-mapping reproduces pool.json"
    )
