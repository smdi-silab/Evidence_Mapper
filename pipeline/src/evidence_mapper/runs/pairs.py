"""P1 and P2 runs on dev30's labeled group pairs and the challenge set (spec 007 FR-11,
FR-12, FR-14; plan R2; task T25).

`run_prompt` runs one pair prompt (P1 for B, P2 for C) on the chosen model over every
labeled group pair of the dev set and every challenge case, and scores the labels. `run
pairs` runs P1 and P2 of the same version in one invocation under one approved budget
(plan R2: "P1 and P2 are revised together"), one run manifest each.

**Readings fixed before any scored run (2026-12-10).**
- **Inputs.** Each labeled group pair is shown as blocks A (the pair's `a` group) and B
  (its `b` group), each group as its members' quotes in member order (`DevGold.group_item`,
  as pass 3 showed it, and as the T16 smoke input rule). P1 sees quotes only; P2 adds the
  scope fields (`models.items`). Each challenge case is shown as its sides A and B.
- **Target.** Pair labels come from the `adjudicated` pass 3 target (plan amendment 6), the
  same target as R5 and R7. Counts are raw: the strata weights of `pairs.json` aren't
  applied (as R5 and `evaluation.pairs`).
- **R2 scores P2's raw label.** The keep decision uses P2 (plan R2), and it scores the
  label the prompt returned, before C's scope check: the check is fixed code that doesn't
  change between prompt versions, so the raw label isolates the prompt. The checked label is
  scored beside it, for the report only. P1 is scored the same way and is reported, never
  used to choose (it's the scope ablation's arm, design §5.2 item 1).
- **Deciding metric:** macro F1 over the labels with ≥ 30 gold pairs in the set
  (`evaluation.pairs`). Its raw denominator n is the number of gold pairs carrying those
  labels. **Units are comments, as R5:** each such pair counts once under each distinct
  comment its two groups touch, so the unit counts can sum to more than n.
- **Guards.** False `DIRECT_CONFLICT` predictions on the dev pairs (`no_rise`); challenge
  cases correct (`no_drop`), where a case is correct when the predicted label equals the
  case's label (subtype, dimension and reason aren't compared). Prompt-injection cases count
  in that total and are also reported separately (FR-14, SP-02).
- **A failed call** (schema-invalid after ≤ 2 retries) gives no label and is scored as
  wrong, never as `UNRELATED` (T22). Schema validity = schema-valid calls ÷ calls, over the
  dev pairs and the challenge cases together; with no floor in R2's table, it is used only by
  the thin-evidence format-only path.
- P1 and P2 run only on the model of the latest R1 selection, and both prompts must have the
  same version. Budget stop and infrastructure errors as in `run e1`, with one budget shared
  by the two prompts: no call when measured spend plus one attempt at the full cap would pass
  it; after a `transport` or `throttled` error no further call is made in that prompt's run.
  A run with either is incomplete: recorded, no options.

Model output goes only to the gitignored work dir (labels and attempt notes by pair or case
ID, no text); the terminal and the committed manifest hold IDs, counts, tokens and cost
(FR-12; SP-01).
"""

from __future__ import annotations

import json
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from evidence_mapper import __version__
from evidence_mapper.annotate import pass3_adjudicate
from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.models import PairLabel
from evidence_mapper.classification import pair_prompt, scope_check
from evidence_mapper.evaluation.challenge import ChallengeSet
from evidence_mapper.evaluation.pairs import MACRO_MIN_GOLD, score_pairs
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.client import CallRecord, ModelAdapter, ModelClient
from evidence_mapper.models.prices import PriceFile
from evidence_mapper.models.prompts import Prompt
from evidence_mapper.runs.baseline import DevContext, load_pass3
from evidence_mapper.runs.canon import Hooks, _tokens_in
from evidence_mapper.runs.e1 import INFRA_ERRORS, Spend
from evidence_mapper.runs.manifest import (
    CodeInfo,
    CostInfo,
    Hashed,
    ModelInfo,
    RunManifest,
    Timings,
    call_stats,
    inputs_for,
    make_run_id,
    run_work_dir,
    write_call_records,
    write_manifest,
)
from evidence_mapper.runs.report import attach_reports, write_report
from evidence_mapper.runs.select import Guard, Metric, OptionScores
from evidence_mapper.split.manifest import GitInfo, git_info

