"""Holdout pass 3 commands (spec 008 FR-3 to FR-8; ADR 0026). Registered on `annotate`.

- `annotate pool <split-id> --seed N`: map every step 7 variant to the adopted reference and
  build the stratified pool (T6). Shows only the total number of pairs: per-stratum sizes
  would hint at what the models predicted (plan 008 §6).
- `annotate pass3-tasks <split-id> --seed N`: blind task slices for both readings (T8).
- `annotate pass3-import <set-id> --labels F... --annotator A`: the agents' labels (T9).
- `annotate review-pairs <set-id>`: the lead's review page for positive labels (T10).
- `annotate pass3-log <set-id> --hours H`: the lead's review time (T10).
- `annotate pass3-adopt <set-id>`: the pass 3 reference (T10).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from evidence_mapper.annotate import adjudicate as adj_mod
from evidence_mapper.annotate import groups as groups_mod
from evidence_mapper.annotate import pass3_holdout as p3
from evidence_mapper.annotate import pool as pool_mod
from evidence_mapper.annotate.inputs import AnnotateError, is_holdout, rubric_info
from evidence_mapper.config import REPO_ROOT, Settings
from evidence_mapper.evaluation.extraction import ScoredItem
from evidence_mapper.runs import chain, holdout_cli
from evidence_mapper.runs import holdout as h
from evidence_mapper.runs.design import DesignRefusal
from evidence_mapper.split.text import sha256_file

INSTRUCTIONS_PATH = REPO_ROOT / p3.INSTRUCTIONS

REFUSED = 2
# Every step 7 variant the pool draws on (spec 008 FR-2, Open questions 2 and 3).
REQUIRED_VARIANTS = ("C", "C-run2", "C-run3", "A", "B-W", "ablation-1")
ABLATION_4_PREFIX = "ablation-4:"
ABLATION_4_RUNS = 2

SplitArg = Annotated[str, typer.Argument(help="Split ID, e.g. EPA-HQ-OW-2023-0222.v1.split1.")]


def _fail(err: Exception | str, code: int = 1) -> typer.Exit:
    typer.echo(str(err), err=True)
    return typer.Exit(code=code)


def variant_inputs(
    data_dir: Path, summary: holdout_cli.Step7Summary
) -> list[pool_mod.VariantInput]:
    """Every recorded variant's chain output, checked against its recorded hash."""
    missing = [v for v in REQUIRED_VARIANTS if v not in summary.entries]
    n4 = sum(1 for v in summary.entries if v.startswith(ABLATION_4_PREFIX))
    if missing or n4 < ABLATION_4_RUNS:
        raise AnnotateError(
            "Step 7 isn't finished; the pool is built once, from every variant. Missing: "
            + ", ".join(missing + ([f"{ABLATION_4_RUNS - n4} ablation-4 run(s)"] if n4 < 2 else []))
        )
    out = []
    for name, e in sorted(summary.entries.items()):
        if name in ("B-P1", "C-P2"):  # classify the pool itself; never pool sources
            continue
        if not e.complete:
            raise AnnotateError(f"{name} is recorded as incomplete; the lead decides what next")
        path = chain.run_work_dir(data_dir, e.chain_run) / chain.CHAIN_FILE
        if sha256_file(path) != e.chain_sha256:
            raise AnnotateError(f"{name}: its chain output differs from the recorded hash")
        c = chain.load_chain(data_dir, e.chain_run)
        out.append(
            pool_mod.VariantInput(
                variant=name,
                occurrences=[ScoredItem(**o.model_dump()) for o in c.occurrences],
                propositions=c.propositions,
                ranks=c.ranks,
                k=c.k,
                labels=c.labels,
            )
        )
    return out


