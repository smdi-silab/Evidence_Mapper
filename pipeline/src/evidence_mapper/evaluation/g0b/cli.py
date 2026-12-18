"""`evidence-mapper g0b ...`: G0b, the acceptability anchor (change `g0b-acceptability`, design
Decision 1).

Every command runs the guard in `guard.py` before it reads any text. Terminal output holds
IDs, counts, hashes and costs only (SP-01).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import typer

from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.inputs import set_id as make_set_id
from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.evaluation.g0 import grid as g
from evidence_mapper.evaluation.g0.cli import REFUSED, data_dir, fail, sha256_file, write_once
from evidence_mapper.evaluation.g0b import anchor_set as an
from evidence_mapper.evaluation.g0b import tasks as tk
from evidence_mapper.evaluation.g0b.guard import (
    SPLIT_ID,
    G0bRefusal,
    G0bSets,
    Scope,
    check_comments,
    check_set,
    pool,
)
from evidence_mapper.extraction.baseline import SEGMENTER_VERSION
from evidence_mapper.runs.guard import DevSelection
from evidence_mapper.runs.inputs import dev_tasks
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import SplitInputError, load_freeze, splits_dir

g0b_app = typer.Typer(
    help="G0b, the acceptability anchor: the anchor, reader tasks, reads, validity, the "
    "lead's review and scoring (g0b-acceptability).",
    no_args_is_help=True,
)

DEFAULT_SETS = G0bSets()
SplitOpt = Annotated[str, typer.Option("--split", help="The split (the gate's by default).")]


def g0b_dir(root: Path) -> Path:
    """Committed G0b manifests: IDs, offsets, counts and hashes only."""
    return root / "manifests" / "g0b"


def anchor_path(root: Path) -> Path:
    return g0b_dir(root) / "anchor.json"


def anchor_grids_path(root: Path) -> Path:
    return g0b_dir(root) / "anchor.grids.json"


def dev30_grids_path(root: Path, freeze_id: str) -> Path:
    """G0's committed dev30 grids, reused unchanged."""
    return root / "manifests" / "g0" / f"{make_set_id(freeze_id, G0bSets().dev30)}.grids.json"


@dataclass(frozen=True)
class Ctx:
    root: Path
    index: SplitIndex
    sets: G0bSets

    @property
    def freeze_id(self) -> str:
        return self.index.manifest.freeze_id


def load_ctx(split_id: str, sets: G0bSets = DEFAULT_SETS) -> Ctx:
    root = data_dir()
    path = split_path(splits_dir(root), split_id)
    if not path.is_file():
        raise fail(f"No split manifest at {path}")
    return Ctx(root, SplitIndex.load(path), sets)


def guarded(ctx: Ctx, ids: list[str], scope: Scope) -> list[str]:
    try:
        return check_comments(ctx.root, ctx.index, ids, scopes=(scope,), sets=ctx.sets)
    except G0bRefusal as err:
        raise fail(err, REFUSED) from None
    except AnnotateError as err:
        raise fail(err) from None


def build(ctx: Ctx, ids: list[str], set_ids: tuple[str, ...] = ()) -> list[BuiltTask]:
    """Task texts rebuilt from the freeze (DS-03 page limits applied, as for dev30), checked
    against the named sets' committed hashes. Call only after the guard."""
    try:
        freeze = load_freeze(ctx.root, ctx.freeze_id)
        return dev_tasks(
            ctx.root, freeze, ctx.index, DevSelection(ctx.index.split_id, set_ids, tuple(ids))
        )
    except (AnnotateError, SplitInputError) as err:
        raise fail(err) from None


def load_anchor(root: Path) -> tuple[an.AnchorFile, str]:
    path = anchor_path(root)
    if not path.is_file():
        raise fail(f"No anchor file at {path}: run `g0b anchor-order` first")
    return an.AnchorFile.model_validate_json(path.read_text(encoding="utf-8")), sha256_file(path)


def load_anchor_grids(root: Path) -> an.AnchorGridsFile:
    path = anchor_grids_path(root)
    if not path.is_file():
        raise fail(f"No anchor grids file at {path}: run `g0b grid` first")
    return an.AnchorGridsFile.model_validate_json(path.read_text(encoding="utf-8"))


