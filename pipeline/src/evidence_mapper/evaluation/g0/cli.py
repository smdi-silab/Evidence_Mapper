"""`evidence-mapper g0 ...`: the G0 unit gate (change `g0-unit`, design Decision 1).

Every command runs the guard in `guard.py` before it reads any text. Terminal output holds
IDs, counts, hashes and costs only (SP-01).
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import typer
from pydantic import BaseModel

from evidence_mapper.annotate.inputs import AnnotateError, is_holdout, rubric_info
from evidence_mapper.annotate.ls_import import issue_list_for
from evidence_mapper.annotate.models import Occurrence
from evidence_mapper.annotate.review import LabelComment, labels_comment_result
from evidence_mapper.annotate.tasks import BuiltTask, load_task_manifest, page_texts
from evidence_mapper.config import Settings
from evidence_mapper.evaluation.g0 import anchor as a
from evidence_mapper.evaluation.g0 import freeze as fz
from evidence_mapper.evaluation.g0 import grid as g
from evidence_mapper.evaluation.g0 import reads as r
from evidence_mapper.evaluation.g0 import score as sc
from evidence_mapper.evaluation.g0 import tasks as t
from evidence_mapper.evaluation.g0 import validity as v
from evidence_mapper.evaluation.g0.guard import PILOT_SETS, G0Refusal, check_set
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.client import ModelAdapter
from evidence_mapper.models.limits import LIMITS_FILE, LimitsError, load_limits
from evidence_mapper.models.prices import PRICE_FILE, PriceError, load_prices, runs_manifest_dir
from evidence_mapper.models.prompts import PromptError, load_prompt
from evidence_mapper.runs.guard import DevSelection
from evidence_mapper.runs.inputs import dev_tasks
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import git_info, split_path
from evidence_mapper.split.text import SplitInputError, load_freeze, splits_dir

REFUSED = 2

g0_app = typer.Typer(
    help="G0, the unit gate: grids, reader reads, validity runs and scoring (g0-unit).",
    no_args_is_help=True,
)

SetArg = Annotated[
    str, typer.Argument(help="Set ID, e.g. EPA-HQ-OW-2023-0222.v1.dev30 (dev30 for the gate).")
]


def fail(err: Exception | str, code: int = 1) -> typer.Exit:
    typer.echo(str(err), err=True)
    return typer.Exit(code=code)


def data_dir() -> Path:
    return Settings().data_dir


def g0_dir(root: Path) -> Path:
    """Committed G0 manifests: IDs, offsets, counts and hashes only."""
    return root / "manifests" / "g0"


def grids_path(root: Path, set_id: str) -> Path:
    return g0_dir(root) / f"{set_id}.grids.json"


def anchor_path(root: Path) -> Path:
    return g0_dir(root) / "anchor.json"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@dataclass(frozen=True)
class G0Set:
    set_id: str
    index: SplitIndex
    comment_ids: list[str]


def load_set(root: Path, set_id: str, *, smoke: bool = False) -> G0Set:
    """Refuse the holdout by name, then resolve and guard the set's comments."""
    try:
        freeze_id, name = set_id.rsplit(".", 1)
    except ValueError:
        raise fail(f"{set_id!r} is not a set ID (<freeze-id>.<name>)") from None
    if is_holdout(set_id):
        raise fail(f"Refused: {set_id} is the holdout set (G0 never touches the holdout)", REFUSED)
    try:
        manifest = load_task_manifest(root, set_id)
        path = split_path(splits_dir(root), manifest.split_id)
        if not path.is_file():
            raise fail(f"No split manifest at {path}")
        index = SplitIndex.load(path)
        if index.manifest.freeze_id != freeze_id:
            raise fail(f"{set_id}: its split is over {index.manifest.freeze_id}, not {freeze_id}")
        ids = check_set(root, index, name, smoke=smoke)
    except G0Refusal as err:
        raise fail(err, REFUSED) from None
    except AnnotateError as err:
        raise fail(err) from None
    return G0Set(set_id, index, ids)


def load_texts(root: Path, s: G0Set) -> list[BuiltTask]:
    """Task texts rebuilt from the freeze and checked against the set's committed hashes.
    Call only after `load_set` (the guard)."""
    try:
        freeze = load_freeze(root, s.index.manifest.freeze_id)
        selection = DevSelection(s.index.split_id, (s.set_id,), tuple(s.comment_ids))
        return dev_tasks(root, freeze, s.index, selection)
    except (AnnotateError, SplitInputError) as err:
        raise fail(err) from None


def write_once(path: Path, model: BaseModel) -> str:
    """Write a manifest. An existing file is left alone if identical, refused otherwise.
    Returns the file's SHA-256."""
    body = model.model_dump_json(indent=2) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != body:
            raise fail(f"Refused: {path} exists with different content; it is never overwritten")
        typer.echo(f"Unchanged: {path}")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as f:
            f.write(body)
        typer.echo(f"Wrote {path}")
    return sha256_file(path)


