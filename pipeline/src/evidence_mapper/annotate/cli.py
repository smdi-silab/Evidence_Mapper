"""`evidence-mapper annotate …` (spec 006). Offline; file exchange with Label Studio only.

Output to the terminal and to logs holds IDs, counts and paths only (SP-01).
"""

import logging
from pathlib import Path
from typing import Annotated

import typer

from evidence_mapper.annotate import config as config_mod
from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.annotate.inputs import (
    AnnotateError,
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
