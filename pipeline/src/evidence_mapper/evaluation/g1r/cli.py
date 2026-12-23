"""`evidence-mapper g1r ...`: G1r, the lead's review of the model's memoryless U2 extractions
(change `g1r-qwen-review`, design Decision 1).

Every command runs the guard (`guard.py`) first. No command calls a model. Terminal output
holds IDs, counts and hashes only (SP-01).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import typer

from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.inputs import set_id as make_set_id
from evidence_mapper.evaluation.g0.cli import REFUSED, data_dir, fail, sha256_file
from evidence_mapper.evaluation.g1r import constants as k
from evidence_mapper.evaluation.g1r import freeze as fz
from evidence_mapper.evaluation.g1r import guard as gd
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import git_info, split_path
from evidence_mapper.split.text import splits_dir

g1r_app = typer.Typer(
    help="G1r, the lead's review of Qwen3 32B's extractions: freeze, review and score "
    "(g1r-qwen-review).",
    no_args_is_help=True,
)


@dataclass(frozen=True)
class Ctx:
    root: Path
    index: SplitIndex
    set_id: str  # dev30
    comment_ids: list[str]  # dev30 less the excluded long reports, guarded


def load_ctx() -> Ctx:
    """The split, dev30's set ID and G1r's comments, through the guard."""
    root = data_dir()
    path = split_path(splits_dir(root), k.SPLIT_ID)
    if not path.is_file():
        raise fail(f"No split manifest at {path}")
    index = SplitIndex.load(path)
    try:
        ids = gd.comments(root, index)
    except gd.G1rRefusal as err:
        raise fail(err, REFUSED) from None
    except AnnotateError as err:
        raise fail(err) from None
    return Ctx(root, index, make_set_id(index.manifest.freeze_id, k.DEV30_SET), ids)


def check_frozen(ctx: Ctx, *, clean: bool = False) -> fz.FrozenG1r:
    """`review` and `score` run only on the committed, unchanged freeze (stop criterion 2)
    and the frozen configuration; `score` also needs a clean working tree."""
    try:
        fz.check_committed(ctx.root)
        frozen = fz.check(ctx.root, ctx.set_id, ctx.comment_ids)
        if clean:
            fz.check_clean(git_info())
    except fz.FreezeError as err:
        raise fail(err, REFUSED) from None
    return frozen


@g1r_app.command("freeze")
def freeze_cmd() -> None:
    """Write data/manifests/g1r/frozen.json from a clean tree (exclusive create). Committing
    it is the freeze: `g1r review` and `g1r score` refuse until it is committed, and refuse a
    configuration that differs from it. Refuses if the run's outputs, its manifest or the
    grids don't have gate.md's hashes (stop criterion 1)."""
    ctx = load_ctx()
    try:
        config = fz.current_config(ctx.root, ctx.set_id, ctx.comment_ids)
        path = fz.write_freeze(ctx.root, fz.make_freeze(config, git_info()))
    except fz.FreezeError as err:
        raise fail(err, REFUSED) from None
    typer.echo(f"Wrote {path}: {len(config.files)} files hashed, {len(ctx.comment_ids)} comments")
    typer.echo(f"sha256 {sha256_file(path)}")
    typer.echo("Commit it: committing it is the freeze.")