PHASE = "phase5"
STAGES = ("p1", "p2")
VARIANTS = {"p1": "B", "p2": "C"}
DEFAULT_TARGET = pass3_adjudicate.ANNOTATOR
PAIRS_VERSION = "pairs-v1"

# Output-token assumptions for the estimate: the T16 smoke calls' largest single attempt
# across the three models (output-limits.v1.json).
OUTPUT_TOKENS = {"p1": 179, "p2": 147}


# Inputs


@dataclass
class PairsInputs:
    dev: list[pair_prompt.PairInput]  # dev30's labeled group pairs, in pairs.json order
    cases: list[pair_prompt.PairInput]  # challenge cases, in file order
    gold: dict[str, PairLabel]  # pair ID -> target label
    case_gold: dict[str, PairLabel]  # case ID -> case label
    injection: frozenset[str]  # case IDs of prompt-injection cases
    units: dict[str, int]  # comment ID -> macro-label gold pairs it touches
    n_macro: int  # gold pairs carrying a macro label
    target: str
    challenge: Hashed | None  # None: no challenge set (the pilot check, FR-16)

    @property
    def all(self) -> list[pair_prompt.PairInput]:
        return [*self.dev, *self.cases]


def pairs_inputs(
    ctx: DevContext, challenge: ChallengeSet, target: str = DEFAULT_TARGET
) -> PairsInputs:
    gold = ctx.gold
    records = (
        pass3_adjudicate.load_target(ctx.data_dir, gold.set_id)
        if target == pass3_adjudicate.ANNOTATOR
        else load_pass3(ctx.data_dir, gold.set_id, target)
    )
    labels = {r.pair_id: r.label for r in records}
    if set(labels) != {p.pair_id for p in gold.pairs.pairs}:
        raise AnnotateError(f"{target}'s labels don't cover exactly the set's pairs")
    dev = [
        pair_prompt.PairInput(p.pair_id, gold.group_item(p.a, "A"), gold.group_item(p.b, "B"))
        for p in gold.pairs.pairs
    ]
    cases = []
    for case in challenge.cases:
        a, b = challenge.items(case)
        cases.append(pair_prompt.PairInput(case.case_id, a, b))
    overlap = {p.pair_id for p in dev} & {c.pair_id for c in cases}
    if overlap:
        raise AnnotateError(f"challenge case IDs reuse pair IDs: {sorted(overlap)}")
    counts = Counter(lab for lab in labels.values())
    macro = {lab for lab, n in counts.items() if n >= MACRO_MIN_GOLD}
    group_comments = {
        g.group_id or "": {gold.occurrences[m].comment_id for m in g.members}
        for g in gold.groups.groups
    }
    units: Counter[str] = Counter()
    for p in gold.pairs.pairs:
        if labels[p.pair_id] in macro:
            units.update(group_comments[p.a] | group_comments[p.b])
    return PairsInputs(
        dev=dev,
        cases=cases,
        gold=labels,
        case_gold={c.case_id: c.label for c in challenge.cases},
        injection=frozenset(c.case_id for c in challenge.cases if c.category == "injection"),
        units=dict(units),
        n_macro=sum(n for lab, n in counts.items() if lab in macro),
        target=target,
        challenge=Hashed(id=challenge.challenge_id, sha256=challenge.sha256),
    )


# Estimates


