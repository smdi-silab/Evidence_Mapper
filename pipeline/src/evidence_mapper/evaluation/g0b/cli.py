"""`evidence-mapper g0b ...`: G0b, the acceptability anchor (change `g0b-acceptability`, design
Decision 1).

Every command runs the guard in `guard.py` before it reads any text. Terminal output holds
IDs, counts, hashes and costs only (SP-01).
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import typer

from evidence_mapper.annotate.inputs import AnnotateError, rubric_info
from evidence_mapper.annotate.inputs import set_id as make_set_id
from evidence_mapper.annotate.ls_import import issue_list_for
from evidence_mapper.annotate.tasks import BuiltTask, load_task_manifest
from evidence_mapper.config import Settings
from evidence_mapper.evaluation.g0 import cli as g0_cli
from evidence_mapper.evaluation.g0 import grid as g
from evidence_mapper.evaluation.g0 import reads as r
from evidence_mapper.evaluation.g0 import tasks as g0_tasks
from evidence_mapper.evaluation.g0 import validity as v
from evidence_mapper.evaluation.g0.cli import (
    REFUSED,
    _write_atomic,
    data_dir,
    fail,
    sha256_file,
    write_once,
)
from evidence_mapper.evaluation.g0.tasks import Unit
from evidence_mapper.evaluation.g0b import anchor_set as an
from evidence_mapper.evaluation.g0b import freeze as fz
from evidence_mapper.evaluation.g0b import tasks as tk
from evidence_mapper.evaluation.g0b import validity as bv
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
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.limits import LIMITS_FILE, LimitsError, load_limits
from evidence_mapper.models.prices import PRICE_FILE, PriceError, load_prices, runs_manifest_dir
from evidence_mapper.models.prompts import PromptError, load_prompt
from evidence_mapper.runs.guard import DevSelection
from evidence_mapper.runs.inputs import dev_tasks
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import git_info, split_path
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


# --- reader import (task 4.1) ---


def reads_path(root: Path) -> Path:
    return g0b_dir(root) / "reads.json"


def stored_labels_path(root: Path, which: tk.G0bSet, reader: r.Reader, sha: str) -> Path:
    """The kept copy of an imported labels file (gitignored: it holds statements)."""
    return root / "work" / "g0b" / str(which) / "reads" / str(reader) / f"{sha[:16]}.json"


def load_reads(root: Path) -> r.ReadsFile:
    path = reads_path(root)
    if not path.is_file():
        return r.ReadsFile()
    return r.ReadsFile.model_validate_json(path.read_text(encoding="utf-8"))


@dataclass(frozen=True)
class ReadSet:
    """One G0b set as the readers see it: its set ID, comments (guarded) and grids."""

    which: tk.G0bSet
    set_id: str
    comment_ids: list[str]
    grids: dict[str, g.CommentGrid]
    grids_path: Path


def read_set(ctx: Ctx, which: tk.G0bSet) -> ReadSet:
    """dev30 on G0's committed grids, or the anchor on anchor.grids.json. Guarded."""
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
        gf = g.GridsFile.model_validate_json(path.read_text(encoding="utf-8"))
        sid = make_set_id(ctx.freeze_id, ctx.sets.dev30)
    else:
        path = anchor_grids_path(ctx.root)
        gf = load_anchor_grids(ctx.root)
        ids = guarded(ctx, [c.comment_id for c in gf.comments], Scope.POOL)
        sid = make_set_id(ctx.freeze_id, an.ANCHOR_SET)
    grids = {c.comment_id: c for c in gf.comments}
    missing = [c for c in ids if c not in grids]
    if missing:
        raise fail(f"{path.name} has no grid for: {', '.join(missing)}")
    return ReadSet(which, sid, ids, grids, path)


