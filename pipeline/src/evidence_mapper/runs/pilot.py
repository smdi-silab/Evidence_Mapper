"""The pilot check (spec 007 FR-16, AC-11; plan R9 and amendment 7; task T27).

After the step 5 freeze, the frozen configuration runs once on the 23 task 10 pilot comments
(sets `task10` to `task10d`: all dev, none in dev30) and is scored. The result is reported
and never changes the freeze (R9): the check writes run manifests, a committed summary
(`pilot-<name>.json`: IDs, hashes, counts and cost, no scores) and gitignored reports. It
never writes `selections.json` or a frozen file.

**What runs (amendment 7, the lead, 2026-12-10, before the run).** E1 on the 23 comments;
P1 and P2 on the sets' agreed labeled group pairs, from gold occurrence text as on dev30. No
W, Q or challenge set: FR-16 scores no canonicalization, and the challenge set is already
scored on dev.

**What is scored (FR-16).** Extraction (AM-02) and kind accuracy against the sets'
adjudicated pass 1 occurrences, span verification, schema validity, and pair labels. Nothing
that depends on the issue list: E1's issue field is produced but not scored.

**Pair-label target (amendment 7).** The sets have no adjudicated pass 3 labels, only
claude-opus and claude-sonnet. The target is the pairs where the two give the same label
(subtype not compared, as in scoring); the others aren't called and are counted in the
summary. *Assumption, not measured:* the agreed subset is easier than the whole.

**AC-11.** Before any comment is read, the command builds the configuration it would run with
from the code and files (`live_draft`: output caps, reasoning effort, temperature, seed,
every version constant, the embedding pin) and refuses unless it matches the frozen file
(`freeze.check_config`); loading the frozen file re-hashes every listed file (AC-8). Before
any call, `check_used_files` refuses unless the prompt, price, output-limit, issue-list and
rubric files actually loaded have the frozen hashes. Settings the pilot doesn't exercise
(τ_eq, τ_r, K, M, lexicon) are taken from the freeze.

**Once.** The check refuses if `pilot-<name>.json` or any `pilot`-phase run manifest already
exists. A second run is the lead's decision.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from evidence_mapper import __version__
from evidence_mapper.acquisition.text import NORMALIZATION
from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.inputs import set_id as make_set_id
from evidence_mapper.annotate.models import PairLabel
from evidence_mapper.annotate.tasks import load_task_manifest
from evidence_mapper.canonicalization import embed_cluster, merge, pairwise, whole_list
from evidence_mapper.classification import pair_prompt, rules, scope_check
from evidence_mapper.evaluation.pairs import MACRO_MIN_GOLD
from evidence_mapper.extraction import baseline as baseline_ex
from evidence_mapper.extraction import chunk, spans
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.client import ModelAdapter, ModelRequest
from evidence_mapper.models.limits import OutputLimits
from evidence_mapper.models.prices import PriceFile, runs_manifest_dir
from evidence_mapper.models.prompts import Prompt
from evidence_mapper.retrieval import embed
from evidence_mapper.runs import canon, e1
from evidence_mapper.runs import pairs as pairs_mod
from evidence_mapper.runs import plan as plan_mod
from evidence_mapper.runs.baseline import DevContext, load_pass3
from evidence_mapper.runs.dev_items import DevGold
from evidence_mapper.runs.freeze import (
    ChosenValue,
    FreezeDraft,
    FreezeError,
    FrozenConfig,
    check_config,
    frozen_path,
    load_frozen,
)
from evidence_mapper.split.manifest import GitInfo, git_info
from evidence_mapper.split.text import sha256_file

PHASE = e1.PILOT_PHASE
PILOT_SETS = ("task10", "task10b", "task10c", "task10d")
EXCLUDED_SET = "dev30"  # FR-16: the pilot comments are none of dev30's
PAIR_ANNOTATORS = ("claude-opus", "claude-sonnet")
PAIR_TARGET = "agreed:" + "+".join(PAIR_ANNOTATORS)
STAGES = ("e1", "p1", "p2")
CAPPED_STAGES = ("e1", "w", "q", "p1", "p2")  # every stage the freeze records a cap for
SUMMARY_PREFIX = "pilot-"


class PilotRefusal(AnnotateError):
    """The pilot check can't run as frozen. Nothing was called."""


# AC-11: the configuration the code would run with


def _one(name: str, values: dict[str, str]) -> str:
    """The single value every module agrees on, or a value no freeze holds."""
    distinct = set(values.values())
    if len(distinct) == 1:
        return distinct.pop()
    return f"mixed {name}: " + ", ".join(f"{k}={v}" for k, v in sorted(values.items()))