@g0_app.command("grid")
def grid_cmd(set_id: SetArg) -> None:
    """Build the U2/U3 sentence grid and the U4 passage grid for a set (offsets, no text)."""
    root = data_dir()
    s = load_set(root, set_id)
    tasks = load_texts(root, s)
    grids = g.build_grids(s.set_id, s.index.split_id, s.index.manifest.freeze_id, tasks)
    digest = write_once(grids_path(root, s.set_id), grids)
    c = grids.counts
    typer.echo(f"{c.comments} comments, {c.sentences} sentences, {c.passages} passages")
    typer.echo(f"sha256 {digest}")


@g0_app.command("anchor-order")
def anchor_order_cmd(set_id: SetArg) -> None:
    """Rank the set's comments by grid sentence count and pick the anchor (gate.md Data).
    Reads the grids file only; written once, before any reader runs."""
    root = data_dir()
    s = load_set(root, set_id)
    path = grids_path(root, s.set_id)
    if not path.is_file():
        raise fail(f"No grids file at {path}: run `g0 grid {s.set_id}` first")
    grids = g.GridsFile.model_validate_json(path.read_text(encoding="utf-8"))
    if sorted(c.comment_id for c in grids.comments) != sorted(s.comment_ids):
        raise fail(f"{path} doesn't cover exactly the set's comments")
    out = g.anchor_order({c.comment_id: len(c.sentences) for c in grids.comments})
    out.set_id = s.set_id
    out.grids_sha256 = sha256_file(path)
    target = anchor_path(root)
    if target.exists():
        raise fail(f"Refused: {target} exists; the anchor order is never changed")
    digest = write_once(target, out)
    typer.echo(
        f"anchor: {len(out.anchor)} comments, {out.anchor_sentences} sentences; "
        f"{len(out.order)} ranked, {len(out.skipped)} skipped (under {out.rule.min_sentences})"
    )
    typer.echo(f"sha256 {digest}")


@g0_app.command("tasks")
def tasks_cmd(
    set_id: SetArg,
    unit: Annotated[t.Unit, typer.Option("--unit", help="u1, u2, u3 or u4.")],
) -> None:
    """Write the reader task files for one unit (gitignored data/work/g0/; text stays local).
    U2 to U4 use the committed grids file, checked against the rebuilt text first."""
    root = data_dir()
    s = load_set(root, set_id)
    path = grids_path(root, s.set_id)
    if not path.is_file():
        raise fail(f"No grids file at {path}: run `g0 grid {s.set_id}` first")
    grids = g.GridsFile.model_validate_json(path.read_text(encoding="utf-8"))
    built = load_texts(root, s)
    try:
        paths, escaped = t.write_tasks(root, s.set_id, unit, built, grids)
    except t.TaskFileError as err:
        raise fail(err) from None
    n_units = sum(len(t.unit_ids(grids.comment(b.record.comment_id), unit)) for b in built)
    typer.echo(f"{unit}: {len(paths)} task files in {t.tasks_dir(root, s.set_id, unit)}")
    if unit != t.Unit.u1:
        typer.echo(f"{n_units} units, from {path.name} (sha256 {sha256_file(path)})")
    if escaped:
        typer.echo(f"{escaped} comments had a data tag escaped in their text")


def reads_path(root: Path) -> Path:
    return g0_dir(root) / "reads.json"


def stored_labels_path(root: Path, set_id: str, unit: t.Unit, reader: r.Reader, sha: str) -> Path:
    """The kept copy of an imported labels file (gitignored: it holds statements and quotes)."""
    return root / "work" / "g0" / set_id / "reads" / str(unit) / str(reader) / f"{sha[:16]}.json"


def load_reads(root: Path) -> r.ReadsFile:
    path = reads_path(root)
    if not path.is_file():
        return r.ReadsFile()
    return r.ReadsFile.model_validate_json(path.read_text(encoding="utf-8"))


def _u1_occurrences(
    root: Path, s: G0Set, reader: r.Reader
) -> tuple[Callable[[LabelComment], list[Occurrence]], str]:
    """U1: quotes located in the rebuilt task texts and run through the pass 1 import."""
    by_id = {b.record.comment_id: b for b in load_texts(root, s)}
    freeze = load_freeze(root, s.index.manifest.freeze_id)
    try:
        issues = issue_list_for(root, load_task_manifest(root, s.set_id))
        rubric = rubric_info().version
    except AnnotateError as err:
        raise fail(err) from None

    def convert(lc: LabelComment) -> r.KindCounts:
        b = by_id[lc.comment_id]
        out = labels_comment_result(
            lc,
            b.record,
            b.text,
            page_texts(freeze, lc.comment_id),
            annotator=f"g0-u1-{reader}",
            rubric_version=rubric,
            issues=issues,
            quotes_only=True,
        )
        return list(out.occurrences)

    return convert, rubric


def _u1_converter(
    root: Path, s: G0Set, reader: r.Reader
) -> tuple[Callable[[LabelComment], r.KindCounts], str]:
    """U1 positives for the import: occurrences counted by kind."""
    occurrences, rubric = _u1_occurrences(root, s, reader)

    def convert(lc: LabelComment) -> r.KindCounts:
        counts = r.KindCounts()
        for o in occurrences(lc):
            counts.add(o.kind)
        return counts

    return convert, rubric


