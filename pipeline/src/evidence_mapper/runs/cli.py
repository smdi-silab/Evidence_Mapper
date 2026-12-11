"""`evidence-mapper run …` (spec 007). Dev runs only.

Every model command runs, in order: the dev-only guard (FR-3), the design check (FR-5) and
the cost estimate with the budget gate (FR-4), and makes no call if any fails. Terminal
output holds run IDs, costs, call counts, hashes and paths, never scores or model output
(FR-12; ADR 0022 item 9).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.config import Settings
from evidence_mapper.evaluation import challenge as challenge_mod
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.client import ModelAdapter
from evidence_mapper.models.limits import LIMITS_FILE, LimitsError, load_limits
from evidence_mapper.models.prices import (
    BUDGET_FILE,
    PRICE_FILE,
    PriceError,
    load_budget,
    load_prices,
    runs_manifest_dir,
)
from evidence_mapper.models.prompts import PromptError, load_prompt
from evidence_mapper.runs import freeze as freeze_mod
from evidence_mapper.runs import plan as plan_mod
from evidence_mapper.runs import select as select_mod
from evidence_mapper.runs.design import DesignRefusal, check_design
from evidence_mapper.runs.guard import DevSelection, check_dev_only
from evidence_mapper.runs.inputs import dev_tasks
from evidence_mapper.runs.manifest import RunManifestError, run_work_dir
from evidence_mapper.runs.manifest import load_manifest as load_run_manifest
from evidence_mapper.runs.report import summary_lines
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import Freeze, SplitInputError, load_freeze, splits_dir

if TYPE_CHECKING:
    from evidence_mapper.canonicalization.pairwise import Candidate
    from evidence_mapper.models.prices import PriceFile
    from evidence_mapper.models.prompts import Prompt
    from evidence_mapper.retrieval.embed import Embedder, EmbedderInfo
    from evidence_mapper.runs.baseline import DevContext
    from evidence_mapper.runs.canon import CanonInputs
    from evidence_mapper.runs.pairs import PairsInputs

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
    stage: Annotated[str, typer.Argument(help="Stage to estimate: e1, w, q or pairs.")],
    split_id: SplitArg,
    comment_ids: IdsArg = None,
    sets: SetsOption = None,
    models: ModelsOption = [],  # noqa: B006 - Typer reads the default
    prompt_id: Annotated[str, typer.Option("--prompt", help="Prompt ID, e.g. e1@v1.")] = "",
    max_output_tokens: Annotated[
        int | None,
        typer.Option("--max-output-tokens", min=1, help="Override the R8a caps (what-if only)."),
    ] = None,
    phase: PhaseOption = None,
    budget_usd: BudgetOption = None,
    m: Annotated[
        int | None, typer.Option("--m", help="q: candidate pairs per item (default: R6's choice).")
    ] = None,
    version: Annotated[
        int, typer.Option("--version", min=1, help="pairs: the P1 and P2 version.")
    ] = 1,
) -> None:
    """Print the FR-4 estimate for a planned run. Calls no model. With --phase and
    --budget-usd, also says whether the run would pass the budget gate. w and q run on the
    gold occurrences of one --set (default dev30); q needs the embed extra. pairs is P1 and
    P2 of one --version on the set's labeled group pairs and the challenge set."""
    settings: Settings = ctx.obj
    if stage not in ("e1", "w", "q", "pairs"):
        raise _fail(f"No estimate for stage {stage!r} (e1, w, q or pairs)")
    if not models:
        raise _fail("Name at least one --model")
    if stage == "pairs":
        names = sets or ["dev30"]
        if len(names) != 1:
            raise _fail("a pairs estimate takes one --set")
        _estimate_pairs(settings, split_id, names[0], models, version, phase, budget_usd)
        return
    if stage in ("w", "q"):
        _estimate_canon(settings, stage, split_id, sets, models, prompt_id, m, phase, budget_usd)
        return
    try:
        run = prepare_dev_run(settings.data_dir, split_id, sets, comment_ids)
        prompt = load_prompt(prompt_id)
        prices = load_prices(runs_manifest_dir(settings.data_dir) / PRICE_FILE)
        if max_output_tokens is None:
            limits = load_limits(runs_manifest_dir(settings.data_dir) / LIMITS_FILE)
            caps = {m: limits.cap("e1", m) for m in models}
        else:
            caps = dict.fromkeys(models, max_output_tokens)
        planned = {m: plan_mod.plan_e1(run.tasks, prompt, caps[m]) for m in models}
        est = cost_mod.estimate(planned, prices, plan_mod.e1_assumptions())
    except AnnotateError as err:  # the guard's refusals are AnnotateErrors
        raise _fail(err, REFUSED) from None
    except (SplitInputError, PromptError, PriceError, LimitsError) as err:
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


class CredentialsRefusal(Exception):
    pass


def _model_adapter(settings: Settings) -> ModelAdapter:
    """The Bedrock adapter, refused before any call when no AWS credentials resolve."""
    import boto3

    from evidence_mapper.models.bedrock import BedrockAdapter

    session = boto3.Session(profile_name=settings.aws_profile, region_name=settings.aws_region)
    if session.get_credentials() is None:
        raise CredentialsRefusal(
            "No AWS credentials resolve (is AWS_PROFILE set? run with `uv run --env-file "
            ".env`); no call was made"
        )
    return BedrockAdapter.from_settings(settings.aws_profile, settings.aws_region)