@g0b_app.command("import")
def import_cmd(
    which: Annotated[tk.G0bSet, typer.Option("--set", help="dev30 or anchor.")],
    reader: Annotated[r.Reader, typer.Option("--reader", help="a (opus) or b (sonnet).")],
    model_id: Annotated[
        str, typer.Option("--model-id", help="The reader's model ID, as its session reports it.")
    ],
    labels: Annotated[Path, typer.Option("--labels", help="The reader's labels file.")],
    split: SplitOpt = SPLIT_ID,
) -> None:
    """Check one reader's memoryless U2 labels file against G0's U2 reader schema and the
    set's grid, record the result in data/manifests/g0b/reads.json and keep a copy in
    data/work/g0b/. Failing comments are listed by ID, to be re-read once by a fresh reader.
    Reader B doesn't read the anchor."""
    if which == tk.G0bSet.anchor and reader == r.Reader.b:
        raise fail("Refused: reader B doesn't read the anchor (only reader A is reviewed)", REFUSED)
    ctx = load_ctx(split)
    rs = read_set(ctx, which)
    check_frozen(ctx)
    try:
        r.check_model_id(model_id)
        body = labels.read_text(encoding="utf-8")
    except r.ReadError as err:
        raise fail(f"Refused: {err}") from None
    except OSError as err:
        raise fail(f"Can't read the labels file ({type(err).__name__})") from None
    sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
    try:
        parsed = r.parse(body, Unit.u2, rs.set_id)
    except r.ReadError as err:
        raise fail(f"Refused, nothing recorded: {err}") from None
    valid, failed = r.check_comments(parsed, set(rs.comment_ids), rs.grids)
    total = r.KindCounts()
    for k in valid.values():
        total.claim += k.claim
        total.recommendation += k.recommendation
    stored = stored_labels_path(ctx.root, which, reader, sha)
    new = r.ReadImport(
        set_id=rs.set_id,
        unit=Unit.u2,
        reader=reader,
        model_id=model_id,
        labels_sha256=sha,
        stored=stored.relative_to(ctx.root).as_posix(),
        grids_sha256=sha256_file(rs.grids_path),
        rubric_version=None,
        imported_at=datetime.now(UTC).isoformat(timespec="seconds"),
        comments_in_file=len(parsed.comments) + len(parsed.failed),
        valid=sorted(valid),
        failed=[r.FailedComment(comment_id=c, problems=p) for c, p in sorted(failed.items())],
        positives=total,
    )
    reads = load_reads(ctx.root)
    try:
        added = r.add_import(reads, new)
    except r.ReadError as err:
        raise fail(f"Refused, nothing recorded: {err}") from None
    if not added:
        typer.echo(f"Unchanged: this file (sha256 {sha}) is already imported for {which}/{reader}")
    else:
        stored.parent.mkdir(parents=True, exist_ok=True)
        if not stored.exists():
            stored.write_text(body, encoding="utf-8")
        _write_atomic(reads_path(ctx.root), reads.model_dump_json(indent=2) + "\n")
        typer.echo(
            f"{which}/{reader}: {new.comments_in_file} comments, {len(new.valid)} valid, "
            f"{len(new.failed)} failed; propositions claim {total.claim}, "
            f"recommendation {total.recommendation}; sha256 {sha}"
        )
        for f in new.failed:
            typer.echo(f"  failed {f.comment_id}: {'; '.join(f.problems)}")
    cov = r.coverage(reads, rs.set_id, Unit.u2, reader, rs.comment_ids)
    typer.echo(
        f"{which}/{reader} so far: {len(cov.valid)}/{len(rs.comment_ids)} valid, "
        f"{len(cov.failing)} failing, {len(cov.missing)} not read"
    )
    again = cov.failed_after_reread()
    if again:
        typer.echo(f"Failed after a re-read (stop criterion 2): {', '.join(again)}")


def _config_args(ctx: Ctx) -> tuple[str, str, str]:
    sid = make_set_id(ctx.freeze_id, ctx.sets.dev30)
    try:
        version = load_task_manifest(ctx.root, sid).issue_list_version
    except AnnotateError as err:
        raise fail(err) from None
    return sid, make_set_id(ctx.freeze_id, an.ANCHOR_SET), version


