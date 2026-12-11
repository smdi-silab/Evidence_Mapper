"""`evidence-mapper annotate …` (spec 006). Offline; file exchange with Label Studio only.

Output to the terminal and to logs holds IDs, counts and paths only (SP-01).
"""

import json
import logging
import re
from pathlib import Path
from typing import Annotated

import typer

from evidence_mapper.annotate import adjudicate as adj_mod
from evidence_mapper.annotate import agreement as agreement_mod
from evidence_mapper.annotate import config as config_mod
from evidence_mapper.annotate import groups as groups_mod
from evidence_mapper.annotate import holdout as holdout_mod
from evidence_mapper.annotate import ls_import
from evidence_mapper.annotate import pairs as pairs_mod
from evidence_mapper.annotate import report as report_mod
from evidence_mapper.annotate import review as review_mod
from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.annotate import timing as timing_mod
from evidence_mapper.annotate.inputs import (
    AnnotateError,
    adjudication_path,
    configs_dir,
    is_holdout,
    load_issue_list,
    manifests_dir,
    refuse_holdout,
    require_holdout,
    rubric_info,
)
from evidence_mapper.annotate.inputs import (
    set_id as make_set_id,
)
from evidence_mapper.annotate.models import PairLabelRecord
from evidence_mapper.config import Settings
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import SplitInputError, load_freeze, sha256_file, splits_dir

logger = logging.getLogger(__name__)

annotate_app = typer.Typer(
    help="Annotation in Label Studio and agreement measurement (spec 006). Dev sets, and the "
    "holdout set built in split order (FR-12 to FR-18).",
    no_args_is_help=True,
)

REFUSED = 2

IssuesOption = Annotated[
    Path,
    typer.Option(
        "--issues", help="Issue list file, e.g. data/manifests/issues/issues.v0.json (TX-05)."
    ),
]


def _fail(err: Exception, code: int = 1) -> typer.Exit:
    typer.echo(str(err), err=True)
    return typer.Exit(code=code)