@run_app.command("e1")
def e1_command(
    ctx: typer.Context,
    split_id: SplitArg,
    models: ModelsOption,
    set_name: Annotated[str, typer.Option("--set", help="Dev set with gold targets.")] = "dev30",
    prompt_id: Annotated[str, typer.Option("--prompt", help="Prompt ID, e.g. e1@v1.")] = "e1@v1",
    phase: Annotated[str, typer.Option("--phase", help="r1 or e1-revisions.")] = "r1",
    budget_usd: BudgetOption = None,
    format_only: Annotated[
        bool, typer.Option("--format-only", help="R2: this revision changes format only.")
    ] = False,
) -> None:
    """E1 on every chunk of the dev set, once per model (T20, T21). Calls Bedrock.

    Dev guard, design check and budget gate first; no call if any fails. Models run in
    parallel and share the approved budget. The terminal shows run IDs, calls, tokens and
    cost; output and scores go to data/work/."""
    from concurrent.futures import ThreadPoolExecutor

    from evidence_mapper.runs import e1 as e1_mod

    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    if not models:
        raise _fail("Name at least one --model")
    if phase not in e1_mod.PHASES:
        raise _fail(f"--phase must be one of {', '.join(e1_mod.PHASES)}")
    try:
        context = _baseline_context(data_dir, split_id, set_name)
    except (AnnotateError, DesignRefusal) as err:
        raise _fail(err, REFUSED) from None
    except SplitInputError as err:
        raise _fail(err) from None
    try:
        prompt = load_prompt(prompt_id)
        if prompt.name != "e1":
            raise PromptError(f"{prompt_id} isn't an E1 prompt")
        prices = load_prices(runs_manifest_dir(data_dir) / PRICE_FILE)
        limits = load_limits(runs_manifest_dir(data_dir) / LIMITS_FILE)
        caps = {m: limits.cap("e1", m) for m in models}
        planned = {m: plan_mod.plan_e1(context.tasks, prompt, caps[m]) for m in models}
        est = cost_mod.estimate(planned, prices, plan_mod.e1_assumptions())
    except (PromptError, PriceError, LimitsError) as err:
        raise _fail(err) from None
    typer.echo(
        f"comments: {len(context.selection.comment_ids)}  prompt: {prompt.prompt_id} "
        f"({prompt.sha256[:12]})  phase: {phase}"
    )
    typer.echo(cost_mod.format_estimate(est))
    try:
        gate_budget(data_dir, est, phase, budget_usd)
    except (cost_mod.BudgetRefusal, PriceError) as err:
        raise _fail(err, REFUSED) from None
    assert budget_usd is not None
    typer.echo(f"within budget: ${est.total_usd} <= ${budget_usd} (phase {phase})")

    try:
        adapter = _model_adapter(settings)
    except CredentialsRefusal as err:
        raise _fail(err, REFUSED) from None
    from evidence_mapper.split.manifest import git_info

    git = git_info()  # once, before any manifest of this invocation is written
    spend = e1_mod.Spend(budget_usd=budget_usd, prices=prices)
    by_line = {line.model_id: line.cost_usd for line in est.lines}

    def one(model_id: str) -> e1_mod.E1RunResult:
        return e1_mod.run_model(
            ctx=context,
            adapter=adapter,
            model_id=model_id,
            cap=caps[model_id],
            prompt=prompt,
            prices=prices,
            spend=spend,
            phase=phase,
            estimated_usd=by_line[model_id],
            format_only=format_only,
            git=git,
        )

    with ThreadPoolExecutor(max_workers=len(models)) as pool:
        results = list(pool.map(one, models))
    total = Decimal(0)
    for r in results:
        total += r.measured_usd
        stats = r.records
        typer.echo(
            f"{r.model_id:<26} calls={len(stats)} not_called={r.not_called} "
            f"in={sum(x.input_tokens for x in stats)} out={sum(x.output_tokens for x in stats)} "
            f"cost=${r.measured_usd} run={r.run_id}"
        )
        for line in summary_lines(data_dir, r.run_id, r.report_hashes):
            typer.echo(line)
    typer.echo(f"measured total: ${cost_mod.usd(total)} of ${budget_usd} approved")


def _report_options(data_dir: Path, run_id: str, rule: str) -> list[select_mod.OptionScores]:
    """Options for a rule from a run's recorded score reports (`scores.selection.<rule>`)."""
    manifest = load_run_manifest(data_dir, run_id)
    out: list[select_mod.OptionScores] = []
    for name, sha in sorted(manifest.reports.items()):
        if not name.endswith(".json"):
            continue
        path = run_work_dir(data_dir, run_id) / name
        text = path.read_text(encoding="utf-8")
        if hashlib.sha256(text.encode("utf-8")).hexdigest() != sha:
            raise select_mod.SelectionError(f"{path} doesn't match its hash in run {run_id}")
        for raw in json.loads(text).get("scores", {}).get("selection", {}).get(rule, []):
            option = select_mod.OptionScores.model_validate(raw)
            update: dict[str, object] = {} if option.run_ids else {"run_ids": [run_id]}
            if rule == "R2" and manifest.prompts:
                # R2 compares prompt versions: name each option by its run's prompt.
                update["name"] = manifest.prompts[0].id
            out.append(option.model_copy(update=update) if update else option)
    return out