@g0_app.command("import")
def import_cmd(
    set_id: SetArg,
    unit: Annotated[t.Unit, typer.Option("--unit", help="u1, u2, u3 or u4.")],
    reader: Annotated[r.Reader, typer.Option("--reader", help="a (opus) or b (sonnet).")],
    model_id: Annotated[
        str, typer.Option("--model-id", help="The reader's model ID, as its session reports it.")
    ],
    labels: Annotated[Path, typer.Option("--labels", help="The reader's labels file.")],
    supersede: Annotated[
        str | None,
        typer.Option(
            "--supersede",
            help="A short label for the lead's decision to re-read comments that already have "
            "a valid read; the new read replaces them and the replacement is recorded.",
        ),
    ] = None,
) -> None:
    """Check one reader's labels file against its unit's schema and grid (U1: its quotes),
    record the result in data/manifests/g0/reads.json and keep a copy in data/work/g0/.
    Failing comments are listed by ID, to be re-read once by a fresh reader."""
    root = data_dir()
    s = load_set(root, set_id)
    check_frozen(root, s.set_id)
    try:
        r.check_model_id(model_id)
        body = labels.read_text(encoding="utf-8")
    except r.ReadError as err:
        raise fail(f"Refused: {err}") from None
    except OSError as err:
        raise fail(f"Can't read the labels file ({type(err).__name__})") from None
    sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
    grids_sha: str | None = None
    grids: dict[str, g.CommentGrid] | None = None
    convert = None
    rubric: str | None = None
    if unit == t.Unit.u1:
        convert, rubric = _u1_converter(root, s, reader)
    else:
        path = grids_path(root, s.set_id)
        if not path.is_file():
            raise fail(f"No grids file at {path}: run `g0 grid {s.set_id}` first")
        gf = g.GridsFile.model_validate_json(path.read_text(encoding="utf-8"))
        grids = {c.comment_id: c for c in gf.comments}
        grids_sha = sha256_file(path)
    try:
        parsed = r.parse(body, unit, s.set_id)
    except r.ReadError as err:
        raise fail(f"Refused, nothing recorded: {err}") from None
    valid, failed = r.check_comments(parsed, set(s.comment_ids), grids, convert)
    total = r.KindCounts()
    for k in valid.values():
        total.claim += k.claim
        total.recommendation += k.recommendation
    stored = stored_labels_path(root, s.set_id, unit, reader, sha)
    new = r.ReadImport(
        set_id=s.set_id,
        unit=unit,
        reader=reader,
        model_id=model_id,
        labels_sha256=sha,
        stored=stored.relative_to(root).as_posix(),
        grids_sha256=grids_sha,
        rubric_version=rubric,
        imported_at=datetime.now(UTC).isoformat(timespec="seconds"),
        comments_in_file=len(parsed.comments) + len(parsed.failed),
        valid=sorted(valid),
        failed=[r.FailedComment(comment_id=c, problems=p) for c, p in sorted(failed.items())],
        positives=total,
    )
    reads = load_reads(root)
    if supersede is not None:
        if not r.SAFE_TOKEN.fullmatch(supersede):
            raise fail("Refused: --supersede takes a short label with no spaces", REFUSED)
        before = r.coverage(reads, s.set_id, unit, reader, s.comment_ids).valid
        file_comments = {*new.valid, *(f.comment_id for f in new.failed)}
        new.supersedes = sorted(c for c in file_comments if c in before)
        new.supersede_reason = supersede
    try:
        added = r.add_import(reads, new)
    except r.ReadError as err:
        raise fail(f"Refused, nothing recorded: {err}") from None
    if not added:
        typer.echo(f"Unchanged: this file (sha256 {sha}) is already imported for {unit}/{reader}")
    else:
        stored.parent.mkdir(parents=True, exist_ok=True)
        if not stored.exists():
            stored.write_text(body, encoding="utf-8")
        _write_atomic(reads_path(root), reads.model_dump_json(indent=2) + "\n")
        typer.echo(
            f"{unit}/{reader}: {new.comments_in_file} comments, {len(new.valid)} valid, "
            f"{len(new.failed)} failed; positives claim {total.claim}, "
            f"recommendation {total.recommendation}; sha256 {sha}"
        )
        for f in new.failed:
            typer.echo(f"  failed {f.comment_id}: {'; '.join(f.problems)}")
        if new.supersedes:
            typer.echo(f"  replaces the earlier valid read of: {', '.join(new.supersedes)}")
    cov = r.coverage(reads, s.set_id, unit, reader, s.comment_ids)
    typer.echo(
        f"{unit}/{reader} so far: {len(cov.valid)}/{len(s.comment_ids)} valid, "
        f"{len(cov.failing)} failing, {len(cov.missing)} not read"
    )
    again = cov.failed_after_reread()
    if again:
        typer.echo(f"Failed after a re-read (stop criterion 2): {', '.join(again)}")


def _write_atomic(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, path)


