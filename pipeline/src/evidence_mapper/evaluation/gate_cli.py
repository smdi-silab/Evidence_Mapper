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


# Scorecard and report (FR-9, FR-10, FR-12 to FR-16)

REPORT = "docs/gate-report.md"


@gate_app.command("score")
def score_command(
    ctx: typer.Context,
    split_id: SplitArg,
    false_merges_mislead: Annotated[
        bool,
        typer.Option(
            "--false-merges-mislead/--false-merges-ok",
            help="Design §8.3: the review of C's false merges (required).",
        ),
    ],
    false_merges_reason: Annotated[
        str, typer.Option("--false-merges-reason", help="One line, IDs only, for the report.")
    ],
    draft: Annotated[
        bool, typer.Option("--draft", help="Write to data/work/gate/ instead of committing.")
    ] = False,
) -> None:
    """Score every step 7 entry and write the scorecard (counts and IDs only; commit it).
    Needs the embed extra (Q and P2 call units are rebuilt). No model calls."""
    from evidence_mapper.evaluation import gate_report as gr
    from evidence_mapper.evaluation.judgments import JudgeError
    from evidence_mapper.runs.cli import _embedder

    inp = load_inputs(ctx.obj, split_id)
    try:
        card, detail = gr.score(
            inp,
            _embedder(ctx.obj),
            misleading_false_merges=false_merges_mislead,
            false_merges_reason=false_merges_reason,
            provisional=draft,
        )
        path = gr.write(ctx.obj.data_dir, card, detail, draft)
    except (gi.GateInputError, JudgeError) as err:
        raise _fail(err, REFUSED) from None
    typer.echo(f"scorecard: {len(card['metrics'])} metrics; wrote {path}")


@gate_app.command("report")
def report_command(
    ctx: typer.Context,
    split_id: SplitArg,
    draft: Annotated[bool, typer.Option("--draft", help="Use the draft scorecard.")] = False,
    check: Annotated[
        bool,
        typer.Option("--check", help="Change nothing; fail if tables are stale or text leaks."),
    ] = False,
) -> None:
    """Regenerate the tables between the gate markers in docs/gate-report.md, then check that
    no committed gate file shares 30 characters with holdout text, outputs or labels (AC-9)."""
    import json

    from evidence_mapper.evaluation import gate_report as gr

    data_dir = ctx.obj.data_dir
    card_path = (
        gr.work_dir(data_dir) / "scorecard.draft.json"
        if draft
        else gr.gate_dir(data_dir) / gr.SCORECARD
    )
    report_path = REPO_ROOT / REPORT
    if not card_path.is_file() or not report_path.is_file():
        raise _fail(f"needs {card_path} and {report_path}", REFUSED)
    card = json.loads(card_path.read_text("utf-8"))
    old = report_path.read_text("utf-8")
    try:
        new = gr.render_blocks(old, card)
    except gi.GateInputError as err:
        raise _fail(err, REFUSED) from None
    if check and new != old:
        raise _fail("report tables are stale: run gate report", 1)
    if not check:
        report_path.write_text(new, "utf-8")
    inp = load_inputs(ctx.obj, split_id)
    sh = gr.shingles(gr.corpus(inp))
    committed = [report_path, card_path, *sorted(gr.gate_dir(data_dir).glob("*.json"))]
    bad = {str(p): len(gr.leaks(p.read_text("utf-8"), sh)) for p in dict.fromkeys(committed)}
    bad = {p: n for p, n in bad.items() if n}
    if bad:
        raise _fail(f"leak check failed (30-character matches): {bad}", 1)
    typer.echo(f"report {'checked' if check else 'written'}: {report_path}; leak check passed")