@run_app.command("select")
def select_command(
    ctx: typer.Context,
    rule: Annotated[str, typer.Argument(help="R1 to R7.")],
    run_ids: Annotated[
        list[str], typer.Option("--run", help="Run ID (repeatable; R2, R3: incumbent first).")
    ],
    subject: Annotated[str, typer.Option("--subject", help="R2: the prompt name, e.g. e1.")] = "",
    tau_eq: Annotated[float | None, typer.Option("--tau-eq", help="R5: the chosen tau_eq.")] = None,
) -> None:
    """Apply one FR-13 rule to recorded runs and append the choice to selections.json.
    Prints the choice and outcome, never the scores behind them."""
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    rule = rule.upper()
    try:
        options = [o for rid in run_ids for o in _report_options(data_dir, rid, rule)]
        if not options:
            raise select_mod.SelectionError(f"The runs' reports hold no options for {rule}")
        if rule == "R1":
            decision = select_mod.r1_model(options)
        elif rule == "R2":
            if len(options) != 2 or not subject:
                raise select_mod.SelectionError("R2 needs --subject and two options")
            decision = select_mod.r2_keep(
                subject, options[0], options[1], extraction=subject == "e1"
            )
        elif rule == "R3":
            if len(options) != 2:
                raise select_mod.SelectionError("R3 needs two options (v1, v2)")
            decision = select_mod.r3_keep(options[0], options[1])
        elif rule == "R4":
            decision = select_mod.r4_tau_eq(options)
        elif rule == "R5":
            if tau_eq is None:
                raise select_mod.SelectionError("R5 needs --tau-eq")
            decision = select_mod.r5_tau_r(options, tau_eq)
        elif rule == "R6":
            decision = select_mod.r6_m(options)
        elif rule == "R7":
            decision = select_mod.r7_k(options)
        else:
            raise select_mod.SelectionError(f"Unknown rule {rule}")
        sel = select_mod.record(data_dir, decision)
    except (select_mod.SelectionError, RunManifestError, OSError, ValueError) as err:
        raise _fail(err) from None
    report = select_mod.selection_report_path(data_dir, sel.selection_id)
    typer.echo(
        f"{sel.selection_id} {sel.rule} {sel.subject}: choice {sel.choice} ({sel.outcome}; "
        f"{'data-driven' if sel.data_driven else 'not data-driven'})"
    )
    typer.echo(f"report {report} sha256 {(sel.report_sha256 or '')[:12]}")


@run_app.command("challenge")
def challenge_command(
    ctx: typer.Context,
    split_id: SplitArg,
    sets: SetsOption = None,
    version: Annotated[int, typer.Option("--version", min=1, help="Challenge set version.")] = 1,
) -> None:
    """Check the challenge set (FR-14) and write its summary: hash and counts, no text.
    Dev sides must be occurrences of the named dev sets (default dev30)."""
    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    try:
        index = SplitIndex.load(split_path(splits_dir(data_dir), split_id))
        freeze = load_freeze(data_dir, index.manifest.freeze_id)
        cs = challenge_mod.load_challenge(data_dir, freeze, index, sets or ["dev30"], version)
    except challenge_mod.ChallengeError as err:
        raise _fail(err) from None
    except AnnotateError as err:  # the guard's refusals
        raise _fail(err, REFUSED) from None
    except SplitInputError as err:
        raise _fail(err) from None
    summary = cs.summary()
    path = runs_manifest_dir(data_dir) / f"{cs.challenge_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    typer.echo(
        f"{cs.challenge_id}: {summary['cases']} cases, sha256 {cs.sha256[:16]}; "
        f"summary written to {path}"
    )


@run_app.command("freeze")
def freeze_command(
    ctx: typer.Context,
    name: Annotated[str, typer.Argument(help="Freeze name, e.g. step5.")],
    draft_path: Annotated[Path, typer.Option("--draft", help="Freeze draft JSON (FR-15).")],
) -> None:
    """Write data/manifests/runs/frozen-<name>.json (FR-15). Committing it is the freeze."""
    settings: Settings = ctx.obj
    try:
        design = check_design()
        draft = freeze_mod.FreezeDraft.model_validate_json(draft_path.read_text(encoding="utf-8"))
        path, config = freeze_mod.make_freeze(settings.data_dir, name, draft, design)
    except DesignRefusal as err:
        raise _fail(err, REFUSED) from None
    except (freeze_mod.FreezeError, OSError, ValueError) as err:
        raise _fail(err) from None
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    typer.echo(f"wrote {path} sha256 {sha[:12]}")
    typer.echo(
        f"model {config.draft.model_id.value}; {len(config.files)} files hashed; "
        f"{len(config.selections)} selections; {len(config.run_ids)} runs"
    )


def _baseline_context(data_dir: Path, split_id: str, set_name: str) -> DevContext:
    """Dev guard, gold targets, design check: everything a variant A run needs."""
    from evidence_mapper.annotate.inputs import load_issue_list, rubric_info
    from evidence_mapper.annotate.inputs import set_id as make_set_id
    from evidence_mapper.runs.baseline import DevContext
    from evidence_mapper.runs.dev_items import load_dev_gold

    run = prepare_dev_run(data_dir, split_id, [set_name], None)
    design = check_design()
    return DevContext(
        data_dir=data_dir,
        freeze=run.freeze,
        index=run.index,
        selection=run.selection,
        tasks=run.tasks,
        gold=load_dev_gold(
            data_dir, run.freeze, run.index, make_set_id(run.freeze.freeze_id, set_name)
        ),
        rubric=rubric_info(),
        issues=load_issue_list(data_dir / "manifests" / "issues" / "issues.v1.json"),
        design=design,
    )