# --- validity runs (task 5.2, 5.3) ---

PILOT_NAME = "pilot"  # `<freeze-id>.pilot`: the four pilot sets together, smoke runs only


def _adapter(settings: Settings) -> ModelAdapter:
    """The Bedrock adapter, refused before any call when no AWS credentials resolve. Tests
    replace this function."""
    from evidence_mapper.runs.cli import CredentialsRefusal, _model_adapter

    try:
        return _model_adapter(settings)
    except CredentialsRefusal as err:
        raise fail(err, REFUSED) from None


def check_frozen(root: Path, set_id: str, *, clean: bool = False) -> None:
    """Scored commands run only on the frozen configuration (task 5.5); scored validity
    runs also need a clean working tree."""
    try:
        version = load_task_manifest(root, set_id).issue_list_version
        fz.check(root, set_id, version)
        if clean:
            fz.check_clean(git_info())
    except (fz.FreezeError, LimitsError, AnnotateError) as err:
        raise fail(err, REFUSED) from None


def validity_inputs(root: Path, set_id: str, unit: t.Unit, smoke: bool) -> v.RunInputs:
    """Guard, texts and grids for a validity run. Smoke runs take `<freeze-id>.pilot` (the
    23 pilot comments, grids built in memory); scored runs take a set with a committed grids
    file, checked against the rebuilt texts."""
    from evidence_mapper.runs.design import DesignRefusal, check_design

    freeze_id, _, name = set_id.rpartition(".")
    if smoke != (name == PILOT_NAME):
        raise fail(
            f"Refused: smoke runs take {freeze_id}.{PILOT_NAME} (the pilot comments), and only "
            "smoke runs do",
            REFUSED,
        )
    if smoke:
        sets = [load_set(root, f"{freeze_id}.{n}", smoke=True) for n in PILOT_SETS]
        ids = list(dict.fromkeys(c for s in sets for c in s.comment_ids))
        s = G0Set(sets[0].set_id, sets[0].index, ids)
        set_ids = tuple(x.set_id for x in sets)
    else:
        s = load_set(root, set_id)
        set_ids = (s.set_id,)
    try:
        freeze = load_freeze(root, s.index.manifest.freeze_id)
        selection = DevSelection(s.index.split_id, set_ids, tuple(s.comment_ids))
        tasks = dev_tasks(root, freeze, s.index, selection)
        design = check_design()
        issues = issue_list_for(root, load_task_manifest(root, s.set_id))
    except (AnnotateError, SplitInputError) as err:
        raise fail(err) from None
    except DesignRefusal as err:
        raise fail(err, REFUSED) from None
    grids_sha: str | None = None
    if smoke or unit == t.Unit.u1:
        grids = {b.record.comment_id: g.comment_grid(b) for b in tasks}
    else:
        path = grids_path(root, s.set_id)
        if not path.is_file():
            raise fail(f"No grids file at {path}: run `g0 grid {s.set_id}` first")
        gf = g.GridsFile.model_validate_json(path.read_text(encoding="utf-8"))
        problems = t.check_grids(tasks, gf)
        if problems:
            raise fail("Refused:\n  " + "\n  ".join(problems))
        grids = {c.comment_id: c for c in gf.comments}
        grids_sha = sha256_file(path)
    return v.RunInputs(
        data_dir=root,
        freeze=freeze,
        index=s.index,
        set_ids=set_ids,
        tasks=tasks,
        grids=grids,
        grids_sha256=grids_sha,
        rubric=rubric_info(),
        issues=issues,
        design=design,
    )