@g0b_app.command("anchor-order")
def anchor_order_cmd(split: SplitOpt = SPLIT_ID) -> None:
    """Count every anchor-pool comment's grid sentences and apply the anchor rule (gate.md
    Data). Writes data/manifests/g0b/anchor.json: counts, strata, the chosen comments and
    cuts, no text. Written once, before any reader runs."""
    ctx = load_ctx(split)
    try:
        ids = pool(ctx.root, ctx.index, ctx.sets)
    except G0bRefusal as err:
        raise fail(err, REFUSED) from None
    ids = guarded(ctx, ids, Scope.POOL)
    order = {c.representative: c.order for c in ctx.index.manifest.clusters}
    counts = [(t.record.comment_id, len(g.comment_grid(t).sentences)) for t in build(ctx, ids)]
    try:
        out = an.apply_rule([(cid, order[cid], n) for cid, n in counts])
    except an.AnchorRuleError as err:
        raise fail(err, REFUSED) from None
    out.split_id = ctx.index.split_id
    out.freeze_id = ctx.freeze_id
    out.grid_version = g.GRID_VERSION
    out.grid_code_sha256 = sha256_file(Path(g.__file__))
    out.splitter_sha256 = sha256_file(Path(g.baseline.__file__))
    digest = write_once(anchor_path(ctx.root), out)
    short = [a for a in out.anchor if a.stratum == an.Stratum.short]
    long = [a for a in out.anchor if a.stratum == an.Stratum.long]
    excluded = sum(1 for p in out.pool if p.stratum == an.Stratum.excluded)
    typer.echo(f"pool: {len(out.pool)} comments ({excluded} under {out.rule.min_sentences})")
    typer.echo(f"short stratum: {len(short)} comments, {out.short_sentences} sentences")
    typer.echo(
        f"long stratum: {len(long)} comments ({out.long_found} in the pool), "
        f"{out.long_sentences} sentences after cuts ({sum(a.cut for a in long)} cut)"
    )
    typer.echo(f"anchor: {len(out.anchor)} comments, {out.total} sentences (cap {out.rule.cap})")
    if not out.short_reached_min_total:
        typer.echo(f"Note: the short stratum didn't reach {out.rule.short_min_total} sentences")
    if len(long) < out.rule.long_take:
        typer.echo(f"Note: the pool has fewer than {out.rule.long_take} long comments")
    typer.echo(f"sha256 {digest}")


@g0b_app.command("grid")
def grid_cmd(split: SplitOpt = SPLIT_ID) -> None:
    """Write data/manifests/g0b/anchor.grids.json: G0's grid for each anchor comment, a cut
    comment kept to its first sentences, with G0's IDs and offsets. No text."""
    ctx = load_ctx(split)
    anchor, anchor_sha = load_anchor(ctx.root)
    if anchor.split_id != ctx.index.split_id:
        raise fail(f"anchor.json is over split {anchor.split_id}, not {ctx.index.split_id}")
    ids = guarded(ctx, [a.comment_id for a in anchor.anchor], Scope.POOL)
    by_id = {t.record.comment_id: t for t in build(ctx, ids)}
    grids: list[g.CommentGrid] = []
    cuts: dict[str, int] = {}
    problems: list[str] = []
    for a in anchor.anchor:
        full = g.comment_grid(by_id[a.comment_id])
        if len(full.sentences) != a.sentences:
            problems.append(f"{a.comment_id}: {len(full.sentences)} sentences, not {a.sentences}")
            continue
        if a.cut:
            cuts[a.comment_id] = a.sentences
            grids.append(an.cut_grid(full, a.kept))
        else:
            grids.append(full)
    if problems:
        raise fail("Refused, nothing written:\n  " + "\n  ".join(problems))
    out = an.AnchorGridsFile(
        set_id=make_set_id(ctx.freeze_id, an.ANCHOR_SET),
        split_id=ctx.index.split_id,
        freeze_id=ctx.freeze_id,
        splitter=f"extraction.baseline.sentences@{SEGMENTER_VERSION}",
        splitter_sha256=sha256_file(Path(g.baseline.__file__)),
        grid_code_sha256=sha256_file(Path(g.__file__)),
        counts=g.GridCounts(
            comments=len(grids),
            sentences=sum(len(c.sentences) for c in grids),
            passages=sum(len(c.passages) for c in grids),
        ),
        comments=grids,
        anchor_sha256=anchor_sha,
        cuts=cuts,
    )
    digest = write_once(anchor_grids_path(ctx.root), out)
    typer.echo(f"{out.counts.comments} comments, {out.counts.sentences} sentences, {len(cuts)} cut")
    typer.echo(f"sha256 {digest}")


@g0b_app.command("tasks")
def tasks_cmd(
    which: Annotated[tk.G0bSet, typer.Option("--set", help="dev30 or anchor.")],
    split: SplitOpt = SPLIT_ID,
) -> None:
    """Write the reader task files (gitignored data/work/g0b/<set>/tasks/; text stays local),
    in G0's format, pointing to docs/g0b/reader-u2m.md."""
    ctx = load_ctx(split)
    grids: g.GridsFile
    if which == tk.G0bSet.dev30:
        try:
            ids = check_set(ctx.root, ctx.index, ctx.sets.dev30, sets=ctx.sets)
        except G0bRefusal as err:
            raise fail(err, REFUSED) from None
        except AnnotateError as err:
            raise fail(err) from None
        path = dev30_grids_path(ctx.root, ctx.freeze_id)
        if not path.is_file():
            raise fail(f"No grids file at {path} (G0's dev30 grids)")
        grids = g.GridsFile.model_validate_json(path.read_text(encoding="utf-8"))
        built = build(ctx, ids, (make_set_id(ctx.freeze_id, ctx.sets.dev30),))
    else:
        path = anchor_grids_path(ctx.root)
        grids = load_anchor_grids(ctx.root)
        ids = guarded(ctx, [c.comment_id for c in grids.comments], Scope.POOL)
        built = build(ctx, ids)
    try:
        paths, escaped = tk.write_tasks(ctx.root, which, built, grids)
    except tk.TaskFileError as err:
        raise fail(err) from None
    n_units = sum(len(grids.comment(b.record.comment_id).sentences) for b in built)
    typer.echo(f"{which}: {len(paths)} task files in {tk.tasks_dir(ctx.root, which)}")
    typer.echo(f"{n_units} sentences, from {path.name} (sha256 {sha256_file(path)})")
    if escaped:
        typer.echo(f"{escaped} comments had a data tag escaped in their text")
