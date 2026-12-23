"""`evidence-mapper g1r ...`: G1r, the lead's review of the model's memoryless U2 extractions
(change `g1r-qwen-review`, design Decision 1).

Every command runs the guard (`guard.py`) first. No command calls a model. Terminal output
holds IDs, counts and hashes only (SP-01).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import typer

from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.inputs import set_id as make_set_id
from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.evaluation.g0.cli import REFUSED, data_dir, fail, sha256_file
from evidence_mapper.evaluation.g0.grid import CommentGrid, GridsFile, comment_grid
from evidence_mapper.evaluation.g0b import review as rv
from evidence_mapper.evaluation.g1r import constants as k
from evidence_mapper.evaluation.g1r import freeze as fz
from evidence_mapper.evaluation.g1r import guard as gd
from evidence_mapper.evaluation.g1r import labels as lb
from evidence_mapper.runs.guard import DevSelection
from evidence_mapper.runs.inputs import dev_tasks
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import git_info, split_path
from evidence_mapper.split.text import SplitInputError, load_freeze, splits_dir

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


# --- the lead's review (task 5.1) ---

REVIEW_FILE = Path("work") / "g1r" / "review.json"  # under the data directory (gitignored)
PAGE = rv.PageText(title=k.PAGE_TITLE, help=k.HELP, definitions=k.DEFINITIONS)


def load_grids(ctx: Ctx) -> tuple[dict[str, CommentGrid], str]:
    """G0's committed dev30 grids for G1r's comments, and the file's SHA-256."""
    path = fz.grids_path(ctx.root, ctx.set_id)
    if not path.is_file():
        raise fail(f"No grids file at {path} (G0's dev30 grids)")
    gf = GridsFile.model_validate_json(path.read_text(encoding="utf-8"))
    grids = {c.comment_id: c for c in gf.comments if c.comment_id in set(ctx.comment_ids)}
    missing = [c for c in ctx.comment_ids if c not in grids]
    if missing:
        raise fail(f"{path.name} has no grid for: {', '.join(missing)}")
    return grids, sha256_file(path)


def run_labels(ctx: Ctx, grids: dict[str, CommentGrid]) -> rv.ReaderLabels:
    try:
        return lb.qwen_labels(fz.outputs_path(ctx.root, k.RUN_ID), grids, ctx.comment_ids)
    except lb.LabelsError as err:
        raise fail(err, REFUSED) from None


def texts(ctx: Ctx, grids: dict[str, CommentGrid]) -> dict[str, BuiltTask]:
    """Task texts rebuilt from the freeze, checked against dev30's committed hashes, and
    each comment's grid rebuilt from its text and checked against the grids file."""
    try:
        freeze = load_freeze(ctx.root, ctx.index.manifest.freeze_id)
        built = dev_tasks(
            ctx.root,
            freeze,
            ctx.index,
            DevSelection(ctx.index.split_id, (ctx.set_id,), tuple(ctx.comment_ids)),
        )
    except (AnnotateError, SplitInputError) as err:
        raise fail(err) from None
    problems = []
    for t in built:
        cid = t.record.comment_id
        if grids[cid].text_sha256 != t.record.text_sha256:
            problems.append(f"{cid}: task text differs from the grids file's hash")
        elif comment_grid(t) != grids[cid]:
            problems.append(f"{cid}: rebuilt grid differs from the grids file")
    if problems:
        raise fail("Refused:\n  " + "\n  ".join(problems), REFUSED)
    return {t.record.comment_id: t for t in built}


@dataclass(frozen=True)
class Review:
    labels: rv.ReaderLabels
    load: Callable[[], rv.ReviewFile]


def open_review(ctx: Ctx) -> tuple[Review, dict[str, CommentGrid]]:
    """The labels and a loader for the saved review, bound to the grids and outputs."""
    grids, grids_sha = load_grids(ctx)
    labels = run_labels(ctx, grids)

    def load() -> rv.ReviewFile:
        return rv.load_review(ctx.root, ctx.set_id, grids_sha, labels, review_file=REVIEW_FILE)

    try:
        load()
    except rv.ReviewError as err:
        raise fail(err, REFUSED) from None
    return Review(labels, load), grids


def make_server(ctx: Ctx, port: int = 0) -> tuple[rv.ReviewServer, Review]:
    """Checks, labels, texts and the page's server (review.json is written at once)."""
    check_frozen(ctx)
    review, grids = open_review(ctx)
    tasks = texts(ctx, grids)
    try:
        server = rv.review_server(
            ctx.root,
            review.load,
            review.labels,
            ctx.comment_ids,
            tasks,
            grids,
            port,
            review_file=REVIEW_FILE,
            page=PAGE,
        )
    except rv.ReviewError as err:
        raise fail(err) from None
    return server, review


@g1r_app.command("review")
def review_cmd(
    port: Annotated[int, typer.Option("--port", help="Port (0: any free port).")] = 0,
    browser: Annotated[
        bool, typer.Option("--browser/--no-browser", help="Open the page in a browser.")
    ] = True,
) -> None:
    """The lead's review page: mark each of the model's propositions Agree or Disagree, and
    add Missing marks. Every click is saved to data/work/g1r/review.json (gitignored).
    Refuses until data/manifests/g1r/frozen.json is committed, on a configuration that
    differs from it, and on inputs without gate.md's hashes."""
    ctx = load_ctx()
    server, review = make_server(ctx, port)
    p = rv.progress(review.load(), review.labels, ctx.comment_ids)
    typer.echo(
        f"Review: {p.total} comments, {p.propositions} propositions; {p.done} comments done, "
        f"{p.marked} propositions marked so far"
    )
    typer.echo("Review page (this machine only). Open this link if no browser opens:")
    typer.echo(server.url)
    typer.echo("Every click is saved. Press Ctrl+C here when you're done or taking a break.")
    if browser:
        import webbrowser

        webbrowser.open(server.url)
    try:
        server.httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.httpd.server_close()
    summary(review.load(), review.labels, ctx.comment_ids)


def summary(review: rv.ReviewFile, labels: rv.ReaderLabels, ids: list[str]) -> None:
    p = rv.progress(review, labels, ids)
    typer.echo(
        f"Review page stopped: {p.done} of {p.total} comments done, {p.marked} of "
        f"{p.propositions} propositions marked, {p.missing} Missing marks, "
        f"{p.seconds_open / 60:.1f} min open in all"
    )
    if rv.complete(review, labels, ids):
        typer.echo("The review is complete: `g1r score` can run.")
    else:
        left = [
            c
            for c in rv.reviewed(labels, ids)
            if not review.comments.get(c, rv.CommentReview()).done or rv.unmarked(review, labels, c)
        ]
        typer.echo(f"Not done yet: {len(left)} comments")