@g0_app.command("validity")
def validity_cmd(
    set_id: Annotated[
        str,
        typer.Argument(
            help="dev30's set ID for scored runs; <freeze-id>.pilot for smoke runs (--smoke)."
        ),
    ],
    unit: Annotated[t.Unit, typer.Option("--unit", help="u1, u2, u3 or u4.")],
    run: Annotated[
        int | None, typer.Option("--run", min=1, max=v.RUNS, help="Scored run number, 1 to 3.")
    ] = None,
    smoke: Annotated[
        bool, typer.Option("--smoke", help="Smoke-test a U2 to U4 prompt on the pilot comments.")
    ] = False,
    budget_usd: Annotated[
        Decimal | None,
        typer.Option("--budget-usd", help="Approved budget for this run (no default)."),
    ] = None,
    estimate_only: Annotated[
        bool, typer.Option("--estimate-only", help="Run every check and print the estimate only.")
    ] = False,
) -> None:
    """Qwen3 32B validity for one unit (gate.md V). Calls Bedrock unless --estimate-only.

    Prints the estimate first; refuses over --budget-usd, over what is left of G0's $5 or
    1,200 attempts, a repeated scored run, and scored runs before the freeze. Output stays in
    data/work/runs/; the terminal shows IDs, counts, tokens and cost."""
    root = data_dir()
    if smoke and unit == t.Unit.u1:
        raise fail("Refused: U1 has no smoke run (E1 is frozen as it is)", REFUSED)
    inputs = validity_inputs(root, set_id, unit, smoke)
    try:
        prompt = load_prompt(v.PROMPTS[unit])
        prices = load_prices(runs_manifest_dir(root) / PRICE_FILE)
        cap = load_limits(runs_manifest_dir(root) / LIMITS_FILE).cap(v.CAP_STAGE, v.MODEL_ID)
    except (PromptError, PriceError, LimitsError) as err:
        raise fail(err) from None
    planned = v.plan_calls(unit, inputs.tasks, inputs.grids, prompt, cap)
    est = cost_mod.estimate({v.MODEL_ID: planned}, prices, v.assumptions(unit))
    led = v.ledger(root)
    kind = "smoke (not scored)" if smoke else f"scored, run {run or '?'} of {v.RUNS}"
    typer.echo(
        f"{unit} {kind}: {len(inputs.tasks)} comments, prompt {prompt.prompt_id} "
        f"({prompt.sha256[:12]}), max output tokens {cap}"
    )
    typer.echo(cost_mod.format_estimate(est))
    typer.echo(f"worst case: {v.worst_case_attempts(planned)} attempts (every call retried twice)")
    if not smoke:
        typer.echo(f"{v.RUNS} runs: {v.RUNS * len(planned)} calls, est ${v.RUNS * est.total_usd}")
    typer.echo(
        f"G0 so far: ${cost_mod.usd(led.spent_usd)} of ${v.BUDGET_USD}, "
        f"{led.attempts} of {v.ATTEMPT_CEILING} attempts, {len(led.runs)} runs"
    )
    if estimate_only:
        typer.echo("estimate only: no call was made")
        return
    if not smoke:
        check_frozen(root, inputs.set_ids[0], clean=True)
        if run is None:
            raise fail("A scored run needs --run (1 to 3)")
    if budget_usd is None:
        raise fail(
            "Refused: a run needs --budget-usd (approved by the lead); no call was made", REFUSED
        )
    try:
        if not smoke:
            assert run is not None
            v.check_not_run(root, inputs.set_ids[0], unit, run)
        v.check_ceilings(root, est.total_usd, budget_usd)
    except v.ValidityRefusal as err:
        raise fail(f"Refused: {err}", REFUSED) from None
    adapter = _adapter(Settings())
    result = v.run_validity(
        inputs=inputs,
        unit=unit,
        run=None if smoke else run,
        adapter=adapter,
        prompt=prompt,
        cap=cap,
        prices=prices,
        spend=v.g0_spend(root, budget_usd, prices),
        estimated_usd=est.total_usd,
        git=git_info(),
    )
    tl = result.tally
    typer.echo(
        f"{result.run_id}: calls {tl.made}/{tl.planned} made, valid {tl.valid}/{tl.denominator}, "
        f"infrastructure errors {tl.infrastructure_errors}, invalid {tl.invalid_by or 0}, "
        f"cost ${result.measured_usd}"
    )
    if not tl.complete:
        typer.echo("INCOMPLETE: see the manifest's notes")


# --- the anchor page (task 6.1) ---


@g0_app.command("anchor")
def anchor_cmd(
    replace: Annotated[
        str | None,
        typer.Option(
            "--replace",
            help="An anchor comment the lead saw Claude or model output for: swap in the next "
            "one from the anchor order, log it and exit (gate.md stop criterion 3).",
        ),
    ] = None,
    port: Annotated[int, typer.Option("--port", help="Port (0: any free port).")] = 0,
    browser: Annotated[
        bool, typer.Option("--browser/--no-browser", help="Open the page in a browser.")
    ] = True,
) -> None:
    """The lead's anchor page (U2): label the anchor comments in data/manifests/g0/anchor.json
    on a local page. Every click is saved to data/work/g0/anchor/lead.json (gitignored).

    Refuses once any G0 scorecard exists, after the anchor has stopped, and on a configuration
    that differs from the freeze."""
    root = data_dir()
    apath = anchor_path(root)
    if not apath.is_file():
        raise fail(f"No anchor order at {apath}: run `g0 anchor-order` first")
    af = g.AnchorFile.model_validate_json(apath.read_text(encoding="utf-8"))
    s = load_set(root, af.set_id)
    outside = [c for c in (r.comment_id for r in af.order) if c not in s.comment_ids]
    if outside:
        raise fail(f"Refused: the anchor order names comments outside {s.set_id}", REFUSED)
    check_frozen(root, s.set_id)
    found = a.scorecards(g0_dir(root))
    if found:
        raise fail(
            f"Refused: a G0 scorecard exists ({found[0].name}); the anchor is labeled blind, "
            "before any scoring",
            REFUSED,
        )
    gpath = grids_path(root, s.set_id)
    if not gpath.is_file():
        raise fail(f"No grids file at {gpath}: run `g0 grid {s.set_id}` first")
    grids_sha = sha256_file(gpath)
    if grids_sha != af.grids_sha256:
        raise fail(f"Refused: {apath.name} was built from a different grids file", REFUSED)
    anchor_sha = sha256_file(apath)

    def load() -> a.LeadFile:
        return a.load_lead(root, af, anchor_sha, grids_sha)

    try:
        lead = load()
    except a.AnchorError as err:
        raise fail(err, REFUSED) from None
    if replace is not None:
        _anchor_replace(root, lead, af, replace)
        return
    if lead.stopped is not None:
        raise fail(
            f"Refused: the anchor stopped at {lead.stopped.at} ({lead.stopped.reason})", REFUSED
        )
    gf = g.GridsFile.model_validate_json(gpath.read_text(encoding="utf-8"))
    built = load_texts(root, s)
    problems = t.check_grids(built, gf)
    if problems:
        raise fail("Refused:\n  " + "\n  ".join(problems))
    tasks = {b.record.comment_id: b for b in built}
    grids = {c.comment_id: c for c in gf.comments}
    try:
        server = a.anchor_server(root, load, tasks, grids, port)
    except a.AnchorError as err:
        raise fail(err) from None
    p = a.progress(lead)
    typer.echo(
        f"Anchor: {p.total} comments, {a.anchor_sentences(lead, af)} grid sentences; "
        f"{p.done} done so far"
    )
    typer.echo("Anchor page (this machine only). Open this link if no browser opens:")
    typer.echo(server.url)
    typer.echo("Every click is saved. Press Ctrl+C here when you're done or taking a break.")
    if browser:
        import webbrowser

        webbrowser.open(server.url)
    try:
        server.httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.httpd.server_close()
    _anchor_summary(load())