def _embedder(settings: Settings) -> Embedder:
    from evidence_mapper.retrieval.embed import BgeEmbedder

    return BgeEmbedder(settings.hf_cache)


@run_app.command("baseline-tune")
def baseline_tune_command(
    ctx: typer.Context,
    step: Annotated[str, typer.Argument(help="r3 (lexicon), r4 (tau_eq) or r5 (tau_r).")],
    split_id: SplitArg,
    set_name: Annotated[str, typer.Option("--set", help="Dev set with gold targets.")] = "dev30",
    tau_eq: Annotated[float | None, typer.Option("--tau-eq", help="R5: the chosen tau_eq.")] = None,
    pair_target: Annotated[
        str | None, typer.Option("--pair-target", help="R5: the pass 3 label set to score on.")
    ] = None,
) -> None:
    """Variant A tuning runs for R3, R4 and R5 (no model calls). Writes a run manifest and a
    gitignored report holding the rule's options; apply the rule with `run select`."""
    from evidence_mapper.retrieval.embed import EmbedError
    from evidence_mapper.runs import baseline as base_run

    settings: Settings = ctx.obj
    step = step.lower()
    if step not in ("r3", "r4", "r5"):
        raise _fail(f"Unknown step {step!r}: r3, r4 or r5")
    if step == "r5" and (tau_eq is None or pair_target is None):
        raise _fail("R5 needs --tau-eq (from R4) and --pair-target (a pass 3 label set)")
    try:
        context = _baseline_context(settings.data_dir, split_id, set_name)
        if step == "r3":
            result = base_run.tune_r3(context)
        elif step == "r4":
            result = base_run.tune_r4(context, _embedder(settings))
        else:
            assert tau_eq is not None and pair_target is not None
            result = base_run.tune_r5(
                context,
                _embedder(settings),
                tau_eq,
                pair_target,
            )
    except AnnotateError as err:
        raise _fail(err, REFUSED) from None
    except DesignRefusal as err:
        raise _fail(err, REFUSED) from None
    except (SplitInputError, EmbedError, OSError) as err:
        raise _fail(err) from None
    for note in result.notes:
        typer.echo(note)
    out = run_work_dir(settings.data_dir, result.run_id)
    for name, sha in result.report_hashes.items():
        typer.echo(f"run {result.run_id}: report {out / name} sha256 {sha[:12]}")


@run_app.command("baseline")
def baseline_command(
    ctx: typer.Context,
    split_id: SplitArg,
    set_name: Annotated[str, typer.Option("--set", help="Dev set.")] = "dev30",
    lexicon: Annotated[str, typer.Option("--lexicon", help="Cue lexicon version.")] = "v1",
    tau_eq: Annotated[float, typer.Option("--tau-eq")] = 0.85,
    tau_r: Annotated[float, typer.Option("--tau-r")] = 0.70,
    k: Annotated[int, typer.Option("--k", help="Retrieval K.")] = 20,
) -> None:
    """Variant A end to end on dev comments (FR-7). No model calls. Outputs and the
    extraction report go to data/work/; the terminal shows the run ID and paths only."""
    from evidence_mapper.extraction.baseline import load_lexicon
    from evidence_mapper.retrieval.embed import EmbedError
    from evidence_mapper.runs import baseline as base_run

    settings: Settings = ctx.obj
    try:
        context = _baseline_context(settings.data_dir, split_id, set_name)
        result = base_run.run_end_to_end(
            context,
            _embedder(settings),
            load_lexicon(lexicon),
            tau_eq,
            tau_r,
            k,
        )
    except (AnnotateError, DesignRefusal) as err:
        raise _fail(err, REFUSED) from None
    except (SplitInputError, EmbedError, OSError) as err:
        raise _fail(err) from None
    out = run_work_dir(settings.data_dir, result.run_id)
    for name, sha in result.report_hashes.items():
        typer.echo(f"run {result.run_id}: report {out / name} sha256 {sha[:12]}")


@dataclass
class CanonPlan:
    inp: CanonInputs
    prompt: Prompt
    prices: PriceFile
    caps: dict[str, int]
    estimate: cost_mod.Estimate
    candidates: list[Candidate]
    m: int | None
    embedder: EmbedderInfo | None


def _canon_plan(
    settings: Settings,
    context: DevContext,
    stage: str,
    models: list[str],
    prompt_id: str,
    m: int | None,
) -> CanonPlan:
    """Inputs, caps, estimate and (q) candidates at M for a W or Q run. Calls no model."""
    from evidence_mapper.canonicalization import pairwise
    from evidence_mapper.runs import canon as canon_mod

    prompt = load_prompt(prompt_id)
    if prompt.name != stage:
        raise PromptError(f"{prompt_id} isn't a {stage.upper()} prompt")
    prices = load_prices(runs_manifest_dir(settings.data_dir) / PRICE_FILE)
    limits = load_limits(runs_manifest_dir(settings.data_dir) / LIMITS_FILE)
    caps = {model: limits.cap(stage, model) for model in models}
    inp = canon_mod.canon_inputs(context)
    cands: list[Candidate] = []
    info = None
    if stage == "q":
        m = m if m is not None else canon_mod.chosen_m(settings.data_dir)
        embedder = _embedder(settings)
        info = embedder.info
        vectors = canon_mod.embed_items(context, inp, embedder)
        cands = pairwise.candidates(inp.items, inp.issues, vectors, m)
        planned = {
            model: canon_mod.plan_q(inp, cands, prompt, model, caps[model]) for model in models
        }
    else:
        planned = {model: canon_mod.plan_w(inp, prompt, model, caps[model]) for model in models}
    est = cost_mod.estimate(planned, prices, canon_mod.assumptions(stage))
    return CanonPlan(inp, prompt, prices, caps, est, cands, m, info)