def live_draft(frozen: FreezeDraft, limits: OutputLimits) -> FreezeDraft:
    """The configuration as the code and files stand now. Choices come from the freeze (they
    are what the check runs); everything the code fixes is read from the code, so a change
    since the freeze makes `check_config` refuse."""
    model = frozen.model_id.value
    request_defaults = ModelRequest.model_fields
    seed = request_defaults["seed"].default
    parameters: dict[str, float | int | str | None] = {
        f"max_output_tokens.{s}": limits.cap(s, model) for s in CAPPED_STAGES
    }
    parameters.update(
        reasoning_effort=_one(
            "reasoning effort",
            {
                "e1": e1.REASONING_EFFORT,
                "w": whole_list.REASONING_EFFORT,
                "q": pairwise.REASONING_EFFORT,
                "p": pair_prompt.REASONING_EFFORT,
            },
        ),
        seed=seed if seed is not None else "unsupported",
        temperature=request_defaults["temperature"].default,
    )
    return FreezeDraft(
        model_id=ChosenValue(value=model),
        parameters=parameters,
        prompts={r: ChosenValue(value=c.value) for r, c in frozen.prompts.items()},
        settings={k: ChosenValue(value=c.value) for k, c in frozen.settings.items()},
        seeds=dict(frozen.seeds),
        embedding={
            "embed_text": canon.EMBED_TEXT,
            "model_id": embed.MODEL_NAME,
            "revision": embed.MODEL_REVISION,
        },
        versions={
            "boilerplate": baseline_ex.BOILERPLATE_VERSION,
            "chunk_max_chars": str(chunk.MAX_CHARS),
            "chunker": chunk.CHUNKER_VERSION,
            "cue_matcher": baseline_ex.MATCHER_VERSION,
            "linkage": embed_cluster.LINKAGE,
            "merge": merge.MERGE_VERSION,
            "min_tokens": str(baseline_ex.MIN_TOKENS),
            "normalization": NORMALIZATION,
            "pairs": pairs_mod.PAIRS_VERSION,
            "pairwise": pairwise.PAIRWISE_VERSION,
            "pass3_target": pairs_mod.DEFAULT_TARGET,
            "rules": rules.RULES_VERSION,
            "scope_check": scope_check.SCOPE_CHECK_VERSION,
            "segmenter": baseline_ex.SEGMENTER_VERSION,
            "span_verifier": spans.SPAN_VERIFIER_VERSION,
            "whole_list": whole_list.WHOLE_LIST_VERSION,
        },
        files=dict(frozen.files),
    )


def check_frozen(data_dir: Path, name: str, limits: OutputLimits, root: Path) -> FrozenConfig:
    """AC-8 and AC-11: the frozen file holds, and the live configuration matches it."""
    frozen = load_frozen(data_dir, name, root=root)
    try:
        draft = live_draft(frozen.draft, limits)
    except Exception as err:  # e.g. no cap for the frozen model
        raise FreezeError(f"The configuration differs from frozen {name}; refused: {err}") from None
    check_config(data_dir, name, draft, root=root)
    return frozen


def check_used_files(frozen: FrozenConfig, used: dict[str, str]) -> None:
    """Refuse unless every file the run loaded (role -> SHA-256) has its frozen hash."""
    hashes = {f.role: f.sha256 for f in frozen.files}
    problems = [
        f"{role}: loaded sha256 {sha[:12]}, frozen {hashes.get(role, 'none')[:12]}"
        for role, sha in sorted(used.items())
        if hashes.get(role) != sha
    ]
    if problems:
        raise FreezeError(
            f"Files loaded for the pilot differ from frozen {frozen.name}; refused:\n"
            + "\n".join(f"  {p}" for p in problems)
        )


def summary_path(data_dir: Path, name: str) -> Path:
    return runs_manifest_dir(data_dir) / f"{SUMMARY_PREFIX}{name}.json"


def check_not_run(data_dir: Path, name: str) -> None:
    """Once (FR-16): refuse if a pilot summary or any pilot-phase run manifest exists."""
    runs_dir = runs_manifest_dir(data_dir)
    found = []
    if summary_path(data_dir, name).exists():
        found.append(summary_path(data_dir, name).name)
    for path in sorted(runs_dir.glob("run-*.json")):
        if json.loads(path.read_text(encoding="utf-8")).get("phase") == PHASE:
            found.append(path.name)
    if found:
        raise PilotRefusal(
            "The pilot check has already run (FR-16 runs it once); a second run is the lead's "
            "decision. Found:\n" + "\n".join(f"  {f}" for f in found)
        )


def check_sets(data_dir: Path, freeze_id: str) -> None:
    """FR-16: none of the pilot comments is in dev30."""
    pilot = {
        t.comment_id
        for name in PILOT_SETS
        for t in load_task_manifest(data_dir, make_set_id(freeze_id, name)).tasks
    }
    excluded = load_task_manifest(data_dir, make_set_id(freeze_id, EXCLUDED_SET))
    dev30 = {t.comment_id for t in excluded.tasks}
    both = sorted(pilot & dev30)
    if both:
        raise PilotRefusal(f"Pilot comments also in {EXCLUDED_SET}: {', '.join(both)}")