def _anchor_replace(root: Path, lead: a.LeadFile, af: g.AnchorFile, comment_id: str) -> None:
    try:
        rep = a.replace(lead, af, comment_id)
    except a.AnchorStopped as err:
        if lead.stopped is not None:
            a.save_lead(root, lead)
        raise fail(err, REFUSED) from None
    except a.AnchorError as err:
        raise fail(err, REFUSED) from None
    a.save_lead(root, lead)
    typer.echo(
        f"Replaced {rep.replaced} with {rep.by} (replacement {len(lead.replacements)} of at most "
        f"{a.MAX_REPLACEMENTS}); the anchor now holds {rep.anchor_sentences} grid sentences"
    )
    typer.echo(f"Logged in {a.lead_path(root)}. Run `g0 anchor` to carry on labeling.")


def _anchor_summary(lead: a.LeadFile) -> None:
    p = a.progress(lead)
    typer.echo(
        f"Anchor page stopped: {p.done} of {p.total} comments done, {p.propositions} "
        f"propositions, {p.seconds_open / 60:.1f} min open in all"
    )
    for cid in lead.anchor:
        c = lead.comments.get(cid)
        mins = (c.seconds_open if c else 0.0) / 60
        typer.echo(f"  {cid}: {'done' if c and c.done else 'not done'}, {mins:.1f} min")
    if lead.replacements:
        typer.echo(f"Replacements: {len(lead.replacements)}")
    if a.complete(lead):
        typer.echo("The anchor is complete.")


@g0_app.command("freeze")
def freeze_cmd(set_id: SetArg) -> None:
    """Write data/manifests/g0/frozen.json (once, from a clean tree): the hashes, settings and
    scoring parameters every scored command checks. Committing it is the freeze."""
    root = data_dir()
    s = load_set(root, set_id)
    try:
        version = load_task_manifest(root, s.set_id).issue_list_version
        frozen = fz.make_freeze(fz.current_config(root, s.set_id, version), git_info())
        path = fz.write_freeze(root, frozen)
    except (fz.FreezeError, LimitsError, AnnotateError) as err:
        raise fail(err, REFUSED) from None
    typer.echo(f"Wrote {path}: {len(frozen.config.files)} files, commit {frozen.code_commit}")
    typer.echo(f"sha256 {sha256_file(path)}; commit it: this is the freeze")


# --- scoring (task 7.4) ---


def scorecard_path(root: Path) -> Path:
    return g0_dir(root) / "scorecard.json"


@dataclass
class _ReaderReads:
    reads: dict[str, r.CommentRead]  # comment ID -> its valid read
    failed_after_reread: list[str]
    labels_sha256: list[str]
    model_ids: list[str]


def _reader_reads(
    root: Path, reads: r.ReadsFile, s: G0Set, unit: t.Unit, reader: r.Reader, grids_sha: str
) -> _ReaderReads:
    """Every comment's valid read for one (unit, reader), from the kept labels files, each
    checked against its recorded hash. Refuses while any comment is unread, or failed and
    not yet re-read."""
    cov = r.coverage(reads, s.set_id, unit, reader, s.comment_ids)
    pending = sorted(c for c, n in cov.failing.items() if n < 2)
    if cov.missing or pending:
        raise fail(
            f"Refused: {unit}/{reader} isn't fully imported: {len(cov.missing)} comments not "
            f"read, {len(pending)} failed and awaiting their re-read",
            REFUSED,
        )
    imports = {
        i.labels_sha256: i
        for i in reads.imports
        if (i.set_id, i.unit, i.reader) == (s.set_id, unit, reader)
    }
    parsed: dict[str, r.Parsed] = {}
    out: dict[str, r.CommentRead] = {}
    for cid, sha in sorted(cov.valid.items()):
        imp = imports[sha]
        if imp.grids_sha256 is not None and imp.grids_sha256 != grids_sha:
            raise fail(f"Refused: a {unit}/{reader} read was made on another grids file", REFUSED)
        if sha not in parsed:
            path = root / imp.stored
            try:
                body = path.read_text(encoding="utf-8")
            except OSError:
                raise fail(f"Refused: the kept labels file {path} is missing", REFUSED) from None
            if hashlib.sha256(body.encode("utf-8")).hexdigest() != sha:
                raise fail(f"Refused: {path} differs from its recorded hash", REFUSED)
            parsed[sha] = r.parse(body, unit, s.set_id)
        out[cid] = parsed[sha].comments[cid]
    shas = sorted(set(cov.valid.values()))
    return _ReaderReads(
        reads=out,
        failed_after_reread=cov.failed_after_reread(),
        labels_sha256=shas,
        model_ids=sorted({imports[x].model_id for x in shas}),
    )


