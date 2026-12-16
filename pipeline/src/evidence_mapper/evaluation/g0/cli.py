"""`evidence-mapper g0 ...`: the G0 unit gate (change `g0-unit`, design Decision 1).

Every command runs the guard in `guard.py` before it reads any text. Terminal output holds
IDs, counts, hashes and costs only (SP-01).
"""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from pydantic import BaseModel

from evidence_mapper.annotate.inputs import AnnotateError, is_holdout, rubric_info
from evidence_mapper.annotate.ls_import import issue_list_for
from evidence_mapper.annotate.review import LabelComment, labels_comment_result
from evidence_mapper.annotate.tasks import BuiltTask, load_task_manifest, page_texts
from evidence_mapper.config import Settings
from evidence_mapper.evaluation.g0 import grid as g
from evidence_mapper.evaluation.g0 import reads as r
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


def reads_path(root: Path) -> Path:
    return g0_dir(root) / "reads.json"


def stored_labels_path(root: Path, set_id: str, unit: t.Unit, reader: r.Reader, sha: str) -> Path:
    """The kept copy of an imported labels file (gitignored: it holds statements and quotes)."""
    return root / "work" / "g0" / set_id / "reads" / str(unit) / str(reader) / f"{sha[:16]}.json"


def load_reads(root: Path) -> r.ReadsFile:
    path = reads_path(root)
    if not path.is_file():
        return r.ReadsFile()
    return r.ReadsFile.model_validate_json(path.read_text(encoding="utf-8"))


def _u1_converter(
    root: Path, s: G0Set, reader: r.Reader
) -> tuple[Callable[[LabelComment], r.KindCounts], str]:
    """U1: quotes located in the rebuilt task texts and run through the pass 1 import."""
    by_id = {b.record.comment_id: b for b in load_texts(root, s)}
    freeze = load_freeze(root, s.index.manifest.freeze_id)
    try:
        issues = issue_list_for(root, load_task_manifest(root, s.set_id))
        rubric = rubric_info().version
    except AnnotateError as err:
        raise fail(err) from None

    def convert(lc: LabelComment) -> r.KindCounts:
        b = by_id[lc.comment_id]
        out = labels_comment_result(
            lc,
            b.record,
            b.text,
            page_texts(freeze, lc.comment_id),
            annotator=f"g0-u1-{reader}",
            rubric_version=rubric,
            issues=issues,
            quotes_only=True,
        )
        counts = r.KindCounts()
        for o in out.occurrences:
            counts.add(o.kind)
        return counts

    return convert, rubric


@g0_app.command("import")
def import_cmd(
    set_id: SetArg,
    unit: Annotated[t.Unit, typer.Option("--unit", help="u1, u2, u3 or u4.")],
    reader: Annotated[r.Reader, typer.Option("--reader", help="a (opus) or b (sonnet).")],
    model_id: Annotated[
        str, typer.Option("--model-id", help="The reader's model ID, as its session reports it.")
    ],
    labels: Annotated[Path, typer.Option("--labels", help="The reader's labels file.")],
) -> None:
    """Check one reader's labels file against its unit's schema and grid (U1: its quotes),
    record the result in data/manifests/g0/reads.json and keep a copy in data/work/g0/.
    Failing comments are listed by ID, to be re-read once by a fresh reader."""
    root = data_dir()
    s = load_set(root, set_id)
    try:
        r.check_model_id(model_id)
        body = labels.read_text(encoding="utf-8")
    except r.ReadError as err:
        raise fail(f"Refused: {err}") from None
    except OSError as err:
        raise fail(f"Can't read the labels file ({type(err).__name__})") from None
    sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
    grids_sha: str | None = None
    grids: dict[str, g.CommentGrid] | None = None
    convert = None
    rubric: str | None = None
    if unit == t.Unit.u1:
        convert, rubric = _u1_converter(root, s, reader)
    else:
        path = grids_path(root, s.set_id)
        if not path.is_file():
            raise fail(f"No grids file at {path}: run `g0 grid {s.set_id}` first")
        gf = g.GridsFile.model_validate_json(path.read_text(encoding="utf-8"))
        grids = {c.comment_id: c for c in gf.comments}
        grids_sha = sha256_file(path)
    try:
        parsed = r.parse(body, unit, s.set_id)
    except r.ReadError as err:
        raise fail(f"Refused, nothing recorded: {err}") from None
    valid, failed = r.check_comments(parsed, set(s.comment_ids), grids, convert)
    total = r.KindCounts()
    for k in valid.values():
        total.claim += k.claim
        total.recommendation += k.recommendation
    stored = stored_labels_path(root, s.set_id, unit, reader, sha)
    new = r.ReadImport(
        set_id=s.set_id,
        unit=unit,
        reader=reader,
        model_id=model_id,
        labels_sha256=sha,
        stored=stored.relative_to(root).as_posix(),
        grids_sha256=grids_sha,
        rubric_version=rubric,
        imported_at=datetime.now(UTC).isoformat(timespec="seconds"),
        comments_in_file=len(parsed.comments) + len(parsed.failed),
        valid=sorted(valid),
        failed=[r.FailedComment(comment_id=c, problems=p) for c, p in sorted(failed.items())],
        positives=total,
    )
    reads = load_reads(root)
    try:
        added = r.add_import(reads, new)
    except r.ReadError as err:
        raise fail(f"Refused, nothing recorded: {err}") from None
    if not added:
        typer.echo(f"Unchanged: this file (sha256 {sha}) is already imported for {unit}/{reader}")
    else:
        stored.parent.mkdir(parents=True, exist_ok=True)
        if not stored.exists():
            stored.write_text(body, encoding="utf-8")
        _write_atomic(reads_path(root), reads.model_dump_json(indent=2) + "\n")
        typer.echo(
            f"{unit}/{reader}: {new.comments_in_file} comments, {len(new.valid)} valid, "
            f"{len(new.failed)} failed; positives claim {total.claim}, "
            f"recommendation {total.recommendation}; sha256 {sha}"
        )
        for f in new.failed:
            typer.echo(f"  failed {f.comment_id}: {'; '.join(f.problems)}")
    cov = r.coverage(reads, s.set_id, unit, reader, s.comment_ids)
    typer.echo(
        f"{unit}/{reader} so far: {len(cov.valid)}/{len(s.comment_ids)} valid, "
        f"{len(cov.failing)} failing, {len(cov.missing)} not read"
    )
    again = cov.failed_after_reread()
    if again:
        typer.echo(f"Failed after a re-read (stop criterion 2): {', '.join(again)}")


def _write_atomic(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, path)