# Inputs


def merge_gold(golds: list[DevGold], set_id: str) -> DevGold:
    """The sets' gold as one, in memory (E1 scoring reads its occurrences)."""
    occurrences = {k: v for g in golds for k, v in g.occurrences.items()}
    if len(occurrences) != sum(len(g.occurrences) for g in golds):
        raise PilotRefusal("An occurrence ID appears in more than one pilot set")
    first = golds[0]
    return DevGold(
        set_id=set_id,
        occurrences=occurrences,
        groups=first.groups.model_copy(
            update={"set_id": set_id, "groups": [x for g in golds for x in g.groups.groups]}
        ),
        pairs=first.pairs.model_copy(
            update={"set_id": set_id, "pairs": [x for g in golds for x in g.pairs.pairs]}
        ),
        quotes={k: v for g in golds for k, v in g.quotes.items()},
    )


@dataclass
class PilotPairs:
    inputs: pairs_mod.PairsInputs
    labeled: int  # labeled group pairs in the sets
    disagreed: int  # not called: the two label sets differ


def pilot_pairs(data_dir: Path, golds: list[DevGold]) -> PilotPairs:
    """The agreed labeled group pairs (amendment 7), as P1 and P2 inputs."""
    dev: list[pair_prompt.PairInput] = []
    gold: dict[str, PairLabel] = {}
    kept: list[tuple[str, set[str]]] = []  # pair ID -> comments its groups touch
    labeled = disagreed = 0
    for g in golds:
        want = {p.pair_id for p in g.pairs.pairs}
        labels: list[dict[str, PairLabel]] = []
        for annotator in PAIR_ANNOTATORS:
            got = {r.pair_id: r.label for r in load_pass3(data_dir, g.set_id, annotator)}
            if set(got) != want:
                raise PilotRefusal(f"{annotator}'s labels don't cover exactly {g.set_id}'s pairs")
            labels.append(got)
        comments = {
            grp.group_id or "": {g.occurrences[m].comment_id for m in grp.members}
            for grp in g.groups.groups
        }
        for p in g.pairs.pairs:
            labeled += 1
            first, *rest = (lab[p.pair_id] for lab in labels)
            if any(x != first for x in rest):
                disagreed += 1
                continue
            gold[p.pair_id] = first
            dev.append(
                pair_prompt.PairInput(p.pair_id, g.group_item(p.a, "A"), g.group_item(p.b, "B"))
            )
            kept.append((p.pair_id, comments[p.a] | comments[p.b]))
    counts = Counter(gold.values())
    macro = {lab for lab, n in counts.items() if n >= MACRO_MIN_GOLD}
    units: Counter[str] = Counter()
    for pid, touched in kept:
        if gold[pid] in macro:
            units.update(touched)
    inputs = pairs_mod.PairsInputs(
        dev=dev,
        cases=[],
        gold=gold,
        case_gold={},
        injection=frozenset(),
        units=dict(units),
        n_macro=sum(n for lab, n in counts.items() if lab in macro),
        target=PAIR_TARGET,
        challenge=None,
    )
    return PilotPairs(inputs, labeled, disagreed)


# Estimate


@dataclass
class PilotPlan:
    frozen: FrozenConfig
    model_id: str
    prompts: dict[str, Prompt]  # stage -> prompt
    caps: dict[str, int]  # stage -> max output tokens
    pairs: PilotPairs
    prices: PriceFile
    estimate: cost_mod.Estimate


def plan(
    ctx: DevContext,
    frozen: FrozenConfig,
    prompts: dict[str, Prompt],
    limits: OutputLimits,
    pairs: PilotPairs,
    prices: PriceFile,
) -> PilotPlan:
    model = frozen.draft.model_id.value
    caps = {s: limits.cap(s, model) for s in STAGES}
    calls = plan_mod.plan_e1(ctx.tasks, prompts["e1"], caps["e1"])
    for s in ("p1", "p2"):
        calls += pairs_mod.plan_prompt(pairs.inputs, prompts[s], model, caps[s])
    assumptions = {
        **plan_mod.e1_assumptions(),
        **pairs_mod.assumptions(),
        "calls": "E1: one per chunk; P1 and P2: one per agreed labeled pair (no challenge set)",
    }
    est = cost_mod.estimate({model: calls}, prices, assumptions)
    return PilotPlan(frozen, model, prompts, caps, pairs, prices, est)


# Run