@annotate_app.command("tasks")
def tasks_command(
    ctx: typer.Context,
    split_id: Annotated[str, typer.Argument(help="Split ID, e.g. EPA-HQ-OW-2023-0222.v1.split1.")],
    name: Annotated[str, typer.Option("--set", help="Set name, e.g. task10 or holdout.")],
    issues: IssuesOption,
    comment_ids: Annotated[
        list[str] | None, typer.Argument(help="Development representatives (dev sets only).")
    ] = None,
    holdout: Annotated[
        bool, typer.Option("--holdout", help="Build the next holdout batch (FR-12).")
    ] = False,
    next_n: Annotated[
        int | None, typer.Option("--next", min=1, help="Holdout: clusters in this batch.")
    ] = None,
) -> None:
    """Build pass 1 Label Studio tasks (FR-1; holdout batches FR-12).

    Dev sets: the named development representatives. Writes the task file (comment text) to
    data/work/annotation/<set-id>/ and the task manifest (IDs, hashes, offsets) to
    data/manifests/annotation/<set-id>/tasks.json (commit it). Refuses holdout comments,
    non-representatives and unknown IDs, writing nothing.

    Holdout: `--holdout --set holdout --next N` builds the next N marked holdout clusters in
    split order; no comment IDs. Writes pass1.batch-<n>.tasks.json (local) and grows the
    task manifest.
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        index = SplitIndex.load(split_path(splits_dir(data_dir), split_id))
        freeze = load_freeze(data_dir, index.manifest.freeze_id)
        sid = make_set_id(freeze.freeze_id, name)
        if holdout:
            if comment_ids:
                raise AnnotateError(
                    "Holdout batches take no comment IDs: they follow the split order (FR-12)"
                )
            if next_n is None:
                raise AnnotateError("Give the batch size with --next N")
            require_holdout(sid, "tasks --holdout")
            existing = tasks_mod.load_task_manifest_or_none(data_dir, sid)
            log = holdout_mod.load_log(data_dir, sid)
            manifest, built, batch = tasks_mod.build_holdout_batch(
                freeze,
                index,
                existing,
                next_n,
                set_id=sid,
                rubric=rubric_info(),
                issues=load_issue_list(issues),
                stop_clusters=log.current_stop(),
            )
            paths = tasks_mod.write_holdout_batch(data_dir, manifest, built, batch)
        else:
            if is_holdout(sid):
                raise AnnotateError(
                    f"{sid} is the holdout set: build it with --holdout --next N (FR-12)"
                )
            if next_n is not None:
                raise AnnotateError("--next is for holdout batches (with --holdout)")
            if not comment_ids:
                raise AnnotateError("Name the development representatives")
            if problems := tasks_mod.refusals(index, comment_ids):
                for p in problems:
                    typer.echo(f"Refused {p}", err=True)
                raise typer.Exit(code=REFUSED)
            manifest, built = tasks_mod.build_tasks(
                freeze,
                index,
                comment_ids,
                set_id=sid,
                rubric=rubric_info(),
                issues=load_issue_list(issues),
            )
            paths = tasks_mod.write_tasks(data_dir, manifest, built)
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    logger.info("annotate tasks: set %s, %d tasks", sid, len(built))
    if holdout:
        typer.echo(
            f"Batch {batch.batch}: orders {batch.first_order} to {batch.last_order}, "
            f"{len(built)} clusters; {len(manifest.tasks)} built in all"
        )
    else:
        for t in manifest.tasks:
            typer.echo(
                f"{t.comment_id}: {len(t.segments)} pages, {t.page_chars} characters "
                f"({t.page_chars / tasks_mod.CHARS_PER_PAGE:.1f} page-equivalents)"
            )
    typer.echo(f"Wrote {paths[0]} (committed: IDs, hashes and offsets)")
    typer.echo(f"Wrote {paths[1]} (local only: holds comment text; import into Label Studio)")


@annotate_app.command("config")
def config_command(
    ctx: typer.Context,
    issues: Annotated[
        Path | None,
        typer.Option("--issues", help="Issue list file; without it only pass 3 is written."),
    ] = None,
) -> None:
    """Write the Label Studio labeling configurations (FR-2) to
    data/manifests/annotation/configs/ (commit them). They hold no comment text."""
    settings: Settings = ctx.obj
    out = configs_dir(settings.data_dir)
    out.mkdir(parents=True, exist_ok=True)
    try:
        rubric = rubric_info()
        written = []
        if issues is not None:
            il = load_issue_list(issues)
            path = out / config_mod.pass1_name(il)
            path.write_text(config_mod.pass1_config(il, rubric.version), encoding="utf-8")
            written.append(path)
        path = out / config_mod.PASS3_NAME
        path.write_text(config_mod.pass3_config(rubric.version), encoding="utf-8")
        written.append(path)
    except AnnotateError as err:
        raise _fail(err) from None
    for p in written:
        typer.echo(f"Wrote {p}")


SetArg = Annotated[str, typer.Argument(help="Set ID, e.g. EPA-HQ-OW-2023-0222.v1.task10.")]
SetOption = Annotated[
    str, typer.Option("--set", help="Set ID, e.g. EPA-HQ-OW-2023-0222.v1.task10.")
]


def _annotator(name: str) -> str:
    if not re.match(ls_import.ANNOTATOR_PATTERN, name):
        raise typer.BadParameter("annotator names are lowercase letters, digits and hyphens")
    return name


@annotate_app.command("import")
def import_command(
    ctx: typer.Context,
    export: Annotated[Path, typer.Argument(help="Label Studio JSON export (not JSON-MIN).")],
    set_id: SetOption,
    pass_no: Annotated[int, typer.Option("--pass", min=1, max=3, help="1 or 3.")],
    annotator: Annotated[str, typer.Option(callback=_annotator, help="Annotator name.")],
    replace: Annotated[
        bool, typer.Option(help="Replace this annotator's earlier import (before adjudication).")
    ] = False,
) -> None:
    """Turn a Label Studio export into rubric §6 records (FR-3).

    Every span is checked exactly against the frozen text. On any problem nothing is written.
    Records go to data/annotations/dev/<set-id>/raw/ (local); hashes, counts and timing to
    data/manifests/annotation/<set-id>/annotations.json (commit it).
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    holdout = is_holdout(set_id)
    try:
        manifest = tasks_mod.load_task_manifest(data_dir, set_id)
        if holdout:
            if pass_no != 1:
                raise AnnotateError(
                    "Holdout pass 3 waits for the pool spec (design v1 §5.3.2); only pass 1 "
                    "is imported for the holdout"
                )
            # FR-13: the rubric and issue list are those locked at the first batch.
            tasks_mod.check_lock(
                manifest, rubric_info(), ls_import.issue_list_for(data_dir, manifest)
            )
        if pass_no == 1:
            freeze = load_freeze(data_dir, manifest.freeze_id)
            result = ls_import.import_pass1(
                export,
                manifest,
                freeze,
                ls_import.issue_list_for(data_dir, manifest),
                annotator=annotator,
            )
            files = {
                "occurrences": ls_import.jsonl(list(result.occurrences)),
                "evidence_links": ls_import.jsonl(list(result.evidence_links)),
                "premise_links": ls_import.jsonl(list(result.premise_links)),
            }
            counts = {
                "tasks": len(result.timing),
                "occurrences": len(result.occurrences),
                "claims": sum(o.kind == "claim" for o in result.occurrences),
                "recommendations": sum(o.kind == "recommendation" for o in result.occurrences),
                "evidence_links": len(result.evidence_links),
                "premise_links": len(result.premise_links),
            }
            timing = result.timing
        elif pass_no == 3:
            files, counts, timing = pairs_mod.import_pass3(data_dir, export, manifest, annotator)
        else:
            raise AnnotateError("Pass 2 isn't done in Label Studio: use `annotate groups`")
        paths = ls_import.write_import(
            data_dir,
            set_id,
            annotator=annotator,
            pass_no=pass_no,
            export_path=export,
            files=files,
            counts=counts,
            timing=timing,
            replace=replace,
            locked=pass_no == 1
            and (
                groups_mod.groups_path(data_dir, set_id).exists()
                if holdout
                else adjudication_path(data_dir, set_id).exists()
            ),
        )
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    logger.info("annotate import: set %s, %s pass %d, %s", set_id, annotator, pass_no, counts)
    typer.echo(", ".join(f"{k} {v}" for k, v in counts.items()))
    for p in paths[:-1]:
        typer.echo(f"Wrote {p} (local only)")
    typer.echo(f"Wrote {paths[-1]} (committed: hashes, counts and timing)")


def _pages(
    data_dir: Path, manifest: tasks_mod.TaskManifest
) -> dict[str, dict[tuple[str, int], str]]:
    """Every task's frozen page texts, in memory only."""
    freeze = load_freeze(data_dir, manifest.freeze_id)
    if freeze.manifest_sha256 != manifest.freeze_manifest_sha256:
        raise AnnotateError(f"Freeze {freeze.freeze_id} changed since the set was built")
    return {t.comment_id: tasks_mod.page_texts(freeze, t.comment_id) for t in manifest.tasks}


def _ratio(x: int, n: int) -> str:
    return f"{x}/{n}" + (f" = {x / n:.3f}" if n else "")