def check_frozen(ctx: Ctx, *, clean: bool = False) -> None:
    """Scored commands run only on the frozen configuration (task 5.6); scored validity runs
    and `score` also need a clean working tree."""
    try:
        fz.check(ctx.root, *_config_args(ctx))
        if clean:
            fz.check_clean(git_info())
    except (fz.FreezeError, LimitsError) as err:
        raise fail(err, REFUSED) from None


@g0b_app.command("freeze")
def freeze_cmd(split: SplitOpt = SPLIT_ID) -> None:
    """Write data/manifests/g0b/frozen.json from a clean tree (exclusive create). Committing
    it is the freeze: after it, every scored command refuses a changed configuration."""
    ctx = load_ctx(split)
    try:
        config = fz.current_config(ctx.root, *_config_args(ctx))
        path = fz.write_freeze(ctx.root, fz.make_freeze(config, git_info()))
    except (fz.FreezeError, LimitsError) as err:
        raise fail(err, REFUSED) from None
    typer.echo(f"Wrote {path}: {len(config.files)} files hashed")
    typer.echo(f"sha256 {sha256_file(path)}")


# --- validity runs (task 5.3) ---


def validity_inputs(ctx: Ctx, *, smoke: bool) -> v.RunInputs:
    """Guard, texts and grids. Smoke runs take the 23 pilot comments, grids built in memory;
    scored runs take dev30 on G0's committed grids, checked against the rebuilt texts."""
    from evidence_mapper.runs.design import DesignRefusal, check_design

    names = ctx.sets.pilot if smoke else (ctx.sets.dev30,)
    ids: list[str] = []
    for name in names:
        try:
            ids += check_set(ctx.root, ctx.index, name, smoke=smoke, sets=ctx.sets)
        except G0bRefusal as err:
            raise fail(err, REFUSED) from None
        except AnnotateError as err:
            raise fail(err) from None
    ids = list(dict.fromkeys(ids))
    set_ids = tuple(make_set_id(ctx.freeze_id, n) for n in names)
    tasks = build(ctx, ids, set_ids)
    try:
        freeze = load_freeze(ctx.root, ctx.freeze_id)
        design = check_design()
        issues = issue_list_for(ctx.root, load_task_manifest(ctx.root, set_ids[0]))
    except (AnnotateError, SplitInputError) as err:
        raise fail(err) from None
    except DesignRefusal as err:
        raise fail(err, REFUSED) from None
    grids_sha: str | None = None
    if smoke:
        grids = {b.record.comment_id: g.comment_grid(b) for b in tasks}
    else:
        path = dev30_grids_path(ctx.root, ctx.freeze_id)
        if not path.is_file():
            raise fail(f"No grids file at {path} (G0's dev30 grids)")
        gf = g.GridsFile.model_validate_json(path.read_text(encoding="utf-8"))
        problems = g0_tasks.check_grids(tasks, gf)
        if problems:
            raise fail("Refused:\n  " + "\n  ".join(problems))
        grids = {c.comment_id: c for c in gf.comments}
        grids_sha = sha256_file(path)
    return v.RunInputs(
        data_dir=ctx.root,
        freeze=freeze,
        index=ctx.index,
        set_ids=set_ids,
        tasks=tasks,
        grids=grids,
        grids_sha256=grids_sha,
        rubric=rubric_info(),
        issues=issues,
        design=design,
    )