class PilotSummary(BaseModel):
    """Committed: IDs, hashes, counts and cost. No scores (FR-12)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    frozen: str
    frozen_sha256: str
    created_at: str
    tool_version: str
    code_commit: str | None
    worktree_clean: bool | None
    model_id: str
    sets: list[str]
    comments: int
    pair_target: str
    labeled_pairs: int
    agreed_pairs: int
    disagreed_pairs: int
    run_ids: dict[str, str]  # stage -> run ID
    reports: dict[str, dict[str, str]]  # run ID -> report name -> SHA-256
    complete: bool
    budget_usd: Decimal
    estimated_usd: Decimal
    measured_usd: Decimal
    notes: str


@dataclass
class StageResult:
    stage: str
    run_id: str
    calls: int
    not_called: int
    input_tokens: int
    output_tokens: int
    measured_usd: Decimal
    report_hashes: dict[str, str]


def run(
    *,
    ctx: DevContext,
    p: PilotPlan,
    adapter: ModelAdapter,
    budget_usd: Decimal,
    git: GitInfo | None = None,
    now: datetime | None = None,
) -> tuple[Path, PilotSummary, list[StageResult]]:
    """E1, then P1, then P2, under one approved budget; then the committed summary."""
    data_dir = ctx.data_dir
    check_not_run(data_dir, p.frozen.name)
    git = git or git_info()  # once, before any manifest of this invocation is written
    frozen_file = frozen_path(data_dir, p.frozen.name)
    frozen_sha = sha256_file(frozen_file)
    extra = {"frozen_config": p.frozen.name, "frozen_sha256": frozen_sha}
    spend = e1.Spend(budget_usd=budget_usd, prices=p.prices)
    by_stage = {line.stage: line.cost_usd for line in p.estimate.lines}
    results: list[StageResult] = []
    r1 = e1.run_model(
        ctx=ctx,
        adapter=adapter,
        model_id=p.model_id,
        cap=p.caps["e1"],
        prompt=p.prompts["e1"],
        prices=p.prices,
        spend=spend,
        phase=PHASE,
        estimated_usd=by_stage.get("e1", Decimal(0)),
        git=git,
        extra_versions=extra,
    )
    results.append(
        StageResult(
            "e1",
            r1.run_id,
            len(r1.records),
            r1.not_called,
            sum(x.input_tokens for x in r1.records),
            sum(x.output_tokens for x in r1.records),
            r1.measured_usd,
            r1.report_hashes,
        )
    )
    complete = r1.not_called == 0 and not any(x.error in e1.INFRA_ERRORS for x in r1.records)
    for s in ("p1", "p2"):
        r = pairs_mod.run_prompt(
            ctx=ctx,
            adapter=adapter,
            model_id=p.model_id,
            cap=p.caps[s],
            prompt=p.prompts[s],
            prices=p.prices,
            spend=spend,
            estimated_usd=by_stage.get(s, Decimal(0)),
            inp=p.pairs.inputs,
            git=git,
            phase=PHASE,
            extra_versions=extra,
        )
        results.append(
            StageResult(
                s,
                r.run_id,
                len(r.records),
                r.not_called,
                sum(x.input_tokens for x in r.records),
                sum(x.output_tokens for x in r.records),
                r.measured_usd,
                r.report_hashes,
            )
        )
        complete = complete and r.not_called == 0
        complete = complete and not any(x.error in e1.INFRA_ERRORS for x in r.records)
    summary = PilotSummary(
        name=p.frozen.name,
        frozen=frozen_file.name,
        frozen_sha256=frozen_sha,
        created_at=(now or datetime.now(UTC)).astimezone(UTC).isoformat(),
        tool_version=__version__,
        code_commit=git.code_commit,
        worktree_clean=git.worktree_clean,
        model_id=p.model_id,
        sets=list(ctx.selection.set_ids),
        comments=len(ctx.selection.comment_ids),
        pair_target=PAIR_TARGET,
        labeled_pairs=p.pairs.labeled,
        agreed_pairs=len(p.pairs.inputs.dev),
        disagreed_pairs=p.pairs.disagreed,
        run_ids={r.stage: r.run_id for r in results},
        reports={r.run_id: r.report_hashes for r in results},
        complete=complete,
        budget_usd=budget_usd,
        estimated_usd=p.estimate.total_usd,
        measured_usd=sum((r.measured_usd for r in results), Decimal(0)),
        notes=(
            "FR-16 pilot check of the frozen configuration (plan amendment 7): E1 on the pilot "
            "comments; P1 and P2 on the labeled group pairs where claude-opus and "
            "claude-sonnet agree. Reported, never used to change the freeze (R9). Scores are "
            "in the gitignored reports named here. Development only; never gate results."
        ),
    )
    out = summary_path(data_dir, p.frozen.name)
    with out.open("x", encoding="utf-8") as f:
        f.write(json.dumps(summary.model_dump(mode="json"), indent=2, sort_keys=True) + "\n")
    return out, summary, results