@annotate_app.command("agree1")
def agree1_command(
    ctx: typer.Context,
    set_id: SetArg,
    a: Annotated[str, typer.Option("--a", callback=_annotator, help="Annotator A.")],
    b: Annotated[str, typer.Option("--b", callback=_annotator, help="Annotator B.")],
) -> None:
    """Pass 1 agreement and the disagreements to adjudicate (FR-4, FR-5).

    Writes the adjudication file to data/annotations/dev/<set-id>/adjudication.json (local;
    decisions already recorded are kept) and a side-by-side page to data/work/annotation/.
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        refuse_holdout(set_id, "agree1")
        manifest = tasks_mod.load_task_manifest(data_dir, set_id)
        raw_a, raw_b = adj_mod.load_raw(data_dir, set_id, a), adj_mod.load_raw(data_dir, set_id, b)
        pages = _pages(data_dir, manifest)
        result = agreement_mod.pass1_agreement(
            raw_a.occurrences, raw_b.occurrences, pages, annotator_a=a, annotator_b=b
        )
        old = adj_mod.load_adjudication(data_dir, set_id)
        if old is not None and (old.annotator_a, old.annotator_b) != (a, b):
            raise AnnotateError(
                f"The adjudication file is for {old.annotator_a} and {old.annotator_b}"
            )
        items = adj_mod.merge_decisions(adj_mod.disagreement_items(result, raw_a, raw_b), old)
        adj = adj_mod.AdjudicationFile(set_id=set_id, annotator_a=a, annotator_b=b, items=items)
        path = adj_mod.write_adjudication(data_dir, adj)
        page = adj_mod.page_path(data_dir, set_id)
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(adj_mod.render_page(adj, raw_a, raw_b, pages), encoding="utf-8")
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    o = result.overall
    logger.info("annotate agree1: set %s, %d matched, %d items", set_id, o.matched, len(items))
    typer.echo(f"Occurrences: {a} {o.n_a}, {b} {o.n_b}; matched {o.matched}")
    typer.echo(f"Span F1 {_ratio(o.f1.x, o.f1.n)}")
    for k, v in result.per_kind.items():
        typer.echo(f"  {k}: F1 {_ratio(v.f1.x, v.f1.n)}")
    typer.echo(
        f"Only {a}: {len(result.only_a)}; only {b}: {len(result.only_b)}; "
        f"merges: {len(result.merges)}; splits: {len(result.splits)}"
    )
    undecided = sum(not i.decided for i in items)
    typer.echo(f"Adjudication items: {len(items)}; undecided: {undecided}")
    typer.echo(f"Wrote {path} (local only: decisions and reasons)")
    typer.echo(f"Wrote {page} (local only: holds comment text)")


@annotate_app.command("adjudicate")
def adjudicate_command(ctx: typer.Context, set_id: SetArg) -> None:
    """Check the adjudication file and build the adjudicated pass 1 set (FR-5).

    Raw records are never changed. Writes data/annotations/dev/<set-id>/adjudicated/ (local)
    and data/manifests/annotation/<set-id>/adjudication.json (committed: hashes and counts).
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        refuse_holdout(set_id, "adjudicate")
        manifest = tasks_mod.load_task_manifest(data_dir, set_id)
        adj = adj_mod.load_adjudication(data_dir, set_id)
        if adj is None:
            raise AnnotateError(f"No adjudication file for {set_id}: run `annotate agree1`")
        if problems := adj_mod.check_decided(adj, ls_import.issue_list_for(data_dir, manifest)):
            for p in problems:
                typer.echo(p, err=True)
            raise AnnotateError(f"{len(problems)} adjudication items aren't decided correctly")
        before = adj_mod.raw_hashes(data_dir, set_id, [adj.annotator_a, adj.annotator_b])
        result = adj_mod.build_adjudicated(
            adj,
            adj_mod.load_raw(data_dir, set_id, adj.annotator_a),
            adj_mod.load_raw(data_dir, set_id, adj.annotator_b),
        )
        paths = adj_mod.write_adjudicated(data_dir, adj, result, before)
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    logger.info("annotate adjudicate: set %s, %d occurrences", set_id, len(result.occurrences))
    typer.echo(
        f"Adjudicated: {len(result.occurrences)} occurrences, {len(result.evidence_links)} "
        f"evidence links, {len(result.premise_links)} premise links; "
        f"{len(result.indeterminate)} indeterminate items; {result.dropped_links} links dropped"
    )
    for p in paths[:-1]:
        typer.echo(f"Wrote {p} (local only)")
    typer.echo(f"Wrote {paths[-1]} (committed: hashes and counts)")