def _validity_runs(root: Path, set_id: str, unit: t.Unit) -> tuple[list[sc.ValidityRun], dict]:
    """The unit's scored runs on the set, from their committed manifests."""
    runs, hashes = [], {}
    for m in v.ledger(root).runs:
        if (
            m.phase != v.PHASE
            or m.stage != f"{v.STAGE_PREFIX}{unit}"
            or [x.id for x in m.inputs.sets] != [set_id]
        ):
            continue
        invalid: set[str] | None = None
        outputs = v.run_work_dir(root, m.run_id) / "g0-outputs.json"
        if outputs.is_file():
            calls = json.loads(outputs.read_text(encoding="utf-8"))["calls"]
            invalid = {
                c["call_id"]
                for c in calls
                if c["called"] and not c["valid"] and c["error"] not in v.INFRA_ERRORS
            }
        c = m.counts
        runs.append(
            sc.ValidityRun(
                run_id=m.run_id,
                complete=bool(c.get("complete", 0)),
                valid=c.get("validity_numerator", 0),
                denominator=c.get("validity_denominator", 0),
                infrastructure_errors=c.get("infrastructure_errors", 0),
                invalid_by={k[8:]: n for k, n in c.items() if k.startswith("invalid_")},
                invalid_calls=invalid,
            )
        )
        hashes[m.run_id] = sha256_file(runs_manifest_dir(root) / f"{m.run_id}.json")
    return runs, hashes


def _adjudicated(root: Path, set_id: str) -> tuple[list[Occurrence] | None, str | None]:
    """The set's adjudicated pass 1 occurrences, checked against the committed summary's
    hash; (None, None) if the set has none."""
    from evidence_mapper.annotate import adjudicate as adj

    path = adj.adjudicated_path(root, set_id, "occurrences")
    if not path.is_file():
        return None, None
    summary = adj.summary_path(root, set_id)
    if not summary.is_file():
        raise fail(f"Refused: {path} has no committed summary to check it against", REFUSED)
    want = json.loads(summary.read_text(encoding="utf-8"))["adjudicated_sha256"]
    digest = sha256_file(path)
    if want.get(path.name) != digest:
        raise fail(f"Refused: {path.name} differs from the committed adjudication hash", REFUSED)
    return adj.load_adjudicated_occurrences(root, set_id), digest