def plan_prompt(
    inp: PairsInputs, prompt: Prompt, model_id: str, cap: int
) -> list[cost_mod.PlannedCall]:
    stage = pair_prompt.view_of(prompt)
    return [
        cost_mod.PlannedCall(
            stage=stage,
            input_tokens=_tokens_in(pair_prompt.request_for(model_id, prompt, p.a, p.b, cap)),
            output_tokens=min(cap, OUTPUT_TOKENS[stage]),
        )
        for p in inp.all
    ]


def assumptions() -> dict[str, str]:
    return {
        "retries": "not included (reserve)",
        "output_tokens": (
            f"P1 {OUTPUT_TOKENS['p1']}, P2 {OUTPUT_TOKENS['p2']} per call (T16 smoke: largest "
            "attempt across models)"
        ),
        "calls": "one per labeled dev pair plus one per challenge case, per prompt",
    }


# Scores


def score(
    inp: PairsInputs, results: Sequence[pair_prompt.PairResult], checked: bool = False
) -> dict[str, Any]:
    """Dev pair scores and challenge counts, on the raw label (or C's checked label)."""
    by_id = {r.pair_id: (r.checked if checked else r.raw) for r in results}
    pred = {pid: (out.label if out is not None else None) for pid, out in by_id.items()}
    dev = score_pairs(inp.gold, {pid: pred.get(pid) for pid in inp.gold})
    correct = {cid for cid, lab in inp.case_gold.items() if pred.get(cid) == lab}
    return {
        "dev": dev.model_dump(mode="json"),
        "challenge": {
            "cases": len(inp.case_gold),
            "correct": len(correct),
            "missing": sum(1 for cid in inp.case_gold if pred.get(cid) is None),
            "injection_cases": len(inp.injection),
            "injection_correct": len(correct & inp.injection),
        },
    }


def options(
    prompt: Prompt,
    inp: PairsInputs,
    raw_scores: dict[str, Any],
    validity: float,
    measured: Decimal,
    format_only: bool,
) -> dict[str, list[dict[str, Any]]]:
    dev, ch = raw_scores["dev"], raw_scores["challenge"]
    r2 = OptionScores(
        name=prompt.prompt_id,
        deciding=Metric(
            value=dev["macro_f1"], n=inp.n_macro, units=dict(inp.units), unit_kind="comment"
        ),
        guards={
            "false_direct_conflicts": Guard(
                value=float(dev["false_direct_conflicts"]), n=len(inp.gold), kind="no_rise"
            ),
            "challenge_correct": Guard(value=float(ch["correct"]), n=ch["cases"], kind="no_drop"),
        },
        cost_usd=measured,
        format_only=format_only,
        schema_validity=validity,
    )
    return {"R2": [r2.model_dump(mode="json")]}


# Runs


@dataclass
class PairsRunResult:
    run_id: str
    stage: str
    model_id: str
    records: list[CallRecord]
    not_called: int
    measured_usd: Decimal
    report_hashes: dict[str, str]


