"""`evidence-mapper annotate …` (spec 006). Offline; file exchange with Label Studio only.

Output to the terminal and to logs holds IDs, counts and paths only (SP-01).
"""

import logging
import re
from pathlib import Path
from typing import Annotated

import typer

from evidence_mapper.annotate import config as config_mod
from evidence_mapper.annotate import ls_import
from evidence_mapper.annotate import pairs as pairs_mod
from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.annotate.inputs import (
    AnnotateError,
    adjudication_path,
    configs_dir,
    load_issue_list,
    rubric_info,
)
from evidence_mapper.annotate.inputs import (
    set_id as make_set_id,
)
from evidence_mapper.config import Settings
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import SplitInputError, load_freeze, splits_dir

logger = logging.getLogger(__name__)

annotate_app = typer.Typer(
    help="Annotation in Label Studio and agreement measurement (spec 006). Dev comments only.",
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
    comment_ids: Annotated[list[str], typer.Argument(help="Development representatives.")],
    name: Annotated[str, typer.Option("--set", help="Set name, e.g. task10.")],
    issues: IssuesOption,
) -> None:
    """Build pass 1 Label Studio tasks for development representatives (FR-1).

    Writes the task file (comment text) to data/work/annotation/<set-id>/ and the task manifest
    (IDs, hashes, offsets) to data/manifests/annotation/<set-id>/tasks.json (commit it).
    Refuses holdout comments, non-representatives and unknown IDs, writing nothing.
    """
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        index = SplitIndex.load(split_path(splits_dir(data_dir), split_id))
        if problems := tasks_mod.refusals(index, comment_ids):
            for p in problems:
                typer.echo(f"Refused {p}", err=True)
            raise typer.Exit(code=REFUSED)
        freeze = load_freeze(data_dir, index.manifest.freeze_id)
        sid = make_set_id(freeze.freeze_id, name)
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
    try:
        manifest = tasks_mod.load_task_manifest(data_dir, set_id)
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
            locked=adjudication_path(data_dir, set_id).exists() and pass_no == 1,
        )
    except (AnnotateError, SplitInputError) as err:
        raise _fail(err) from None
    logger.info("annotate import: set %s, %s pass %d, %s", set_id, annotator, pass_no, counts)
    typer.echo(", ".join(f"{k} {v}" for k, v in counts.items()))
    for p in paths[:-1]:
        typer.echo(f"Wrote {p} (local only)")
    typer.echo(f"Wrote {paths[-1]} (committed: hashes, counts and timing)")