@g0_app.command("score")
def score_cmd(set_id: SetArg) -> None:
    """Score G0 (gate.md): A, V and G per unit, R1 to R3, and the decision rule, into
    data/manifests/g0/scorecard.json (written once, never overwritten; no text).

    Refuses before the anchor is complete (or stopped), while any read is missing or awaits
    its re-read, and on a configuration that differs from the freeze."""
    from evidence_mapper.runs.e1 import LONG_LETTERS

    root = data_dir()
    s = load_set(root, set_id)
    check_frozen(root, s.set_id)
    frozen = fz.load_freeze(root)
    out_path = scorecard_path(root)
    if out_path.exists():
        raise fail(f"Refused: {out_path} exists; the G0 scorecard is never overwritten", REFUSED)

    # The anchor first: no result exists before the lead has labeled.
    apath, gpath = anchor_path(root), grids_path(root, s.set_id)
    af = g.AnchorFile.model_validate_json(apath.read_text(encoding="utf-8"))
    if af.set_id != s.set_id:
        raise fail(f"Refused: the anchor is for {af.set_id}, not {s.set_id}", REFUSED)
    anchor_sha, grids_sha = sha256_file(apath), sha256_file(gpath)
    lpath = a.lead_path(root)
    if not lpath.is_file():
        raise fail("Refused: the anchor isn't labeled yet (no lead.json); run `g0 anchor`", REFUSED)
    try:
        lead = a.load_lead(root, af, anchor_sha, grids_sha)
    except a.AnchorError as err:
        raise fail(err, REFUSED) from None
    if not a.complete(lead) and lead.stopped is None:
        p = a.progress(lead)
        raise fail(
            f"Refused: the anchor isn't complete ({p.done} of {p.total} comments done); "
            "G0 is scored only after the lead has labeled",
            REFUSED,
        )

    gf = g.GridsFile.model_validate_json(gpath.read_text(encoding="utf-8"))
    grids = {c.comment_id: c for c in gf.comments}
    reads = load_reads(root)
    per: dict[tuple[t.Unit, r.Reader], _ReaderReads] = {
        (u, rd): _reader_reads(root, reads, s, u, rd, grids_sha) for u in t.Unit for rd in r.Reader
    }

    # U1: occurrences from the kept quotes, and the page texts AM-02 matches on (memory only).
    u1: dict[str, dict[str, list[Occurrence]]] = {}
    for rd in r.Reader:
        convert, _ = _u1_occurrences(root, s, rd)
        u1[str(rd)] = {}
        for cid, read in per[(t.Unit.u1, rd)].reads.items():
            assert isinstance(read, LabelComment)
            u1[str(rd)][cid] = convert(read)
    freeze = load_freeze(root, s.index.manifest.freeze_id)
    pages = {cid: page_texts(freeze, cid) for cid in s.comment_ids}

    grid_reads: dict[t.Unit, dict[str, dict[str, sc.Counts]]] = {}
    labels: dict[t.Unit, dict[str, dict[str, dict[str, sc.Label]]]] = {}
    for u in (t.Unit.u2, t.Unit.u3, t.Unit.u4):
        grid_reads[u], labels[u] = {}, {}
        for rd in r.Reader:
            got = per[(u, rd)].reads
            grid_reads[u][str(rd)] = {c: r.positives(x, u) for c, x in got.items()}
            if u != t.Unit.u2:
                labels[u][str(rd)] = {
                    c: dict(x.labels) for c, x in got.items() if isinstance(x, r.LabelledComment)
                }

    runs: dict[t.Unit, list[sc.ValidityRun]] = {}
    run_hashes: dict[str, str] = {}
    for u in t.Unit:
        runs[u], h = _validity_runs(root, s.set_id, u)
        run_hashes |= h
    adjudicated, adj_sha = _adjudicated(root, s.set_id)
    records = {rec.comment_id: rec for rec in load_task_manifest(root, s.set_id).tasks}

    sp = frozen.config.scoring
    inputs = sc.ScoreInputs(
        set_id=s.set_id,
        comments=list(s.comment_ids),
        grids=grids,
        grid_reads=grid_reads,
        labels=labels,
        u1=u1,
        pages=pages,
        failed_after_reread={
            u: {str(rd): per[(u, rd)].failed_after_reread for rd in r.Reader} for u in t.Unit
        },
        lead_anchor=list(lead.anchor),
        lead_propositions={
            c: [(q.sentence, q.kind) for q in lead.labels(c).propositions] for c in lead.anchor
        },
        lead_stopped=lead.stopped is not None,
        lead_minutes=a.progress(lead).seconds_open / 60,
        replacements=len(lead.replacements),
        runs=runs,
        adjudicated=adjudicated,
        records=records,
        long_letters=list(LONG_LETTERS),
        b=int(sp["bootstrap_b"]),
        seed=int(sp["bootstrap_seed"]),
        permutations=int(sp["shuffle_permutations"]),
        shuffle_seed=int(sp["shuffle_seed"]),
    )
    hashes = {
        "frozen": sha256_file(fz.frozen_path(root)),
        "grids": grids_sha,
        "anchor_order": anchor_sha,
        "lead": sha256_file(lpath),
        "reads": sha256_file(reads_path(root)),
    }
    if adj_sha:
        hashes["adjudicated_occurrences"] = adj_sha
    git = git_info()
    card = sc.build_scorecard(
        inputs,
        created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        code_commit=git.code_commit,
        worktree_clean=git.worktree_clean,
        inputs=hashes,
        labels_files={f"{u}/{rd}": x.labels_sha256 for (u, rd), x in per.items()},
        run_manifests=dict(sorted(run_hashes.items())),
        reader_models={f"{u}/{rd}": x.model_ids for (u, rd), x in per.items()},
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("x", encoding="utf-8") as f:
        f.write(card.model_dump_json(indent=2) + "\n")
    typer.echo(f"Wrote {out_path} (sha256 {sha256_file(out_path)})")
    _score_summary(card)


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def _score_summary(card: sc.Scorecard) -> None:
    for am, vm, gm, ur in zip(card.agreement, card.validity, card.gap, card.units, strict=True):
        iv = am.interval
        typer.echo(
            f"{am.unit}: A {am.f1.x}/{am.f1.n} = {_pct(am.f1.value)} "
            f"[{_pct(iv.low if iv else None)}, {_pct(iv.high if iv else None)}] {am.status}; "
            f"V {vm.valid.x}/{vm.valid.n} {vm.status}; "
            f"G {_pct(gm.gap.lead_mean if gm.gap else None)} vs "
            f"{_pct(gm.gap.a_b.value if gm.gap else None)} {gm.status}; "
            f"clears {'yes' if ur.clears else 'no'}"
        )
    typer.echo(f"Finest unit clearing A, V and G: {card.finest_clearing_unit or 'none'}")
