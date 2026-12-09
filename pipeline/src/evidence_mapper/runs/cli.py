"""`evidence-mapper run …` (spec 007). Dev runs only.

Every model command runs, in order: the dev-only guard (FR-3), the design check (FR-5) and
the cost estimate with the budget gate (FR-4), and makes no call if any fails. Terminal
output holds run IDs, costs, call counts, hashes and paths, never scores or model output
(FR-12; ADR 0022 item 9).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import typer

from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.config import Settings
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.prices import (
    BUDGET_FILE,
    PRICE_FILE,
    PriceError,
    load_budget,
    load_prices,
    runs_manifest_dir,
)
from evidence_mapper.models.prompts import PromptError, load_prompt
from evidence_mapper.runs import plan as plan_mod
from evidence_mapper.runs.guard import DevSelection, check_dev_only
from evidence_mapper.runs.inputs import dev_tasks
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import Freeze, SplitInputError, load_freeze, splits_dir

run_app = typer.Typer(
    help="Dev runs for spec 007: estimates, model runs, scoring, selection and freeze.",
    no_args_is_help=True,
)

REFUSED = 2

SplitArg = Annotated[str, typer.Argument(help="Split ID, e.g. EPA-HQ-OW-2023-0222.v1.split1.")]
SetsOption = Annotated[
    list[str] | None, typer.Option("--set", help="Dev set name, e.g. dev30 (repeatable).")
]
IdsArg = Annotated[list[str] | None, typer.Argument(help="Dev comment IDs.")]
ModelsOption = Annotated[list[str], typer.Option("--model", help="Bedrock model ID (repeatable).")]
PhaseOption = Annotated[
    str | None, typer.Option("--phase", help="Budget phase, e.g. r1 (see budget.v1.json).")
]
BudgetOption = Annotated[
    Decimal | None, typer.Option("--budget-usd", help="Approved budget for this run (no default).")
]


def _fail(err: Exception | str, code: int = 1) -> typer.Exit:
    typer.echo(str(err), err=True)
    return typer.Exit(code=code)


@dataclass
class DevRun:
    freeze: Freeze
    index: SplitIndex
    selection: DevSelection
    tasks: list[BuiltTask]


def prepare_dev_run(
    data_dir: Path, split_id: str, sets: list[str] | None, ids: list[str] | None
) -> DevRun:
    """The guard first: nothing is read from a refused comment (FR-3)."""
    index = SplitIndex.load(split_path(splits_dir(data_dir), split_id))
    freeze_id = index.manifest.freeze_id
    selection = check_dev_only(data_dir, index, freeze_id, set_names=sets, comment_ids=ids)
    freeze = load_freeze(data_dir, freeze_id)
    return DevRun(freeze, index, selection, dev_tasks(data_dir, freeze, index, selection))


def gate_budget(
    data_dir: Path, est: cost_mod.Estimate, phase: str | None, budget_usd: Decimal | None
) -> None:
    if budget_usd is None or phase is None:
        raise cost_mod.BudgetRefusal("A run needs --phase and --budget-usd; no call was made")
    runs_dir = runs_manifest_dir(data_dir)
    budget = load_budget(runs_dir / BUDGET_FILE)
    cost_mod.check_budget(est, budget_usd, phase, budget, cost_mod.spent_by_phase(runs_dir))


@run_app.command("estimate")
def estimate_command(
    ctx: typer.Context,
    stage: Annotated[str, typer.Argument(help="Stage to estimate: e1.")],
    split_id: SplitArg,
    comment_ids: IdsArg = None,
    sets: SetsOption = None,
    models: ModelsOption = [],  # noqa: B006 - Typer reads the default
    prompt_id: Annotated[str, typer.Option("--prompt", help="Prompt ID, e.g. e1@v1.")] = "",
    max_output_tokens: Annotated[int, typer.Option("--max-output-tokens", min=1)] = 8192,
    phase: PhaseOption = None,
    budget_usd: BudgetOption = None,
) -> None:
    """Print the FR-4 estimate for a planned run. Calls no model. With --phase and
    --budget-usd, also says whether the run would pass the budget gate."""
    settings: Settings = ctx.obj
    if stage != "e1":
        raise _fail(f"No estimate for stage {stage!r} yet (e1 only)")
    if not models:
        raise _fail("Name at least one --model")
    try:
        run = prepare_dev_run(settings.data_dir, split_id, sets, comment_ids)
        prompt = load_prompt(prompt_id)
        prices = load_prices(runs_manifest_dir(settings.data_dir) / PRICE_FILE)
        calls = plan_mod.plan_e1(run.tasks, prompt, max_output_tokens)
        est = cost_mod.estimate({m: calls for m in models}, prices, plan_mod.e1_assumptions())
    except AnnotateError as err:  # the guard's refusals are AnnotateErrors
        raise _fail(err, REFUSED) from None
    except (SplitInputError, PromptError, PriceError) as err:
        raise _fail(err) from None
    typer.echo(
        f"comments: {len(run.selection.comment_ids)}  prompt: {prompt.prompt_id} "
        f"({prompt.sha256[:12]})  price file: {prices.version} ({prices.sha256[:12]})"
    )
    typer.echo(cost_mod.format_estimate(est))
    if phase is not None or budget_usd is not None:
        try:
            gate_budget(settings.data_dir, est, phase, budget_usd)
        except (cost_mod.BudgetRefusal, PriceError) as err:
            raise _fail(err, REFUSED) from None
        typer.echo(f"within budget: ${est.total_usd} <= ${budget_usd} (phase {phase})")