def _estimate_canon(
    settings: Settings,
    stage: str,
    split_id: str,
    sets: list[str] | None,
    models: list[str],
    prompt_id: str,
    m: int | None,
    phase: str | None,
    budget_usd: Decimal | None,
) -> None:
    from evidence_mapper.retrieval.embed import EmbedError
    from evidence_mapper.runs.canon import CanonRefusal

    names = sets or ["dev30"]
    if len(names) != 1:
        raise _fail("w and q estimates take one --set")
    try:
        context = _baseline_context(settings.data_dir, split_id, names[0])
        plan = _canon_plan(settings, context, stage, models, prompt_id or f"{stage}@v1", m)
    except (AnnotateError, DesignRefusal, CanonRefusal) as err:
        raise _fail(err, REFUSED) from None
    except (SplitInputError, PromptError, PriceError, LimitsError, EmbedError) as err:
        raise _fail(err) from None
    est = plan.estimate
    typer.echo(
        f"gold occurrences: {len(plan.inp.items)}  prompt: {plan.prompt.prompt_id} "
        f"({plan.prompt.sha256[:12]})  price file: {plan.prices.version} "
        f"({plan.prices.sha256[:12]})"
    )
    if stage == "q":
        vetoed = sum(1 for c in plan.candidates if c.vetoed_by)
        typer.echo(
            f"M: {plan.m}  candidate pairs: {len(plan.candidates)}  "
            f"scope-vetoed (no call): {vetoed}"
        )
    typer.echo(cost_mod.format_estimate(est))
    if phase is not None or budget_usd is not None:
        try:
            gate_budget(settings.data_dir, est, phase, budget_usd)
        except (cost_mod.BudgetRefusal, PriceError) as err:
            raise _fail(err, REFUSED) from None
        typer.echo(f"within budget: ${est.total_usd} <= ${budget_usd} (phase {phase})")


@run_app.command("canon-r6")
def canon_r6_command(
    ctx: typer.Context,
    split_id: SplitArg,
    set_name: Annotated[str, typer.Option("--set", help="Dev set with gold targets.")] = "dev30",
) -> None:
    """R6 (T23): C's candidate pairs at M in {5, 10, 20} over gold occurrences. No model
    calls; needs the embed extra. Apply the rule with `run select R6`."""
    from evidence_mapper.retrieval.embed import EmbedError
    from evidence_mapper.runs import canon as canon_mod

    settings: Settings = ctx.obj
    try:
        context = _baseline_context(settings.data_dir, split_id, set_name)
        result = canon_mod.tune_r6(context, _embedder(settings))
    except (AnnotateError, DesignRefusal) as err:
        raise _fail(err, REFUSED) from None
    except (SplitInputError, EmbedError, OSError) as err:
        raise _fail(err) from None
    out = run_work_dir(settings.data_dir, result.run_id)
    for name, sha in result.report_hashes.items():
        typer.echo(f"run {result.run_id}: report {out / name} sha256 {sha[:12]}")


@run_app.command("retrieve")
def retrieve_command(
    ctx: typer.Context,
    split_id: SplitArg,
    set_name: Annotated[str, typer.Option("--set", help="Dev set with gold targets.")] = "dev30",
    pair_target: Annotated[
        str, typer.Option("--pair-target", help="The pass 3 label set to score on.")
    ] = "adjudicated",
) -> None:
    """R7 (T24): C's issue-filtered retrieval at K in {5, 10, 20, 50} over gold occurrences,
    embeddings alone for the record. No model calls; needs the embed extra. Apply the rule
    with `run select R7`."""
    from evidence_mapper.retrieval.embed import EmbedError
    from evidence_mapper.runs import retrieve as retrieve_mod

    settings: Settings = ctx.obj
    try:
        context = _baseline_context(settings.data_dir, split_id, set_name)
        result = retrieve_mod.tune_r7(context, _embedder(settings), pair_target)
    except (AnnotateError, DesignRefusal) as err:
        raise _fail(err, REFUSED) from None
    except (SplitInputError, EmbedError, OSError) as err:
        raise _fail(err) from None
    out = run_work_dir(settings.data_dir, result.run_id)
    for name, sha in result.report_hashes.items():
        typer.echo(f"run {result.run_id}: report {out / name} sha256 {sha[:12]}")


