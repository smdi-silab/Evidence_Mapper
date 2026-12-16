"""Holdout runs: the guard and the context (spec 008 FR-1, AC-1 to AC-3; plan 008 §1).

The dev commands keep spec 007 FR-3's guard unchanged; this is a separate path. A holdout run:

- takes only the adopted holdout comments of `<freeze>.holdout` (ADR 0025: orders 1 to 20).
  Anything else (a dev comment, a withdrawn batch's comment, an unknown ID) is refused by name;
- refuses unless the frozen configuration holds (`pilot.check_frozen`: every listed file's
  hash, and the configuration the code would run with), every file it loads has its frozen
  hash, the design file is committed, and the working tree is clean apart from the manifests
  holdout runs themselves write (AC-1);
- uses the frozen model, prompts, parameters, thresholds, K, M, lexicon and embedding model,
  with no option to override any of them. Ablation 4 alone may name another model, and only
  one from the committed shortlist (plan 008 §2);
- prints its estimate and refuses over `--budget-usd`, over what is left of the `holdout`
  phase in `budget.v2.json`, or over its ceiling (AC-3).

Nothing here reads gold labels or scores anything (spec 009 scores).
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from evidence_mapper.annotate import adjudicate as adj_mod
from evidence_mapper.annotate import holdout as holdout_mod
from evidence_mapper.annotate import review as review_mod
from evidence_mapper.annotate.inputs import (
    AnnotateError,
    IssueList,
    RubricInfo,
    is_holdout,
    load_issue_list,
    rubric_info,
)
from evidence_mapper.annotate.inputs import set_id as make_set_id
from evidence_mapper.annotate.tasks import BuiltTask, _built, load_task_manifest, page_texts
from evidence_mapper.models import cost as cost_mod
from evidence_mapper.models.limits import OutputLimits, load_limits
from evidence_mapper.models.prices import (
    BudgetFile,
    PriceFile,
    load_budget,
    load_prices,
    runs_manifest_dir,
)
from evidence_mapper.models.prompts import Prompt, load_prompt
from evidence_mapper.models.shortlist import load_shortlist
from evidence_mapper.runs.design import DesignInfo, check_design
from evidence_mapper.runs.freeze import FreezeError, FrozenConfig, frozen_path
from evidence_mapper.runs.guard import DevSelection
from evidence_mapper.runs.pilot import check_frozen, check_used_files
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import Freeze, load_freeze, sha256_file, splits_dir

PHASE = "holdout"
SET_NAME = "holdout"
FROZEN_NAME = "step5"
BUDGET_FILE = "budget.v2.json"
LIMITS_FILE = "output-limits.v1.json"
PRICE_FILE = "prices.v1.json"
SHORTLIST_FILE = "shortlist.v1.json"
ISSUES_FILE = "issues.v1.json"
# What holdout runs write themselves, committed after each run: a dirty tree is refused
# except for these (plan 008 §1).
OWN_OUTPUTS = (
    "data/manifests/runs/run-",
    "data/manifests/runs/holdout-",
    "data/manifests/annotation/EPA-HQ-OW-2023-0222.v1.holdout/pool.json",
)
STAGES = ("e1", "w", "q", "p1", "p2")


class HoldoutRefusal(AnnotateError):
    """The holdout run can't go ahead. No model was called."""


# Which comments (AC-2)


def adopted_comment_ids(data_dir: Path, set_id: str) -> tuple[str, ...]:
    """The adopted holdout comments, in split order: the batches the reviewed adoption
    covers (ADR 0025). The adoption must be current."""
    if not is_holdout(set_id):
        raise HoldoutRefusal(f"{set_id} isn't the holdout set")
    path = adj_mod.adoption_path(data_dir, set_id)
    if not path.is_file():
        raise HoldoutRefusal("No adopted holdout reference set (`annotate adopt` first)")
    summary = json.loads(path.read_text(encoding="utf-8"))
    if summary.get("source") != "reviewed":
        raise HoldoutRefusal("The holdout adoption isn't a reviewed one (ADR 0024)")
    if not review_mod.reviews_current(data_dir, set_id, summary):
        raise HoldoutRefusal("The holdout review files changed since adoption")
    full = load_task_manifest(data_dir, set_id, include_withdrawn=True)
    last = holdout_mod.adopted_prefix(full, int(summary["tasks"]))
    ids: list[str] = []
    for b in sorted(full.batches or [], key=lambda x: x.batch):
        if b.last_order <= last:
            ids += list(b.comment_ids)
    if len(ids) != int(summary["tasks"]):
        raise HoldoutRefusal("The adopted batches don't hold the adopted number of comments")
    return tuple(ids)


@dataclass(frozen=True)
class HoldoutSelection:
    split_id: str
    set_id: str
    comment_ids: tuple[str, ...]

    def as_dev_selection(self) -> DevSelection:
        """For `runs.manifest.inputs_for`, which records sets and comments; the name is the
        dev type's, the contents are the holdout's."""
        return DevSelection(self.split_id, (self.set_id,), self.comment_ids)


def select(
    data_dir: Path, index: SplitIndex, freeze_id: str, comment_ids: list[str] | None = None
) -> HoldoutSelection:
    """Every adopted comment, or the named ones; anything else is refused by name."""
    set_id = make_set_id(freeze_id, SET_NAME)
    adopted = adopted_comment_ids(data_dir, set_id)
    manifest = load_task_manifest(data_dir, set_id)
    if manifest.split_id != index.split_id:
        raise HoldoutRefusal(f"{set_id} is built on {manifest.split_id}, not {index.split_id}")
    if comment_ids:
        allowed = set(adopted)
        bad = [c for c in comment_ids if c not in allowed]
        if bad:
            raise HoldoutRefusal(
                "Refused; no model was called. Not adopted holdout comments:\n"
                + "\n".join(f"  {c}" for c in bad)
            )
        chosen = tuple(c for c in adopted if c in set(comment_ids))
    else:
        chosen = adopted
    return HoldoutSelection(index.split_id, set_id, chosen)


