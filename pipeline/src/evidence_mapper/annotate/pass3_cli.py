"""Holdout pass 3 commands (spec 008 FR-3 to FR-8; ADR 0026). Registered on `annotate`.

- `annotate pool <split-id> --seed N`: map every step 7 variant to the adopted reference and
  build the stratified pool (T6). Shows only the total number of pairs: per-stratum sizes
  would hint at what the models predicted (plan 008 §6).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from evidence_mapper.annotate import adjudicate as adj_mod
from evidence_mapper.annotate import groups as groups_mod
from evidence_mapper.annotate import pool as pool_mod
from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.config import REPO_ROOT, Settings
from evidence_mapper.evaluation.extraction import ScoredItem
from evidence_mapper.runs import chain, holdout_cli
from evidence_mapper.runs import holdout as h
from evidence_mapper.runs.design import DesignRefusal
from evidence_mapper.split.text import sha256_file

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
        if name == "B-P1":  # classifies the pool itself; never a pool source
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