@run_app.command("canon")
def canon_command(
    ctx: typer.Context,
    stage: Annotated[str, typer.Argument(help="w (B, whole-list) or q (C, pairwise).")],
    split_id: SplitArg,
    model: Annotated[str, typer.Option("--model", help="The R1-chosen Bedrock model ID.")],
    set_name: Annotated[str, typer.Option("--set", help="Dev set with gold targets.")] = "dev30",
    prompt_id: Annotated[str, typer.Option("--prompt", help="e.g. w@v1 or q@v2.")] = "",
    phase: Annotated[str, typer.Option("--phase", help="Budget phase.")] = "phase5",
    budget_usd: BudgetOption = None,
    format_only: Annotated[
        bool, typer.Option("--format-only", help="R2: this revision changes format only.")
    ] = False,
) -> None:
    """W or Q on every gold occurrence of the dev set (T23). Calls Bedrock.

    Dev guard, design check, the R1 model and (q) R6's M, and the budget gate first; no call
    if any fails. The terminal shows the run ID, calls, tokens and cost; groups and scores go
    to data/work/."""
    from evidence_mapper.retrieval.embed import EmbedError
    from evidence_mapper.runs import canon as canon_mod
    from evidence_mapper.runs import e1 as e1_mod

    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    if stage not in canon_mod.STAGES:
        raise _fail("stage must be w or q")
    if phase != canon_mod.PHASE:
        raise _fail(f"--phase must be {canon_mod.PHASE}")
    try:
        context = _baseline_context(data_dir, split_id, set_name)
        canon_mod.check_model(data_dir, model)
        plan = _canon_plan(settings, context, stage, [model], prompt_id or f"{stage}@v1", None)
    except (AnnotateError, DesignRefusal, canon_mod.CanonRefusal) as err:
        raise _fail(err, REFUSED) from None
    except (SplitInputError, PromptError, PriceError, LimitsError, EmbedError) as err:
        raise _fail(err) from None
    est = plan.estimate
    typer.echo(
        f"gold occurrences: {len(plan.inp.items)}  prompt: {plan.prompt.prompt_id} "
        f"({plan.prompt.sha256[:12]})  phase: {phase}"
        + (f"  M: {plan.m}  candidate pairs: {len(plan.candidates)}" if stage == "q" else "")
    )
    typer.echo(cost_mod.format_estimate(est))
    try:
        gate_budget(data_dir, est, phase, budget_usd)
    except (cost_mod.BudgetRefusal, PriceError) as err:
        raise _fail(err, REFUSED) from None
    assert budget_usd is not None
    typer.echo(f"within budget: ${est.total_usd} <= ${budget_usd} (phase {phase})")
    try:
        adapter = _model_adapter(settings)
    except CredentialsRefusal as err:
        raise _fail(err, REFUSED) from None
    r = canon_mod.run_stage(
        ctx=context,
        adapter=adapter,
        stage=stage,
        model_id=model,
        cap=plan.caps[model],
        prompt=plan.prompt,
        prices=plan.prices,
        spend=e1_mod.Spend(budget_usd=budget_usd, prices=plan.prices),
        estimated_usd=est.total_usd,
        inp=plan.inp,
        cands=plan.candidates,
        m=plan.m,
        embedder=plan.embedder,
        format_only=format_only,
    )
    typer.echo(
        f"{r.model_id:<26} calls={len(r.records)} not_called={r.not_called} "
        f"in={sum(x.input_tokens for x in r.records)} "
        f"out={sum(x.output_tokens for x in r.records)} cost=${r.measured_usd} run={r.run_id}"
    )
    for line in summary_lines(data_dir, r.run_id, r.report_hashes):
        typer.echo(line)
    typer.echo(f"measured total: ${r.measured_usd} of ${budget_usd} approved")


@dataclass
class PairsPlan:
    inp: PairsInputs
    prompts: list[Prompt]  # P1 then P2, same version
    prices: PriceFile
    caps: dict[tuple[str, str], int]  # (stage, model) -> cap
    estimate: cost_mod.Estimate


def _pairs_plan(
    settings: Settings,
    context: DevContext,
    set_name: str,
    models: list[str],
    version: int,
    pair_target: str,
) -> PairsPlan:
    """Inputs, caps and estimate for P1 and P2 of one version. Calls no model."""
    from evidence_mapper.runs import pairs as pairs_mod

    data_dir = settings.data_dir
    prompts = [load_prompt(f"{stage}@v{version}") for stage in pairs_mod.STAGES]
    challenge = challenge_mod.load_challenge(data_dir, context.freeze, context.index, [set_name])
    inp = pairs_mod.pairs_inputs(context, challenge, pair_target)
    prices = load_prices(runs_manifest_dir(data_dir) / PRICE_FILE)
    limits = load_limits(runs_manifest_dir(data_dir) / LIMITS_FILE)
    caps = {(p.name, model): limits.cap(p.name, model) for p in prompts for model in models}
    planned = {
        model: [
            call
            for p in prompts
            for call in pairs_mod.plan_prompt(inp, p, model, caps[(p.name, model)])
        ]
        for model in models
    }
    est = cost_mod.estimate(planned, prices, pairs_mod.assumptions())
    return PairsPlan(inp, prompts, prices, caps, est)


def _pairs_header(plan: PairsPlan) -> str:
    return (
        f"dev pairs: {len(plan.inp.dev)}  challenge cases: {len(plan.inp.cases)} "
        f"({plan.inp.challenge.id} {plan.inp.challenge.sha256[:12]})  pass 3 target: "
        f"{plan.inp.target}  prompts: "
        + ", ".join(f"{p.prompt_id} ({p.sha256[:12]})" for p in plan.prompts)
        + f"  price file: {plan.prices.version} ({plan.prices.sha256[:12]})"
    )


