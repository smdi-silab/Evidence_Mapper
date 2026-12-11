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


# Reviewer judgments (FR-11; ADR 0027)


@gate_app.command("judge-tasks")
def judge_tasks_command(
    ctx: typer.Context,
    split_id: SplitArg,
    seed: Annotated[int, typer.Option("--seed", help="Recorded seed for sample and order.")],
) -> None:
    """Blind judgment tasks for the judging agent (semantic check and attribution, C run 1),
    in the gitignored data/work/gate/judge/. Writes data/manifests/gate/judge.json (commit it)."""
    from evidence_mapper.evaluation import judgments as jm

    inp = load_inputs(ctx.obj, split_id)
    try:
        path, rec = jm.write_tasks(inp, seed)
    except jm.JudgeError as err:
        raise _fail(err, REFUSED) from None
    typer.echo(
        f"tasks: {rec.semantic_tasks} semantic, {rec.attribution_tasks} attribution "
        f"({rec.fuzzy_predictions} fuzzy and {rec.rejected_quotes} rejected quotes get no task); "
        f"wrote {path}; record {jm.record_path(inp.data_dir)} (commit it)"
    )


@gate_app.command("judge-import")
def judge_import_command(
    ctx: typer.Context,
    judgments: Annotated[str, typer.Option("--judgments", help="The agent's JSON file.")],
) -> None:
    """Validate and store the judging agent's file; refuses missing, unknown or repeated tasks."""
    from pathlib import Path

    from evidence_mapper.evaluation import judgments as jm

    try:
        rec = jm.import_judgments(ctx.obj.data_dir, Path(judgments))
    except jm.JudgeError as err:
        raise _fail(err, REFUSED) from None
    no = rec.judgments.get("semantic_no", 0) + rec.judgments.get("attribution_no", 0)
    typer.echo(f"imported; {no} “no” judgments to review; sha256 {rec.judgments_sha256}")


@gate_app.command("review")
def review_command(
    ctx: typer.Context,
    port: Annotated[int, typer.Option(help="Local port (0: any free port).")] = 0,
    no_browser: Annotated[bool, typer.Option("--no-browser")] = False,
) -> None:
    """The lead's page for the judge's “no” answers (ADR 0027). Local only; every click saved."""
    from evidence_mapper.annotate.inputs import AnnotateError
    from evidence_mapper.evaluation import judgments as jm

    try:
        server = jm.server(ctx.obj.data_dir, port)
    except AnnotateError as err:
        raise _fail(err, REFUSED) from None
    typer.echo("Review page (this machine only). Open this link if no browser opens:")
    typer.echo(server.url)
    typer.echo("Every click is saved. Press Ctrl+C here when you're done.")
    if not no_browser:
        import webbrowser

        webbrowser.open(server.url)
    try:
        server.httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.httpd.server_close()
    typer.echo("Review page stopped.")


@gate_app.command("judge-adopt")
def judge_adopt_command(ctx: typer.Context) -> None:
    """Adopt the reviewed judgments; refuses while a “no” is unreviewed."""
    from evidence_mapper.evaluation import judgments as jm

    try:
        rec = jm.adopt(ctx.obj.data_dir)
    except jm.JudgeError as err:
        raise _fail(err, REFUSED) from None
    typer.echo(
        f"adopted; review {rec.review}; record {jm.record_path(ctx.obj.data_dir)} (commit it)"
    )


@gate_app.command("review-log")
def review_log_command(
    ctx: typer.Context,
    hours: Annotated[float, typer.Option("--hours", help="The lead's review time.")],
) -> None:
    """Record the lead's review time for the judgments."""
    from evidence_mapper.evaluation import judgments as jm

    try:
        jm.log_hours(ctx.obj.data_dir, hours)
    except jm.JudgeError as err:
        raise _fail(err, REFUSED) from None
    typer.echo(f"logged {hours} h in {jm.record_path(ctx.obj.data_dir)} (commit it)")
