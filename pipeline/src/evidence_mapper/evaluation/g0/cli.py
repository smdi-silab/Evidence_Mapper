"""`evidence-mapper g0 ...`: the G0 unit gate (change `g0-unit`, design Decision 1).

Every command runs the guard in `guard.py` before it reads any text. Terminal output holds
IDs, counts, hashes and costs only (SP-01).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import typer
from pydantic import BaseModel

from evidence_mapper.annotate.inputs import AnnotateError, is_holdout
from evidence_mapper.annotate.tasks import BuiltTask, load_task_manifest
from evidence_mapper.config import Settings
from evidence_mapper.evaluation.g0 import grid as g
from evidence_mapper.evaluation.g0 import tasks as t
from evidence_mapper.evaluation.g0.guard import G0Refusal, check_set
from evidence_mapper.runs.guard import DevSelection
from evidence_mapper.runs.inputs import dev_tasks
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import SplitInputError, load_freeze, splits_dir

REFUSED = 2

g0_app = typer.Typer(
    help="G0, the unit gate: grids, reader reads, validity runs and scoring (g0-unit).",
    no_args_is_help=True,
)

SetArg = Annotated[
    str, typer.Argument(help="Set ID, e.g. EPA-HQ-OW-2023-0222.v1.dev30 (dev30 for the gate).")
]


def fail(err: Exception | str, code: int = 1) -> typer.Exit:
    typer.echo(str(err), err=True)
    return typer.Exit(code=code)


def data_dir() -> Path:
    return Settings().data_dir


def g0_dir(root: Path) -> Path:
    """Committed G0 manifests: IDs, offsets, counts and hashes only."""
    return root / "manifests" / "g0"


def grids_path(root: Path, set_id: str) -> Path:
    return g0_dir(root) / f"{set_id}.grids.json"


def anchor_path(root: Path) -> Path:
    return g0_dir(root) / "anchor.json"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class G0Set:
    set_id: str
    index: SplitIndex
    comment_ids: list[str]


def load_set(root: Path, set_id: str, *, smoke: bool = False) -> G0Set:
    """Refuse the holdout by name, then resolve and guard the set's comments."""
    try:
        freeze_id, name = set_id.rsplit(".", 1)
    except ValueError:
        raise fail(f"{set_id!r} is not a set ID (<freeze-id>.<name>)") from None
    if is_holdout(set_id):
        raise fail(f"Refused: {set_id} is the holdout set (G0 never touches the holdout)", REFUSED)
    try:
        manifest = load_task_manifest(root, set_id)
        path = split_path(splits_dir(root), manifest.split_id)
        if not path.is_file():
            raise fail(f"No split manifest at {path}")
        index = SplitIndex.load(path)
        if index.manifest.freeze_id != freeze_id:
            raise fail(f"{set_id}: its split is over {index.manifest.freeze_id}, not {freeze_id}")
        ids = check_set(root, index, name, smoke=smoke)
    except G0Refusal as err:
        raise fail(err, REFUSED) from None
    except AnnotateError as err:
        raise fail(err) from None
    return G0Set(set_id, index, ids)


def load_texts(root: Path, s: G0Set) -> list[BuiltTask]:
    """Task texts rebuilt from the freeze and checked against the set's committed hashes.
    Call only after `load_set` (the guard)."""
    try:
        freeze = load_freeze(root, s.index.manifest.freeze_id)
        selection = DevSelection(s.index.split_id, (s.set_id,), tuple(s.comment_ids))
        return dev_tasks(root, freeze, s.index, selection)
    except (AnnotateError, SplitInputError) as err:
        raise fail(err) from None


def write_once(path: Path, model: BaseModel) -> str:
    """Write a manifest. An existing file is left alone if identical, refused otherwise.
    Returns the file's SHA-256."""
    body = model.model_dump_json(indent=2) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != body:
            raise fail(f"Refused: {path} exists with different content; it is never overwritten")
        typer.echo(f"Unchanged: {path}")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as f:
            f.write(body)
        typer.echo(f"Wrote {path}")
    return sha256_file(path)


@g0_app.command("grid")
def grid_cmd(set_id: SetArg) -> None:
    """Build the U2/U3 sentence grid and the U4 passage grid for a set (offsets, no text)."""
    root = data_dir()
    s = load_set(root, set_id)
    tasks = load_texts(root, s)
    grids = g.build_grids(s.set_id, s.index.split_id, s.index.manifest.freeze_id, tasks)
    digest = write_once(grids_path(root, s.set_id), grids)
    c = grids.counts
    typer.echo(f"{c.comments} comments, {c.sentences} sentences, {c.passages} passages")
    typer.echo(f"sha256 {digest}")


@g0_app.command("anchor-order")
def anchor_order_cmd(set_id: SetArg) -> None:
    """Rank the set's comments by grid sentence count and pick the anchor (gate.md Data).
    Reads the grids file only; written once, before any reader runs."""
    root = data_dir()
    s = load_set(root, set_id)
    path = grids_path(root, s.set_id)
    if not path.is_file():
        raise fail(f"No grids file at {path}: run `g0 grid {s.set_id}` first")
    grids = g.GridsFile.model_validate_json(path.read_text(encoding="utf-8"))
    if sorted(c.comment_id for c in grids.comments) != sorted(s.comment_ids):
        raise fail(f"{path} doesn't cover exactly the set's comments")
    out = g.anchor_order({c.comment_id: len(c.sentences) for c in grids.comments})
    out.set_id = s.set_id
    out.grids_sha256 = sha256_file(path)
    target = anchor_path(root)
    if target.exists():
        raise fail(f"Refused: {target} exists; the anchor order is never changed")
    digest = write_once(target, out)
    typer.echo(
        f"anchor: {len(out.anchor)} comments, {out.anchor_sentences} sentences; "
        f"{len(out.order)} ranked, {len(out.skipped)} skipped (under {out.rule.min_sentences})"
    )
    typer.echo(f"sha256 {digest}")


@g0_app.command("tasks")
def tasks_cmd(
    set_id: SetArg,
    unit: Annotated[t.Unit, typer.Option("--unit", help="u1, u2, u3 or u4.")],
) -> None:
    """Write the reader task files for one unit (gitignored data/work/g0/; text stays local).
    U2 to U4 use the committed grids file, checked against the rebuilt text first."""
    root = data_dir()
    s = load_set(root, set_id)
    path = grids_path(root, s.set_id)
    if not path.is_file():
        raise fail(f"No grids file at {path}: run `g0 grid {s.set_id}` first")
    grids = g.GridsFile.model_validate_json(path.read_text(encoding="utf-8"))
    built = load_texts(root, s)
    try:
        paths, escaped = t.write_tasks(root, s.set_id, unit, built, grids)
    except t.TaskFileError as err:
        raise fail(err) from None
    n_units = sum(len(t.unit_ids(grids.comment(b.record.comment_id), unit)) for b in built)
    typer.echo(f"{unit}: {len(paths)} task files in {t.tasks_dir(root, s.set_id, unit)}")
    if unit != t.Unit.u1:
        typer.echo(f"{n_units} units, from {path.name} (sha256 {sha256_file(path)})")
    if escaped:
        typer.echo(f"{escaped} comments had a data tag escaped in their text")