def _estimate_pairs(
    settings: Settings,
    split_id: str,
    set_name: str,
    models: list[str],
    version: int,
    phase: str | None,
    budget_usd: Decimal | None,
) -> None:
    from evidence_mapper.runs.pairs import DEFAULT_TARGET

    try:
        context = _baseline_context(settings.data_dir, split_id, set_name)
        plan = _pairs_plan(settings, context, set_name, models, version, DEFAULT_TARGET)
    except (AnnotateError, DesignRefusal) as err:  # includes the challenge set's errors
        raise _fail(err, REFUSED) from None
    except (SplitInputError, PromptError, PriceError, LimitsError) as err:
        raise _fail(err) from None
    typer.echo(_pairs_header(plan))
    typer.echo(cost_mod.format_estimate(plan.estimate))
    if phase is not None or budget_usd is not None:
        try:
            gate_budget(settings.data_dir, plan.estimate, phase, budget_usd)
        except (cost_mod.BudgetRefusal, PriceError) as err:
            raise _fail(err, REFUSED) from None
        typer.echo(f"within budget: ${plan.estimate.total_usd} <= ${budget_usd} (phase {phase})")


@run_app.command("pairs")
def pairs_command(
    ctx: typer.Context,
    split_id: SplitArg,
    model: Annotated[str, typer.Option("--model", help="The R1-chosen Bedrock model ID.")],
    set_name: Annotated[str, typer.Option("--set", help="Dev set with gold targets.")] = "dev30",
    version: Annotated[int, typer.Option("--version", min=1, help="P1 and P2 version.")] = 1,
    pair_target: Annotated[
        str, typer.Option("--pair-target", help="The pass 3 label set to score on.")
    ] = "adjudicated",
    phase: Annotated[str, typer.Option("--phase", help="Budget phase.")] = "phase5",
    budget_usd: BudgetOption = None,
    format_only: Annotated[
        bool, typer.Option("--format-only", help="R2: this revision changes format only.")
    ] = False,
) -> None:
    """P1 and P2 of one version on the dev set's labeled group pairs and the challenge set
    (T25). Calls Bedrock.

    Dev guard, design check, the R1 model and the budget gate first; no call if any fails.
    P1 then P2, one run each, sharing the approved budget. The terminal shows run IDs, calls,
    tokens and cost; labels and scores go to data/work/. Apply R2 to P2's runs with
    `run select R2 --subject p2`."""
    from evidence_mapper.runs import canon as canon_mod
    from evidence_mapper.runs import e1 as e1_mod
    from evidence_mapper.runs import pairs as pairs_mod

    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    if phase != pairs_mod.PHASE:
        raise _fail(f"--phase must be {pairs_mod.PHASE}")
    try:
        context = _baseline_context(data_dir, split_id, set_name)
        canon_mod.check_model(data_dir, model)
        plan = _pairs_plan(settings, context, set_name, [model], version, pair_target)
    except (AnnotateError, DesignRefusal, canon_mod.CanonRefusal) as err:
        raise _fail(err, REFUSED) from None
    except (SplitInputError, PromptError, PriceError, LimitsError) as err:
        raise _fail(err) from None
    est = plan.estimate
    typer.echo(_pairs_header(plan) + f"  phase: {phase}")
    typer.echo(cost_mod.format_estimate(est))
    try:
        gate_budget(data_dir, est, phase, budget_usd)
    except (cost_mod.BudgetRefusal, PriceError) as err:
        raise _fail(err, REFUSED) from None
    assert budget_usd is not None
    typer.echo(f"within budget: ${est.total_usd} <= ${budget_usd} (phase {phase})")
    try:
        adapter = _model_adapter(settings)
    except CredentialsRefusal as err:
        raise _fail(err, REFUSED) from None
    from evidence_mapper.split.manifest import git_info

    git = git_info()  # once, before any manifest of this invocation is written
    spend = e1_mod.Spend(budget_usd=budget_usd, prices=plan.prices)
    by_stage = {line.stage: line.cost_usd for line in est.lines}
    total = Decimal(0)
    for prompt in plan.prompts:
        r = pairs_mod.run_prompt(
            ctx=context,
            adapter=adapter,
            model_id=model,
            cap=plan.caps[(prompt.name, model)],
            prompt=prompt,
            prices=plan.prices,
            spend=spend,
            estimated_usd=by_stage[prompt.name],
            inp=plan.inp,
            format_only=format_only,
            git=git,
        )
        total += r.measured_usd
        typer.echo(
            f"{r.stage:<4} {r.model_id:<26} calls={len(r.records)} not_called={r.not_called} "
            f"in={sum(x.input_tokens for x in r.records)} "
            f"out={sum(x.output_tokens for x in r.records)} cost=${r.measured_usd} run={r.run_id}"
        )
        for line in summary_lines(data_dir, r.run_id, r.report_hashes):
            typer.echo(line)
    typer.echo(f"measured total: ${total} of ${budget_usd} approved")