def run_prompt(
    *,
    ctx: DevContext,
    adapter: ModelAdapter,
    model_id: str,
    cap: int,
    prompt: Prompt,
    prices: PriceFile,
    spend: Spend,
    estimated_usd: Decimal,
    inp: PairsInputs,
    format_only: bool = False,
    git: GitInfo | None = None,
    phase: str = PHASE,
    extra_versions: dict[str, str] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> PairsRunResult:
    """One pair prompt over `inp`. In any phase but `phase5` (the pilot check, FR-16) the run
    is scored but its report holds no rule options."""
    stage = pair_prompt.view_of(prompt)
    started, t0 = now(), time.monotonic()
    hooks = Hooks(spend, model_id)
    c = pair_prompt.classify(
        ModelClient(adapter),
        inp.all,
        model_id,
        prompt,
        cap,
        apply_scope_check=stage == "p2",
        may_call=hooks.may_call,
        after_call=hooks.after_call,
    )
    finished = now()
    label = f"{model_id.split('.', 1)[-1]}-{stage}-v{prompt.version}"
    run_id = make_run_id("pairs", label, started)
    work = run_work_dir(ctx.data_dir, run_id)
    work.mkdir(parents=True, exist_ok=True)
    work_out = {
        "labels": {
            r.pair_id: {
                "called": r.called,
                "raw": r.raw.model_dump(mode="json") if r.raw is not None else None,
                "checked": r.checked.model_dump(mode="json") if r.checked is not None else None,
                "downgraded_by": list(r.downgraded_by),
            }
            for r in c.results
        },
        "attempts": {
            r.pair_id: [n.model_dump(mode="json") for n in r.attempt_notes]
            for r in c.results
            if r.called
        },
    }
    (work / "pair-outputs.json").write_text(json.dumps(work_out, indent=1) + "\n", "utf-8")
    write_call_records(ctx.data_dir, run_id, c.records)

    measured = cost_mod.measured_cost(c.records, prices)
    infra = sum(1 for r in c.records if r.error in INFRA_ERRORS)
    complete = c.not_called == 0 and infra == 0
    validity = sum(1 for r in c.records if r.schema_valid) / len(c.records) if c.records else 1.0
    git = git or git_info()
    versions = {"items_view": stage, "pairs": PAIRS_VERSION, "pass3_target": inp.target}
    versions.update(extra_versions or {})
    if stage == "p2":
        versions["scope_check"] = scope_check.SCOPE_CHECK_VERSION
    manifest = RunManifest(
        run_id=run_id,
        phase=phase,
        stage=stage,
        variant=VARIANTS[stage],
        inputs=inputs_for(
            ctx.data_dir,
            ctx.freeze,
            ctx.index,
            ctx.selection,
            ctx.rubric,
            ctx.issues,
            challenge_set=inp.challenge,
        ),
        design=ctx.design,
        code=CodeInfo(
            commit=git.code_commit, worktree_clean=git.worktree_clean, tool_version=__version__
        ),
        prompts=[Hashed(id=prompt.prompt_id, sha256=prompt.sha256)],
        model=ModelInfo(
            model_id=model_id,
            adapter=adapter.name,
            parameters=dict(c.records[0].parameters) if c.records else {},
        ),
        versions=versions,
        calls=call_stats(c.records),
        counts={
            "dev_pairs": len(inp.dev),
            "challenge_cases": len(inp.cases),
            "not_called": c.not_called,
            "infrastructure_errors": infra,
            "failed_calls": c.failed,
            "scope_downgraded": c.downgraded,
        },
        cost=CostInfo(
            price_file_sha256=prices.sha256,
            budget_usd=spend.budget_usd,
            estimated_usd=estimated_usd,
            measured_usd=measured,
        ),
        timings=Timings(
            started_at=started.isoformat(),
            finished_at=finished.isoformat(),
            wall_ms=int(round((time.monotonic() - t0) * 1000)),
        ),
        notes=(
            f"{stage.upper()} on dev labeled group pairs"
            + (" and the challenge set" if inp.cases else "")
            + f" ({phase}); max output tokens {cap} (R8a); pass 3 target {inp.target}"
            + (
                ""
                if complete
                else f"; INCOMPLETE: {infra} infrastructure errors, {c.not_called} calls not "
                "made (budget stop or infrastructure error)"
            )
        ),
    )
    write_manifest(ctx.data_dir, manifest)
    raw = score(inp, c.results)
    scores: dict[str, Any] = {
        "complete": complete,
        "schema_validity": validity,
        "raw": raw,
    }
    if stage == "p2":
        scores["checked"] = score(inp, c.results, checked=True)
    if complete and phase == PHASE:
        scores["selection"] = options(prompt, inp, raw, validity, measured, format_only)
    hashes = write_report(ctx.data_dir, run_id, "report", scores)
    attach_reports(ctx.data_dir, run_id, hashes)
    return PairsRunResult(run_id, stage, model_id, c.records, c.not_called, measured, hashes)