@g0b_app.command("validity")
def validity_cmd(
    run: Annotated[
        int | None, typer.Option("--run", min=1, max=bv.RUNS, help="Scored run number, 1 to 3.")
    ] = None,
    smoke: Annotated[
        bool, typer.Option("--smoke", help="Smoke-test g0-u2@v2 on the 23 pilot comments.")
    ] = False,
    budget_usd: Annotated[
        Decimal | None,
        typer.Option("--budget-usd", help="Approved budget for this run (no default)."),
    ] = None,
    estimate_only: Annotated[
        bool, typer.Option("--estimate-only", help="Run every check and print the estimate only.")
    ] = False,
    split: SplitOpt = SPLIT_ID,
) -> None:
    """Qwen3 32B validity for memoryless U2 with prompt g0-u2@v2 (gate.md V). Calls Bedrock
    unless --estimate-only.

    Prints the estimate first; refuses over --budget-usd, over what is left of G0b's $1 or
    300 attempts, a repeated scored run, and scored runs before the freeze. Output stays in
    data/work/runs/; the terminal shows IDs, counts, tokens and cost."""
    if smoke and run is not None:
        raise fail("Refused: a smoke run takes no --run", REFUSED)
    ctx = load_ctx(split)
    inputs = validity_inputs(ctx, smoke=smoke)
    try:
        prompt = load_prompt(bv.PROMPT)
        prices = load_prices(runs_manifest_dir(ctx.root) / PRICE_FILE)
        cap = load_limits(runs_manifest_dir(ctx.root) / LIMITS_FILE).cap(v.CAP_STAGE, v.MODEL_ID)
    except (PromptError, PriceError, LimitsError) as err:
        raise fail(err) from None
    planned = v.plan_calls(bv.UNIT, inputs.tasks, inputs.grids, prompt, cap)
    est = cost_mod.estimate({v.MODEL_ID: planned}, prices, v.assumptions(bv.UNIT))
    led = bv.ledger(ctx.root)
    kind = "smoke (not scored)" if smoke else f"scored, run {run or '?'} of {bv.RUNS}"
    typer.echo(
        f"{bv.UNIT_TAG} {kind}: {len(inputs.tasks)} comments, prompt {prompt.prompt_id} "
        f"({prompt.sha256[:12]}), max output tokens {cap}"
    )
    typer.echo(cost_mod.format_estimate(est))
    typer.echo(f"worst case: {v.worst_case_attempts(planned)} attempts (every call retried twice)")
    if not smoke:
        typer.echo(
            f"{bv.RUNS} runs: {bv.RUNS * len(planned)} calls, est ${bv.RUNS * est.total_usd}"
        )
    typer.echo(
        f"G0b so far: ${cost_mod.usd(led.spent_usd)} of ${bv.BUDGET_USD}, "
        f"{led.attempts} of {bv.ATTEMPT_CEILING} attempts, {len(led.runs)} runs"
    )
    if estimate_only:
        typer.echo("estimate only: no call was made")
        return
    if not smoke:
        check_frozen(ctx, clean=True)
        if run is None:
            raise fail("A scored run needs --run (1 to 3)")
    if budget_usd is None:
        raise fail(
            "Refused: a run needs --budget-usd (approved by the lead); no call was made", REFUSED
        )
    try:
        if not smoke:
            assert run is not None
            bv.check_not_run(ctx.root, inputs.set_ids[0], run)
        bv.check_ceilings(ctx.root, est.total_usd, budget_usd)
    except v.ValidityRefusal as err:
        raise fail(f"Refused: {err}", REFUSED) from None
    adapter = g0_cli._adapter(Settings())
    result = v.run_validity(
        inputs=inputs,
        unit=bv.UNIT,
        run=None if smoke else run,
        adapter=adapter,
        prompt=prompt,
        cap=cap,
        prices=prices,
        spend=bv.spend(ctx.root, budget_usd, prices),
        estimated_usd=est.total_usd,
        git=git_info(),
        extra_versions={"g0b_unit": bv.UNIT_TAG},
        expected_prompt=bv.PROMPT,
        naming=bv.NAMING,
    )
    tl = result.tally
    typer.echo(
        f"{result.run_id}: calls {tl.made}/{tl.planned} made, valid {tl.valid}/{tl.denominator}, "
        f"infrastructure errors {tl.infrastructure_errors}, invalid {tl.invalid_by or 0}, "
        f"cost ${result.measured_usd}"
    )
    if not tl.complete:
        typer.echo("INCOMPLETE: see the manifest's notes")