@run_app.command("pilot-check")
def pilot_check_command(
    ctx: typer.Context,
    name: Annotated[str, typer.Argument(help="Frozen configuration name, e.g. step5.")],
    split_id: SplitArg,
    budget_usd: BudgetOption = None,
    estimate_only: Annotated[
        bool, typer.Option("--estimate-only", help="Run every check and print the estimate only.")
    ] = False,
) -> None:
    """FR-16: the frozen configuration, once, on the 23 task 10 pilot comments (T27). Calls
    Bedrock unless --estimate-only.

    In order, with no call if any fails: the frozen file holds and the configuration the code
    would run matches it (AC-8, AC-11); the check hasn't run before; the dev guard on sets
    task10 to task10d, none in dev30; the design check; every loaded file has its frozen hash;
    the estimate and the budget gate (phase pilot). Then E1, P1 and P2 (plan amendment 7)
    and a committed summary, pilot-<name>.json. The terminal shows run IDs, calls, tokens and
    cost; scores go to data/work/. Never writes selections.json."""
    from evidence_mapper.annotate.inputs import load_issue_list, rubric_info
    from evidence_mapper.annotate.inputs import set_id as make_set_id
    from evidence_mapper.config import REPO_ROOT
    from evidence_mapper.runs import pilot
    from evidence_mapper.runs.baseline import DevContext
    from evidence_mapper.runs.dev_items import load_dev_gold

    settings: Settings = ctx.obj
    data_dir = settings.data_dir
    runs_dir = runs_manifest_dir(data_dir)
    try:
        limits = load_limits(runs_dir / LIMITS_FILE)
        frozen = pilot.check_frozen(data_dir, name, limits, REPO_ROOT)
        pilot.check_not_run(data_dir, name)
        run = prepare_dev_run(data_dir, split_id, list(pilot.PILOT_SETS), None)
        freeze_id = run.freeze.freeze_id
        pilot.check_sets(data_dir, freeze_id)
        design = check_design()
        golds = [
            load_dev_gold(data_dir, run.freeze, run.index, make_set_id(freeze_id, s))
            for s in pilot.PILOT_SETS
        ]
        context = DevContext(
            data_dir=data_dir,
            freeze=run.freeze,
            index=run.index,
            selection=run.selection,
            tasks=run.tasks,
            gold=pilot.merge_gold(golds, make_set_id(freeze_id, "pilot")),
            rubric=rubric_info(),
            issues=load_issue_list(data_dir / "manifests" / "issues" / "issues.v1.json"),
            design=design,
        )
        prompts = {s: load_prompt(frozen.draft.prompts[s].value) for s in pilot.STAGES}
        prices = load_prices(runs_dir / PRICE_FILE)
        pilot.check_used_files(
            frozen,
            {
                **{f"prompt:{s}": p.sha256 for s, p in prompts.items()},
                "prices": prices.sha256,
                "output_limits": limits.sha256,
                "issue_list": context.issues.sha256,
                "rubric": context.rubric.sha256,
            },
        )
        pairs = pilot.pilot_pairs(data_dir, golds)
        p = pilot.plan(context, frozen, prompts, limits, pairs, prices)
    except (freeze_mod.FreezeError, AnnotateError, DesignRefusal) as err:
        raise _fail(err, REFUSED) from None
    except (SplitInputError, PromptError, PriceError, LimitsError) as err:
        raise _fail(err) from None
    typer.echo(
        f"frozen: {frozen.name}  model: {p.model_id}  comments: {len(run.selection.comment_ids)}"
        f"  labeled pairs: {pairs.labeled} (agreed {len(pairs.inputs.dev)}, not called "
        f"{pairs.disagreed})  prompts: "
        + ", ".join(f"{x.prompt_id} ({x.sha256[:12]})" for x in prompts.values())
        + f"  price file: {prices.version} ({prices.sha256[:12]})  phase: {pilot.PHASE}"
    )
    typer.echo(cost_mod.format_estimate(p.estimate))
    if estimate_only and budget_usd is None:
        return
    try:
        gate_budget(data_dir, p.estimate, pilot.PHASE, budget_usd)
    except (cost_mod.BudgetRefusal, PriceError) as err:
        raise _fail(err, REFUSED) from None
    assert budget_usd is not None
    typer.echo(f"within budget: ${p.estimate.total_usd} <= ${budget_usd} (phase {pilot.PHASE})")
    if estimate_only:
        return
    try:
        adapter = _model_adapter(settings)
    except CredentialsRefusal as err:
        raise _fail(err, REFUSED) from None
    try:
        out, summary, results = pilot.run(ctx=context, p=p, adapter=adapter, budget_usd=budget_usd)
    except pilot.PilotRefusal as err:
        raise _fail(err, REFUSED) from None
    for r in results:
        typer.echo(
            f"{r.stage:<4} {p.model_id:<26} calls={r.calls} not_called={r.not_called} "
            f"in={r.input_tokens} out={r.output_tokens} cost=${r.measured_usd} run={r.run_id}"
        )
        for line in summary_lines(data_dir, r.run_id, r.report_hashes):
            typer.echo(line)
    sha = hashlib.sha256(out.read_bytes()).hexdigest()
    typer.echo(f"wrote {out} sha256 {sha[:12]}; complete: {summary.complete}")
    typer.echo(f"measured total: ${summary.measured_usd} of ${budget_usd} approved")


def _register_holdout() -> None:
    """Spec 008: `run holdout ...` (step 7), in its own module."""
    from evidence_mapper.runs.holdout_cli import holdout_app

    run_app.add_typer(holdout_app, name="holdout")


_register_holdout()