# The frozen configuration and a clean tree (AC-1)


def dirty_paths(repo: Path) -> list[str]:
    """Uncommitted paths other than the holdout runs' own outputs."""
    result = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return ["(git status failed)"]
    out = []
    for line in result.stdout.splitlines():
        path = line[3:].split(" -> ")[-1].strip('"')
        if not path.startswith(OWN_OUTPUTS):
            out.append(path)
    return out


@dataclass
class Checked:
    frozen: FrozenConfig
    frozen_sha256: str
    limits: OutputLimits
    prices: PriceFile
    prompts: dict[str, Prompt]  # stage -> frozen prompt
    issues: IssueList
    rubric: RubricInfo
    design: DesignInfo
    model_id: str


def check_holdout_run(data_dir: Path, repo: Path, *, require_clean: bool = True) -> Checked:
    """AC-1: refuse, naming each problem, before any comment is read or any call made.
    `require_clean=False` is for spec 009's scoring, which makes no call."""
    dirty = dirty_paths(repo) if require_clean else []
    if dirty:
        raise HoldoutRefusal(
            "Refused; no model was called. Uncommitted changes:\n"
            + "\n".join(f"  {p}" for p in dirty)
        )
    runs_dir = runs_manifest_dir(data_dir)
    limits = load_limits(runs_dir / LIMITS_FILE)
    try:
        frozen = check_frozen(data_dir, FROZEN_NAME, limits, repo)
    except FreezeError as err:
        raise HoldoutRefusal(f"Refused; no model was called. {err}") from None
    design = check_design(repo)
    prompts = {s: load_prompt(frozen.draft.prompts[s].value) for s in STAGES}
    prices = load_prices(runs_dir / PRICE_FILE)
    issues = load_issue_list(data_dir / "manifests" / "issues" / ISSUES_FILE)
    rubric = rubric_info()
    try:
        check_used_files(
            frozen,
            {
                **{f"prompt:{s}": p.sha256 for s, p in prompts.items()},
                "prices": prices.sha256,
                "output_limits": limits.sha256,
                "issue_list": issues.sha256,
                "rubric": rubric.sha256,
            },
        )
    except FreezeError as err:
        raise HoldoutRefusal(f"Refused; no model was called. {err}") from None
    return Checked(
        frozen=frozen,
        frozen_sha256=sha256_file(frozen_path(data_dir, FROZEN_NAME)),
        limits=limits,
        prices=prices,
        prompts=prompts,
        issues=issues,
        rubric=rubric,
        design=design,
        model_id=frozen.draft.model_id.value,
    )


def ablation_model(data_dir: Path, model_id: str, checked: Checked) -> str:
    """Ablation 4: another shortlisted model at the frozen prompts (plan 008 §2)."""
    shortlist = load_shortlist(runs_manifest_dir(data_dir) / SHORTLIST_FILE)
    ids = {c.model_id for c in shortlist.candidates}
    if model_id not in ids:
        raise HoldoutRefusal(f"{model_id} isn't on the committed shortlist; no call was made")
    if model_id == checked.model_id:
        raise HoldoutRefusal(f"{model_id} is the frozen model, not an ablation")
    return model_id


# Context


@dataclass
class HoldoutContext:
    data_dir: Path
    freeze: Freeze
    index: SplitIndex
    selection: HoldoutSelection
    tasks: list[BuiltTask]
    checked: Checked

    @property
    def pages(self) -> dict[tuple[str, int], str]:
        out: dict[tuple[str, int], str] = {}
        for cid in self.selection.comment_ids:
            out.update(page_texts(self.freeze, cid))
        return out


def prepare(
    data_dir: Path,
    repo: Path,
    split_id: str,
    comment_ids: list[str] | None = None,
    *,
    require_clean: bool = True,
) -> HoldoutContext:
    """Checks first (AC-1), then the comments (AC-2), then the task texts, rebuilt and
    checked against the holdout task manifest's hashes."""
    checked = check_holdout_run(data_dir, repo, require_clean=require_clean)
    index = SplitIndex.load(split_path(splits_dir(data_dir), split_id))
    freeze_id = index.manifest.freeze_id
    selection = select(data_dir, index, freeze_id, comment_ids)
    freeze = load_freeze(data_dir, freeze_id)
    expected = {
        t.comment_id: t.text_sha256 for t in load_task_manifest(data_dir, selection.set_id).tasks
    }
    built = _built(freeze, index, list(selection.comment_ids))
    for task in built:
        if expected.get(task.record.comment_id) != task.record.text_sha256:
            raise HoldoutRefusal(
                f"{task.record.comment_id}: rebuilt task text doesn't match the holdout manifest"
            )
    return HoldoutContext(data_dir, freeze, index, selection, built, checked)


# Budget (AC-3)


def load_holdout_budget(data_dir: Path) -> BudgetFile:
    return load_budget(runs_manifest_dir(data_dir) / BUDGET_FILE)


def gate_budget(data_dir: Path, est: cost_mod.Estimate, budget_usd: Decimal | None) -> None:
    """Refuse before any call: no budget given, over it, over the holdout phase or the
    ceiling."""
    if budget_usd is None:
        raise cost_mod.BudgetRefusal("A holdout run needs --budget-usd; no call was made")
    runs_dir = runs_manifest_dir(data_dir)
    cost_mod.check_budget(
        est, budget_usd, PHASE, load_holdout_budget(data_dir), cost_mod.spent_by_phase(runs_dir)
    )