@annotate_app.command("adopt")
def adopt_command(
    ctx: typer.Context,
    set_id: SetArg,
    annotator: Annotated[
        str | None, typer.Option(help="The annotator (not with --reviewed).")
    ] = None,
    reviewed: Annotated[
        bool, typer.Option(help="Adopt the lead-reviewed drafts (FR-22; ADR 0024).")
    ] = False,
) -> None:
    """Holdout: make the one annotator's pass 1 labels the reference set (FR-14), or, with
    --reviewed, the drafts as the lead reviewed them (FR-22).

    No adjudication between people (design v1 §4 step 6). Rerun after each batch's import.
    Writes data/annotations/holdout/<set-id>/adjudicated/ (local) and
    data/manifests/annotation/<set-id>/adoption.json (committed: hashes and counts).
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        require_holdout(set_id, "adopt")
        manifest = tasks_mod.load_task_manifest(data_dir, set_id)
        task_ids = [t.comment_id for t in manifest.tasks]
        if reviewed == (annotator is not None):
            raise AnnotateError("Give --annotator NAME, or --reviewed, not both")
        if reviewed:
            annotator = "the reviewed drafts"
            paths = review_mod.adopt_reviewed(data_dir, set_id, task_ids)
        else:
            assert annotator is not None
            _annotator(annotator)
            paths = adj_mod.adopt(data_dir, set_id, annotator, task_ids)
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    logger.info("annotate adopt: set %s, %d tasks", set_id, len(manifest.tasks))
    typer.echo(f"Reference set from {annotator}: {len(manifest.tasks)} tasks")
    for p in paths[:-1]:
        typer.echo(f"Wrote {p} (local only)")
    typer.echo(f"Wrote {paths[-1]} (committed: hashes and counts)")


@annotate_app.command("batch-log")
def batch_log_command(
    ctx: typer.Context,
    set_id: SetArg,
    batch: Annotated[int, typer.Option("--batch", min=1, help="Batch number.")],
    hours: Annotated[float, typer.Option("--hours", help="Hours spent on its pass 1.")],
    note: Annotated[
        str | None,
        typer.Option(help="Short note on what the hours cover (committed: no comment text)."),
    ] = None,
) -> None:
    """Holdout: record the hours a batch's pass 1 took (FR-15; design v1 §4).

    For reviewed drafts (FR-23) the hours are the lead's review time, and the log also holds
    the batch's review counts and the review file's hash.

    Hours are as the annotator reports them; Label Studio's time-open total is logged beside
    them as a secondary figure. Re-logging a batch keeps the earlier value in its history.
    Writes data/manifests/annotation/<set-id>/holdout-log.json (committed).
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        require_holdout(set_id, "batch-log")
        manifest = tasks_mod.load_task_manifest(data_dir, set_id)
        names = adj_mod.pass1_annotators(data_dir, set_id)
        if len(names) != 1:
            raise AnnotateError(
                f"The holdout has one annotator; pass 1 imports in {set_id}: "
                + (", ".join(names) or "none")
            )
        entry = ls_import.load_import_manifest(data_dir, set_id).imports[f"{names[0]}.pass1"]
        lead_times = {str(t["comment_id"]): t.get("lead_time") for t in entry.timing}
        kinds: dict[str, tuple[int, int]] = {}
        for o in adj_mod.load_raw(data_dir, set_id, names[0]).occurrences:
            c_, r_ = kinds.get(o.comment_id, (0, 0))
            kinds[o.comment_id] = (c_ + (o.kind == "claim"), r_ + (o.kind == "recommendation"))
        review_counts = None
        if names[0] == review_mod.DRAFT_ANNOTATOR:
            outcome = review_mod.apply_review(data_dir, set_id)
            bc = next(b for b in outcome.batches if b.batch == batch)
            review_counts = holdout_mod.ReviewCounts(
                drafted=bc.drafted,
                agree=bc.agree,
                disagree=bc.disagree,
                not_sure=bc.not_sure,
                unreviewed=bc.unreviewed,
                missed_notes=bc.missed_notes,
                redrafted=bc.superseded,
                review_sha256=review_mod.review_sha256(data_dir, set_id, batch),
            )
        log = holdout_mod.load_log(data_dir, set_id)
        logged = holdout_mod.log_batch(
            log,
            manifest,
            batch,
            hours,
            kinds=kinds,
            lead_times=lead_times,
            review=review_counts,
            note=note,
        )
        path = holdout_mod.write_log(data_dir, log)
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    logger.info("annotate batch-log: set %s, batch %d", set_id, batch)
    typer.echo(
        f"Batch {batch} (orders {logged.first_order} to {logged.last_order}): {hours} hours, "
        f"{logged.page_equivalents} page-equivalents, {logged.claims} claims, "
        f"{logged.recommendations} recommendations"
    )
    if logged.last_order >= holdout_mod.CHECK_ORDER and not log.stops:
        typer.echo(
            f"This batch reaches order {holdout_mod.CHECK_ORDER}: run `annotate timing`, then "
            "pick a stop with `annotate stop` (from time alone)"
        )
    typer.echo(f"Wrote {path} (committed: hours and counts)")