def register(app: typer.Typer) -> None:
    @app.command("pool")
    def pool_command(
        ctx: typer.Context,
        split_id: SplitArg,
        seed: Annotated[int, typer.Option("--seed", help="Recorded seed for every draw.")],
    ) -> None:
        """Holdout: build the stratified pass 3 pool from step 7 (spec 008 FR-3, FR-4) and
        write data/manifests/annotation/<holdout>/pool.json (commit it). No model calls."""
        settings: Settings = ctx.obj
        data_dir = settings.data_dir
        try:
            hc = h.prepare(data_dir, REPO_ROOT, split_id)
            set_id = hc.selection.set_id
            summary = holdout_cli.load_summary(data_dir, hc)
            inputs = variant_inputs(data_dir, summary)
            occurrences = adj_mod.load_adjudicated_occurrences(data_dir, set_id)
            gf = groups_mod.load_groups(data_dir, set_id)
            if gf is None or not groups_mod.is_reviewed(gf):
                raise AnnotateError("No reviewed pass 2 groups for the holdout")
            gold = pool_mod.Gold.build(gf.groups, occurrences)
            pages = hc.pages
            comment_ids = list(hc.selection.comment_ids)
            mapped = {v.variant: pool_mod.map_variant(v, gold, pages, comment_ids) for v in inputs}
            flags = groups_mod.load_flags(data_dir, set_id)
            flagged = [pool_mod.gpair(f.a, f.b) for f in (flags.pairs if flags else [])]
            pf = pool_mod.build_pool(
                gold,
                mapped,
                set_id=set_id,
                seed=seed,
                n_comments=len(comment_ids),
                groups_sha256=sha256_file(groups_mod.groups_path(data_dir, set_id)),
                step7_sha256=sha256_file(holdout_cli.summary_path(data_dir)),
                flagged=flagged,
            )
            path = pool_mod.write_pool(data_dir, pf)
        except (AnnotateError, DesignRefusal) as err:
            raise _fail(err, REFUSED) from None
        typer.echo(
            f"pool: {len(pf.pairs)} pairs over {len(gold.groups)} groups, seed {seed}. "
            f"Wrote {path} (commit it). Per-stratum sizes stay out of messages to the lead "
            "until the review is done (plan 008 §6)."
        )

    @app.command("pass3-tasks")
    def pass3_tasks_command(
        ctx: typer.Context,
        split_id: SplitArg,
        seed: Annotated[int, typer.Option("--seed", help="Recorded seed for order and IDs.")],
    ) -> None:
        """Holdout: blind pass 3 tasks for the labeling agents (spec 008 FR-5, AC-6): every
        pool pair (first reading) and 50 seeded pairs (second reading), in slices, in the
        gitignored work dir. Writes the committed pass3.json (seeds and hashes)."""
        settings: Settings = ctx.obj
        data_dir = settings.data_dir
        try:
            hc = h.prepare(data_dir, REPO_ROOT, split_id)
            set_id = hc.selection.set_id
            pf = pool_mod.load_pool(data_dir, set_id)
            if p3.load_record(data_dir, set_id) is not None:
                raise AnnotateError("Pass 3 tasks exist already (pass3.json)")
            gf = groups_mod.load_groups(data_dir, set_id)
            if gf is None:
                raise AnnotateError("No pass 2 groups for the holdout")
            groups = {g.group_id or "": g for g in gf.groups}
            occ = {
                o.occurrence_id: o for o in adj_mod.load_adjudicated_occurrences(data_dir, set_id)
            }
            pages = hc.pages
            rec = p3.Pass3Record(
                set_id=set_id,
                pool_sha256=sha256_file(pool_mod.pool_path(data_dir, set_id)),
                instructions_sha256=sha256_file(INSTRUCTIONS_PATH),
            )
            first_seed = f"{seed}:first"
            tasks, keymap = p3.build_tasks(pf.pairs, groups, occ, pages, first_seed)
            rec.tasks["first"] = p3.write_tasks(
                data_dir, set_id, "first", tasks, keymap, first_seed
            )
            second_seed = f"{seed}:second-order"
            sample = p3.second_sample(pf, seed)
            tasks2, keymap2 = p3.build_tasks(sample, groups, occ, pages, second_seed)
            rec.tasks["second"] = p3.write_tasks(
                data_dir, set_id, "second", tasks2, keymap2, second_seed
            )
            path = p3.save_record(data_dir, rec)
        except (AnnotateError, DesignRefusal) as err:
            raise _fail(err, REFUSED) from None
        for reading, tr in rec.tasks.items():
            typer.echo(
                f"{reading}: {tr.tasks} tasks in {len(tr.slices)} slices under "
                f"{p3.tasks_dir(data_dir, set_id, reading)} (local only)"
            )
        typer.echo(f"Wrote {path} (commit it)")

    @app.command("pass3-import")
    def pass3_import_command(
        ctx: typer.Context,
        set_id: Annotated[str, typer.Argument(help="The holdout set ID.")],
        labels: Annotated[list[Path], typer.Option("--labels", help="An agent's labels file.")],
        annotator: Annotated[
            str, typer.Option("--annotator", help="claude-draft or claude-draft-2.")
        ],
    ) -> None:
        """Holdout: import the labeling agents' pass 3 labels (spec 008 FR-6, AC-7). Every task
        of the reading once, every label valid; otherwise nothing is written."""
        settings: Settings = ctx.obj
        data_dir = settings.data_dir
        try:
            if not is_holdout(set_id):
                raise AnnotateError(f"{set_id} isn't the holdout set")
            if annotator not in p3.READINGS:
                raise AnnotateError(f"--annotator is one of {', '.join(p3.READINGS)}")
            reading = p3.READINGS[annotator]
            rec = p3.load_record(data_dir, set_id)
            if rec is None:
                raise AnnotateError("No pass 3 tasks: run `annotate pass3-tasks` first")
            if sha256_file(INSTRUCTIONS_PATH) != rec.instructions_sha256:
                raise AnnotateError(f"{p3.INSTRUCTIONS} changed since the tasks were built")
            pf = pool_mod.load_pool(data_dir, set_id)
            keymap = p3.load_keymap(data_dir, set_id, reading)
            rubric = rubric_info()
            records = p3.parse_labels(labels, keymap, pf, annotator, rubric)
            path, raw_sha = p3.write_labels(data_dir, set_id, annotator, records)
            rec.imports[annotator] = p3.ImportRecord(
                annotator=annotator,
                reading=reading,
                labels=len(records),
                labels_sha256=[sha256_file(f) for f in labels],
                raw_sha256=raw_sha,
                instructions_sha256=rec.instructions_sha256,
                rubric_version=rubric.version,
                rubric_sha256=rubric.sha256,
            )
            rp = p3.save_record(data_dir, rec)
        except AnnotateError as err:
            raise _fail(err, REFUSED) from None
        typer.echo(f"{annotator}: {len(records)} labels imported to {path} (local only)")
        typer.echo(f"Wrote {rp} (commit it)")

    @app.command("review-pairs")
    def review_pairs_command(
        ctx: typer.Context,
        set_id: Annotated[str, typer.Argument(help="The holdout set ID.")],
        port: Annotated[int, typer.Option(help="Local port (0: any free port).")] = 0,
        no_browser: Annotated[bool, typer.Option("--no-browser")] = False,
    ) -> None:
        """Holdout: the lead's review page for the positive pass 3 labels (spec 008 FR-7).
        Local only; every click is saved."""
        from evidence_mapper.annotate import pass3_review

        settings: Settings = ctx.obj
        try:
            server = pass3_review.pairs_server(settings.data_dir, set_id, port)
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

    @app.command("pass3-log")
    def pass3_log_command(
        ctx: typer.Context,
        set_id: Annotated[str, typer.Argument(help="The holdout set ID.")],
        hours: Annotated[float, typer.Option("--hours", help="The lead's review hours.")],
        note: Annotated[str | None, typer.Option("--note")] = None,
    ) -> None:
        """Holdout: log the lead's pass 3 review time in holdout-log.json (commit it)."""
        from datetime import UTC, datetime

        from evidence_mapper.annotate import holdout as holdout_mod
        from evidence_mapper.annotate import pass3_review

        settings: Settings = ctx.obj
        data_dir = settings.data_dir
        try:
            if not is_holdout(set_id):
                raise AnnotateError(f"{set_id} isn't the holdout set")
            if hours <= 0:
                raise AnnotateError("--hours must be more than 0")
            n = len(pass3_review.positives(p3.load_labels(data_dir, set_id, p3.FIRST)))
            log = holdout_mod.load_log(data_dir, set_id)
            log.pass3_review = holdout_mod.Pass3ReviewLog(
                hours=hours,
                logged_at=datetime.now(UTC).isoformat(timespec="seconds"),
                positives=n,
                note=note,
            )
            path = holdout_mod.write_log(data_dir, log)
        except AnnotateError as err:
            raise _fail(err, REFUSED) from None
        typer.echo(f"Logged {hours} h for {n} positive labels. Wrote {path} (commit it)")

    @app.command("pass3-adopt")
    def pass3_adopt_command(
        ctx: typer.Context,
        set_id: Annotated[str, typer.Argument(help="The holdout set ID.")],
    ) -> None:
        """Holdout: adopt the pass 3 reference (spec 008 FR-8, AC-9). Refused while any
        positive label is unreviewed. Writes pass3-adoption.json (commit it): counts only."""
        from evidence_mapper.annotate import pass3_review

        settings: Settings = ctx.obj
        try:
            path, out = pass3_review.adopt(settings.data_dir, set_id)
        except AnnotateError as err:
            raise _fail(err, REFUSED) from None
        typer.echo(
            f"Adopted {out.pairs} pairs; {out.positives} positives reviewed "
            f"({out.review['agree']} agree, {out.review['disagree']} disagree, "
            f"{out.review['not_sure']} not sure). Wrote {path} (commit it)"
        )