@annotate_app.command("stop")
def stop_command(
    ctx: typer.Context,
    set_id: SetArg,
    at: Annotated[
        str,
        typer.Option(
            "--at", help="floor (30), target (75), ceiling (100), or adopted (with --adr)."
        ),
    ],
    adr: Annotated[
        str | None,
        typer.Option("--adr", help="With --at adopted: the ADR that allows the early stop."),
    ] = None,
) -> None:
    """Holdout: record the stopping point (FR-15; design v1 §4).

    Only after the batch that reaches order 20 is logged; it can be lowered later, never
    raised, and never set below the clusters already built. Pick it from time alone: no model
    output or score.

    `--at adopted --adr NNNN` (FR-26) stops at the end of the adopted reference set, below the
    floor if need be. Batches built past it are marked withdrawn in the task manifest; the
    next import leaves them out, and pass 2 waits until the adoption matches the records.
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    withdrawn: list[int] = []
    try:
        require_holdout(set_id, "stop")
        manifest = tasks_mod.load_task_manifest(data_dir, set_id)
        log = holdout_mod.load_log(data_dir, set_id)
        adopted_order = None
        if at == "adopted":
            adopted_order = _adopted_order(data_dir, set_id)
        record = holdout_mod.record_stop(log, manifest, at, adr=adr, adopted_order=adopted_order)
        if at == "adopted":
            withdrawn = tasks_mod.withdraw_batches_after(
                data_dir, set_id, record.clusters, record.recorded_at
            )
            record.withdrawn_batches = withdrawn
        path = holdout_mod.write_log(data_dir, log)
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    logger.info("annotate stop: set %s, %s, withdrawn %s", set_id, at, withdrawn)
    adr_note = f", ADR {record.adr}" if record.adr else ""
    typer.echo(f"Stop recorded: {record.at} ({record.clusters} clusters{adr_note}). Wrote {path}")
    if withdrawn:
        typer.echo(
            f"Withdrawn batches: {', '.join(map(str, withdrawn))}. Wrote "
            f"{tasks_mod.manifest_path(data_dir, set_id)} (committed). Re-import pass 1 without "
            "them and adopt again before pass 2."
        )


def _adopted_order(data_dir: Path, set_id: str) -> int:
    """FR-26: the last split order the adopted reference set covers. The adoption must exist,
    its review files must be as adopted, and it must end on a batch boundary."""
    sp = adj_mod.adoption_path(data_dir, set_id)
    if not sp.is_file():
        raise AnnotateError("No adopted reference set: run `annotate adopt` first")
    summary = json.loads(sp.read_text(encoding="utf-8"))
    if summary.get("source") == "reviewed" and not review_mod.reviews_current(
        data_dir, set_id, summary
    ):
        raise AnnotateError("The review files changed since adoption: adopt again first")
    full = tasks_mod.load_task_manifest(data_dir, set_id, include_withdrawn=True)
    return holdout_mod.adopted_prefix(full, int(summary["tasks"]))


@annotate_app.command("timing")
def timing_command(ctx: typer.Context, set_id: SetArg) -> None:
    """Holdout: write the timing report (FR-16) to
    data/manifests/annotation/<set-id>/timing.md (commit it): hours, sizes and counts only.
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        require_holdout(set_id, "timing")
        manifest = tasks_mod.load_task_manifest(data_dir, set_id)
        index = SplitIndex.load(split_path(splits_dir(data_dir), manifest.split_id))
        freeze = load_freeze(data_dir, manifest.freeze_id)
        long_pages = index.manifest.params.long_attachment_pages
        marked = tasks_mod.marked_holdout(index)
        estimates = {
            c.representative: holdout_mod.estimated_page_equivalents(
                freeze.manifest_path, c, long_pages
            )
            for c in marked
        }
        built = {t.comment_id for t in manifest.tasks}
        remaining = holdout_mod.remaining_to_stops(
            [c.representative for c in marked], built, estimates, holdout_mod.STOPS
        )
        log = holdout_mod.load_log(data_dir, set_id)
        text = holdout_mod.render_timing(
            log, manifest, remaining, round(sum(estimates[c] for c in built), 3)
        )
        path = holdout_mod.timing_path(data_dir, set_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    t = holdout_mod.totals(log.batches)
    logger.info("annotate timing: set %s", set_id)
    typer.echo(
        f"Logged: {t.hours} hours, {t.page_equivalents} page-equivalents, {t.occurrences} "
        f"occurrences; {t.minutes_per_page} min per page-equivalent, "
        f"{t.minutes_per_occurrence} min per occurrence"
    )
    typer.echo(f"Wrote {path} (committed: hours, sizes and counts)")


@annotate_app.command("groups")
def groups_command(
    ctx: typer.Context,
    set_id: SetArg,
    proposer: Annotated[
        str | None,
        typer.Option(callback=lambda v: v and _annotator(v), help="Proposer (first run)."),
    ] = None,
) -> None:
    """Create or check the pass 2 groups file (FR-6).

    First run: every adjudicated occurrence in its own group, in
    data/manifests/annotation/<set-id>/groups.json (IDs only; commit it). Later runs validate
    the proposer's edits and fill in group IDs. Writes a local page of statements by group.

    Holdout (FR-17): only once pass 1 has reached the recorded stop and the reference set is
    adopted. The groups file, the flags file and the review template stay in the gitignored
    data/annotations/holdout/<set-id>/; their hashes go to the holdout log.
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    holdout = is_holdout(set_id)
    flag_problems: list[str] = []
    try:
        manifest = tasks_mod.load_task_manifest(data_dir, set_id)
        if holdout:
            stop = holdout_mod.load_log(data_dir, set_id).current_stop()
            if stop is None or len(manifest.tasks) < stop:
                raise AnnotateError(
                    f"Pass 2 starts once pass 1 reaches the recorded stop: {len(manifest.tasks)} "
                    f"clusters built, stop {stop if stop is not None else 'not recorded'}"
                )
            if not adj_mod.adoption_current(data_dir, set_id):
                raise AnnotateError(
                    "The reference set isn't adopted from the latest import: run `annotate adopt`"
                )
        occurrences = adj_mod.load_adjudicated_occurrences(data_dir, set_id)
        existing = groups_mod.load_groups(data_dir, set_id)
        if existing is None:
            if not proposer:
                raise AnnotateError("Name the proposer with --proposer on the first run")
            gf = groups_mod.initial_groups(
                set_id, occurrences, groups_mod.occurrences_sha256(data_dir, set_id), proposer
            )
        else:
            gf = groups_mod.checked(data_dir, set_id, occurrences)
            if gf.reviewed_groups_sha256 and not groups_mod.is_reviewed(gf):
                gf = gf.model_copy(update={"reviewer": None, "reviewed_groups_sha256": None})
                typer.echo("The groups changed after review: the sign-off is cleared.")
        path = groups_mod.write_groups(data_dir, gf)
        page = groups_mod.page_path(data_dir, set_id)
        page.parent.mkdir(parents=True, exist_ok=True)
        page.write_text(groups_mod.render_page(gf, occurrences), encoding="utf-8")
        if holdout:
            ff = groups_mod.load_flags(data_dir, set_id) or groups_mod.FlagsFile(set_id=set_id)
            flag_problems = groups_mod.flags_problems(ff, gf, occurrences)
            flags = groups_mod.write_flags(data_dir, ff)
            review = groups_mod.write_review(
                data_dir,
                groups_mod.review_template(gf, groups_mod.load_review(data_dir, set_id)),
            )
            _log_files(data_dir, set_id, [path, flags, review])
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    multi = sum(len(g.members) > 1 for g in gf.groups)
    logger.info("annotate groups: set %s, %d groups", set_id, len(gf.groups))
    typer.echo(
        f"{len(occurrences)} occurrences in {len(gf.groups)} groups ({multi} with two or more); "
        f"reviewed: {'yes' if groups_mod.is_reviewed(gf) else 'no'}"
    )
    if holdout:
        flagged = sum(o.flagged for o in occurrences)
        typer.echo(f"Flagged occurrences: {flagged}; flag problems: {len(flag_problems)}")
        for p in flag_problems:
            typer.echo(f"  {p}")
        typer.echo(f"Wrote {path}, {flags} and {review} (local only; hashes in the holdout log)")
    else:
        typer.echo(f"Wrote {path} (committed: IDs only)")
    typer.echo(f"Wrote {page} (local only: holds statements)")


def _log_files(data_dir: Path, set_id: str, paths: list[Path]) -> None:
    log = holdout_mod.load_log(data_dir, set_id)
    log.files.update({p.name: sha256_file(p) for p in paths})
    holdout_mod.write_log(data_dir, log)


@annotate_app.command("groups-review")
def groups_review_command(
    ctx: typer.Context,
    set_id: SetArg,
    reviewer: Annotated[str, typer.Option(callback=_annotator, help="Reviewer's name.")],
) -> None:
    """Holdout: record the positive review of pass 2 (FR-17; design v1 §4).

    Needs a decision (kept or changed) and a reason for every group with two or more members
    in data/annotations/holdout/<set-id>/groups-review.json, and a flags file in which every
    flagged occurrence is paired or dismissed. The reviewer may be the proposer. Editing the
    groups afterwards voids the review.
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        require_holdout(set_id, "groups-review")
        occurrences = adj_mod.load_adjudicated_occurrences(data_dir, set_id)
        gf = groups_mod.checked(data_dir, set_id, occurrences)
        ff = groups_mod.load_flags(data_dir, set_id)
        rf = groups_mod.load_review(data_dir, set_id)
        if ff is None or rf is None:
            raise AnnotateError("No flags or review file: run `annotate groups` first")
        found = (
            groups_mod.flags_problems(ff, gf, occurrences)
            + groups_mod.flag_decision_problems(ff)
            + groups_mod.review_problems(rf, gf)
        )
        if found:
            raise AnnotateError("Review refused:\n  " + "\n  ".join(found))
        gf = gf.model_copy(
            update={
                "reviewer": reviewer,
                "reviewed_groups_sha256": groups_mod.groups_hash(gf.groups),
            }
        )
        path = groups_mod.write_groups(data_dir, gf)
        flags, review = (
            groups_mod.flags_path(data_dir, set_id),
            groups_mod.review_path(data_dir, set_id),
        )
        _log_files(data_dir, set_id, [path, flags, review])
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    changed = sum(e.decision == "changed" for e in rf.entries)
    logger.info("annotate groups-review: set %s, %d entries", set_id, len(rf.entries))
    typer.echo(
        f"Reviewed by {reviewer}: {len(rf.entries)} groups with two or more members "
        f"({changed} changed); {len(ff.pairs)} flagged pairs, {len(ff.dismissed)} dismissed"
    )


@annotate_app.command("groups-signoff")
def groups_signoff_command(
    ctx: typer.Context,
    set_id: SetArg,
    reviewer: Annotated[str, typer.Option(callback=_annotator, help="Reviewer's name.")],
) -> None:
    """Record the reviewer's sign-off on the groups file (FR-6). The reviewer isn't the
    proposer. Editing the groups afterwards voids the sign-off."""
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        refuse_holdout(set_id, "groups-signoff")
        occurrences = adj_mod.load_adjudicated_occurrences(data_dir, set_id)
        gf = groups_mod.checked(data_dir, set_id, occurrences)
        if reviewer == gf.proposer:
            raise AnnotateError("The reviewer must not be the proposer (rubric §1)")
        gf = gf.model_copy(
            update={
                "reviewer": reviewer,
                "reviewed_groups_sha256": groups_mod.groups_hash(gf.groups),
            }
        )
        path = groups_mod.write_groups(data_dir, gf)
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    typer.echo(f"Signed off by {reviewer}: {len(gf.groups)} groups. Wrote {path}")


@annotate_app.command("pairs")
def pairs_command(
    ctx: typer.Context,
    set_id: SetArg,
    seed: Annotated[int, typer.Option(help="Seed for the cross-issue sample and the order.")],
    cross_issue: Annotated[
        int, typer.Option(min=0, help="Random same-kind cross-issue pairs to add.")
    ] = pairs_mod.DEFAULT_CROSS_ISSUE,
    cross_issue_recommendations: Annotated[
        bool,
        typer.Option(
            help="Pair every recommendation group across issues (FR-7 amendment, 2026-12-04)."
        ),
    ] = True,
    max_pairs: Annotated[
        int | None,
        typer.Option(
            min=1,
            help="Cap: if the full pairing is larger, drop same-comment pairs and draw a "
            "stratified sample of this size (FR-7 amendment, 2026-12-08).",
        ),
    ] = None,
) -> None:
    """Build pass 3 pair-label tasks from the reviewed groups (FR-7).

    Writes the pairs file (IDs, sources, order, hashes; commit it) and the Label Studio task
    file with the groups' statements and spans (local only).
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        refuse_holdout(set_id, "pairs")
        manifest = tasks_mod.load_task_manifest(data_dir, set_id)
        occurrences = adj_mod.load_adjudicated_occurrences(data_dir, set_id)
        gf = groups_mod.checked(data_dir, set_id, occurrences)
        pf = pairs_mod.build_pairs(
            gf,
            seed=seed,
            cross_issue=cross_issue,
            cross_issue_recommendations=cross_issue_recommendations,
            max_pairs=max_pairs,
            comments=pairs_mod.group_comments(gf, occurrences),
        )
        pf, tasks = pairs_mod.pass3_tasks(pf, gf, occurrences, _pages(data_dir, manifest))
        paths = pairs_mod.write_pairs(data_dir, pf, tasks)
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    within = sum(p.pair_source == "within_issue" for p in pf.pairs)
    recs = sum(p.pair_source == "cross_issue_recommendation" for p in pf.pairs)
    sampled = len(pf.pairs) - within - recs
    logger.info("annotate pairs: set %s, %d pairs", set_id, len(pf.pairs))
    typer.echo(
        f"{len(pf.pairs)} pairs: {within} within issue, {recs} recommendation pairs across "
        f"issues, {sampled} sampled cross-issue (of {pf.cross_issue_available} available); "
        f"seed {seed}"
    )
    if pf.max_pairs is not None:
        typer.echo(
            f"Capped at {pf.max_pairs}: {pf.same_comment_dropped} same-comment pairs dropped; "
            + "; ".join(f"{k} {v.drawn} of {v.pool}" for k, v in pf.strata.items())
        )
    typer.echo(f"Wrote {paths[0]} (committed: IDs, order and hashes)")
    typer.echo(f"Wrote {paths[1]} (local only: holds statements; import into Label Studio)")


def _load_pair_labels(data_dir: Path, set_id: str, who: str) -> list[PairLabelRecord] | None:
    path = ls_import.raw_path(data_dir, set_id, who, 3, "pair_labels")
    if not path.is_file():
        return None
    return [PairLabelRecord.model_validate_json(x) for x in path.read_text().splitlines() if x]


@annotate_app.command("agreement")
def agreement_command(
    ctx: typer.Context,
    set_id: SetArg,
    a: Annotated[
        str | None, typer.Option("--a", callback=lambda v: v and _annotator(v), help="Annotator A.")
    ] = None,
    b: Annotated[
        str | None, typer.Option("--b", callback=lambda v: v and _annotator(v), help="Annotator B.")
    ] = None,
) -> None:
    """Write the agreement report (FR-8 to FR-10) to
    data/manifests/annotation/<set-id>/agreement.md (commit it): IDs and numbers only.

    Covers whatever exists: pass 1 agreement, adjudication, groups, pass 3 agreement, timing.
    Annotators default to those of the adjudication file, else the two pass 1 importers.
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        refuse_holdout(set_id, "agreement")
        manifest = tasks_mod.load_task_manifest(data_dir, set_id)
        imports = ls_import.load_import_manifest(data_dir, set_id)
        if a is None or b is None:
            adj = adj_mod.load_adjudication(data_dir, set_id)
            if adj is not None:
                a, b = adj.annotator_a, adj.annotator_b
            else:
                names = sorted(e.annotator for e in imports.imports.values() if e.pass_no == 1)
                if len(names) != 2:
                    raise AnnotateError("Name the two annotators with --a and --b")
                a, b = names
        summary = report_mod.ReportSummary(
            info=report_mod.SetInfo(
                set_id=set_id,
                split_id=manifest.split_id,
                freeze_id=manifest.freeze_id,
                rubric_version=manifest.rubric_version,
                rubric_sha256=manifest.rubric_sha256,
                issue_list_version=manifest.issue_list_version,
                issue_list_sha256=manifest.issue_list_sha256,
                tool_version=manifest.tool_version,
                comments=[t.comment_id for t in manifest.tasks],
            ),
            timings=timing_mod.timings(imports),
        )
        if f"{a}.pass1" in imports.imports and f"{b}.pass1" in imports.imports:
            summary.pass1 = agreement_mod.pass1_agreement(
                adj_mod.load_raw(data_dir, set_id, a).occurrences,
                adj_mod.load_raw(data_dir, set_id, b).occurrences,
                _pages(data_dir, manifest),
                annotator_a=a,
                annotator_b=b,
            )
        sp = adj_mod.summary_path(data_dir, set_id)
        if sp.is_file():
            summary.adjudication = report_mod.AdjudicationSummary.model_validate_json(
                sp.read_text(encoding="utf-8")
            )
        gf = groups_mod.load_groups(data_dir, set_id)
        if gf is not None and groups_mod.is_reviewed(gf):
            summary.groups = len(gf.groups)
        la, lb = _load_pair_labels(data_dir, set_id, a), _load_pair_labels(data_dir, set_id, b)
        if la is not None and lb is not None:
            summary.pass3 = agreement_mod.pass3_agreement(la, lb, annotator_a=a, annotator_b=b)
        path = manifests_dir(data_dir, set_id) / "agreement.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(report_mod.render(summary), encoding="utf-8")
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    logger.info("annotate agreement: set %s", set_id)
    if summary.pass1 is not None:
        f1 = summary.pass1.overall.f1
        typer.echo(f"Pass 1 span F1 {_ratio(f1.x, f1.n)} ({agreement_mod.f1_status(f1)})")
    if summary.pass3 is not None:
        k = summary.pass3.six
        typer.echo(
            f"Pass 3 kappa {k.kappa if k.kappa is None else round(k.kappa, 3)} on {k.n} pairs "
            f"({agreement_mod.kappa_status(k)})"
        )
    typer.echo(f"Wrote {path} (committed: IDs and numbers only)")


@annotate_app.command("adjudicate3")
def adjudicate3_command(
    ctx: typer.Context,
    set_id: SetArg,
    annotator_a: Annotated[str, typer.Option("--a", help="First pass 3 annotator.")],
    annotator_b: Annotated[str, typer.Option("--b", help="Second pass 3 annotator.")],
    decisions: Annotated[Path, typer.Option("--decisions", help="Decisions JSON (gitignored).")],
) -> None:
    """Merge two dev pass 3 label sets into one target, deciding every disagreement.

    Writes the adjudicated labels and records to data/annotations/dev/<set-id>/ (local) and
    a summary with counts and hashes to data/manifests/annotation/<set-id>/ (committed).
    """
    from evidence_mapper.annotate import pass3_adjudicate as p3

    settings: Settings = ctx.obj
    try:
        summary = p3.adjudicate(settings.data_dir, set_id, annotator_a, annotator_b, decisions)
    except (AnnotateError, SplitInputError, ValueError) as err:
        raise _fail(err) from None
    typer.echo(
        f"Adjudicated pass 3: {summary['pairs']} pairs, {summary['disagreements']} decided "
        f"({summary['label_disagreements']} on the label). Summary: {summary['manifest_path']}"
    )


# Reviewed-draft holdout (FR-19 to FR-24; ADR 0024)


@annotate_app.command("draft")
def draft_command(
    ctx: typer.Context,
    set_id: SetArg,
    labels: Annotated[
        Path | None, typer.Option(help="Labels file (default: the set's drafts/labels.json).")
    ] = None,
) -> None:
    """Holdout: turn Claude Code's labels file into a Label Studio-format draft (FR-19).

    Each span is located by its exact quote (or given offsets); a quote that isn't found, or
    repeats without `nth`, is refused. Every built task must be in the labels file. Then run
    `annotate import <draft> --set <set-id> --pass 1 --annotator claude-draft --replace`.
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        require_holdout(set_id, "draft")
        lf = review_mod.load_labels(labels or review_mod.labels_path(data_dir, set_id))
        if lf.set_id != set_id:
            raise AnnotateError(f"The labels file is for {lf.set_id}, not {set_id}")
        tasks = review_mod.build_draft(data_dir, lf)
        path = review_mod.write_draft(data_dir, set_id, tasks)
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    regions = sum(len(t["annotations"][0]["result"]) for t in tasks)
    logger.info("annotate draft: set %s, %d tasks", set_id, len(tasks))
    typer.echo(f"Draft: {len(tasks)} tasks, {regions} results")
    typer.echo(f"Wrote {path} (local only)")


@annotate_app.command("retire-import")
def retire_import_command(
    ctx: typer.Context,
    set_id: SetArg,
    annotator: Annotated[str, typer.Option(callback=_annotator, help="Whose import.")],
    reason: Annotated[str, typer.Option(help="Why (committed: no comment text).")],
) -> None:
    """Holdout: take an annotator's pass 1 import out of use (FR-19). Its raw records are
    removed; its hashes and counts stay in the committed annotations.json under `retired`."""
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        require_holdout(set_id, "retire-import")
        path = ls_import.retire_import(
            data_dir,
            set_id,
            annotator,
            reason,
            locked=groups_mod.groups_path(data_dir, set_id).exists(),
            now=review_mod._now(),
        )
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    logger.info("annotate retire-import: set %s, %s", set_id, annotator)
    typer.echo(f"Retired the pass 1 import from {annotator}")
    typer.echo(f"Wrote {path} (committed: hashes and counts)")


@annotate_app.command("review")
def review_command(
    ctx: typer.Context,
    set_id: SetArg,
    batch: Annotated[int | None, typer.Option(min=1, help="Review this batch's pass 1.")] = None,
    groups: Annotated[bool, typer.Option(help="Review the pass 2 groups.")] = False,
    port: Annotated[int, typer.Option(help="Local port (0: any free port).")] = 0,
    browser: Annotated[bool, typer.Option(help="Open the page in a browser.")] = True,
) -> None:
    """Holdout: the lead's review page (FR-20, FR-24). Runs on this machine only; every click
    is saved. Stop it with Ctrl+C, and restart it after a redraft."""
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        require_holdout(set_id, "review")
        if (batch is None) == (not groups):
            raise AnnotateError("Give --batch N, or --groups")
        server = (
            review_mod.groups_server(data_dir, set_id, port)
            if groups
            else review_mod.batch_server(data_dir, set_id, int(batch or 0), port)
        )
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    logger.info("annotate review: set %s, %s", set_id, "groups" if groups else f"batch {batch}")
    typer.echo("Review page (this machine only). Open this link if no browser opens:")
    typer.echo(server.url)
    typer.echo("Every click is saved. Press Ctrl+C here when you're done.")
    if browser:
        import webbrowser

        webbrowser.open(server.url)
    try:
        server.httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.httpd.server_close()
    typer.echo("Review page stopped.")


@annotate_app.command("review-apply")
def review_apply_command(ctx: typer.Context, set_id: SetArg) -> None:
    """Holdout: build the reviewed set and the redraft list from the lead's answers (FR-21).

    Agree: kept. Not sure: kept, marked uncertain, with the note. Disagree: dropped (with a
    note, listed for redrafting). Missed notes and pass 2 changes are listed too. Draft
    records are never changed."""
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        require_holdout(set_id, "review-apply")
        outcome = review_mod.apply_review(data_dir, set_id)
        paths = review_mod.write_reviewed(data_dir, set_id, outcome)
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    logger.info("annotate review-apply: set %s", set_id)
    for b in outcome.batches:
        typer.echo(
            f"Batch {b.batch}: {b.drafted} drafted, {b.agree} agree, {b.disagree} disagree, "
            f"{b.not_sure} not sure, {b.unreviewed} unreviewed; {b.missed_notes} missed notes"
        )
    typer.echo(f"Redraft list: {len(outcome.redraft)} entries")
    for p in paths:
        typer.echo(f"Wrote {p} (local only)")


def _register_pass3() -> None:
    """Spec 008: holdout pass 3 commands, in their own module."""
    from evidence_mapper.annotate import pass3_cli

    pass3_cli.register(annotate_app)


_register_pass3()
