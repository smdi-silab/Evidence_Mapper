"""Pass 3 pairs (spec 006, FR-7; AC-10) and the pass 3 import (FR-3 for pass 3).

Pairs come from the reviewed groups:
- `within_issue`: every same-kind pair of groups with the same primary issue (`UNMAPPED`
  counts as an issue: it is the bucket pass 2 groups within);
- `cross_issue_recommendation` (FR-7 amendment, 2026-12-04): every pair of recommendation
  groups across issues, because opposing recommendations often sit under different issues;
- `random_cross_issue`: a sample of the remaining same-kind pairs across issues, drawn with
  the recorded seed (all of them when fewer exist).

Cap (FR-7 amendment, 2026-12-08): with `max_pairs`, a set whose full pairing is larger is
sampled instead. Pairs whose two groups come from one and the same comment are dropped
(within a comment, equivalence is a restatement, settled in pass 1). The cross-issue claim
sample is drawn as before; the rest of the budget is split evenly between recommendation pairs
(within and across issues) and within-issue claim pairs, any unused share going to the other.
The pool and drawn counts of each stratum are recorded, so rates can be weighted back.

Each unordered pair appears once with `a < b` (labels are symmetric, TX-07); its ID is a hash
of the two group IDs. The task order is shuffled with the same seed. Tasks show each group's
normalized statements and span texts, never who proposed the pair or its source.

The committed pairs file holds IDs, sources, the order and hashes of each task's text; the
task file with the text goes to the gitignored data/work/.
"""

import hashlib
import json
import random
from itertools import combinations
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from evidence_mapper.annotate import config as c
from evidence_mapper.annotate.groups import Group, GroupsFile, groups_hash, is_reviewed
from evidence_mapper.annotate.inputs import AnnotateError, manifests_dir
from evidence_mapper.annotate.ls_import import jsonl
from evidence_mapper.annotate.models import Kind, Occurrence, PairLabelRecord, PairSource
from evidence_mapper.annotate.tasks import TaskManifest, task_file_path
from evidence_mapper.split.text import sha256_text

DEFAULT_CROSS_ISSUE = 10


class Pair(BaseModel):
    pair_id: str
    a: str
    b: str
    kind: Kind
    pair_source: PairSource
    order: int
    text_a_sha256: str = ""
    text_b_sha256: str = ""


class CapStratum(BaseModel):
    pool: int
    drawn: int


class PairsFile(BaseModel):
    set_id: str
    seed: int
    cross_issue_recommendations: bool = False
    cross_issue_requested: int
    cross_issue_available: int
    groups_sha256: str
    pairs: list[Pair]
    # FR-7 cap (2026-12-08); absent from files built without a cap.
    max_pairs: int | None = None
    same_comment_dropped: int = 0
    strata: dict[str, CapStratum] = {}

    def pair(self, pair_id: str) -> Pair:
        for p in self.pairs:
            if p.pair_id == pair_id:
                return p
        raise AnnotateError(f"{pair_id} is not a pair in set {self.set_id}")


def pair_id(a: str, b: str) -> str:
    lo, hi = sorted((a, b))
    return "pair_" + hashlib.sha256(f"{lo}|{hi}".encode()).hexdigest()[:16]


def build_pairs(
    gf: GroupsFile,
    *,
    seed: int,
    cross_issue: int,
    cross_issue_recommendations: bool = True,
    max_pairs: int | None = None,
    comments: dict[str, frozenset[str]] | None = None,
) -> PairsFile:
    if not is_reviewed(gf):
        raise AnnotateError(
            "The groups file isn't reviewed (or changed after review): run "
            "`annotate groups-signoff`"
        )
    groups = sorted(gf.groups, key=lambda g: g.group_id or "")
    within: list[tuple[Group, Group]] = []
    recs: list[tuple[Group, Group]] = []
    across: list[tuple[Group, Group]] = []
    for x, y in combinations(groups, 2):
        if x.kind != y.kind:
            continue
        if x.issue == y.issue:
            within.append((x, y))
        elif cross_issue_recommendations and x.kind == Kind.recommendation:
            recs.append((x, y))
        else:
            across.append((x, y))
    rng = random.Random(seed)
    sampled = rng.sample(across, min(cross_issue, len(across)))
    chosen = (
        [(x, y, PairSource.within_issue) for x, y in within]
        + [(x, y, PairSource.cross_issue_recommendation) for x, y in recs]
        + [(x, y, PairSource.random_cross_issue) for x, y in sampled]
    )
    cap: dict[str, Any] = {}
    if max_pairs is not None and len(chosen) > max_pairs:
        if comments is None:
            raise AnnotateError("A pair cap needs each group's comments")
        chosen, cap = _capped(
            within, recs, across, comments, seed=seed, cross_issue=cross_issue, cap=max_pairs
        )
    pairs = []
    for x, y, source in chosen:
        lo, hi = sorted((x.group_id or "", y.group_id or ""))
        pairs.append(
            Pair(pair_id=pair_id(lo, hi), a=lo, b=hi, kind=x.kind, pair_source=source, order=0)
        )
    pairs.sort(key=lambda p: p.pair_id)
    random.Random(f"{seed}:order").shuffle(pairs)
    pairs = [p.model_copy(update={"order": i}) for i, p in enumerate(pairs)]
    return PairsFile(
        set_id=gf.set_id,
        seed=seed,
        cross_issue_recommendations=cross_issue_recommendations,
        cross_issue_requested=cross_issue,
        groups_sha256=groups_hash(gf.groups),
        pairs=pairs,
        **{"cross_issue_available": len(across), **cap},
    )


Triple = tuple[Group, Group, PairSource]


def _capped(
    within: list[tuple[Group, Group]],
    recs: list[tuple[Group, Group]],
    across: list[tuple[Group, Group]],
    comments: dict[str, frozenset[str]],
    *,
    seed: int,
    cross_issue: int,
    cap: int,
) -> tuple[list[Triple], dict[str, Any]]:
    """The FR-7 cap: drop same-comment pairs, then draw a stratified sample (seeded)."""

    def same(x: Group, y: Group) -> bool:
        return len(comments[x.group_id or ""] | comments[y.group_id or ""]) == 1

    dropped = 0

    def keep(pairs: list[tuple[Group, Group]], source: PairSource) -> list[Triple]:
        nonlocal dropped
        out = [(x, y, source) for x, y in pairs if not same(x, y)]
        dropped += len(pairs) - len(out)
        return out

    rec_pool = keep(
        [(x, y) for x, y in within if x.kind == Kind.recommendation], PairSource.within_issue
    ) + keep(recs, PairSource.cross_issue_recommendation)
    claim_pool = keep(
        [(x, y) for x, y in within if x.kind != Kind.recommendation], PairSource.within_issue
    )
    across_pool = keep(across, PairSource.random_cross_issue)
    rng = random.Random(f"{seed}:cap")
    n_across = min(cross_issue, len(across_pool), cap)
    budget = cap - n_across
    n_rec = min(len(rec_pool), (budget + 1) // 2)
    n_claim = min(len(claim_pool), budget - n_rec)
    n_rec = min(len(rec_pool), budget - n_claim)
    chosen = (
        rng.sample(rec_pool, n_rec)
        + rng.sample(claim_pool, n_claim)
        + rng.sample(across_pool, n_across)
    )
    strata = {
        "recommendation": CapStratum(pool=len(rec_pool), drawn=n_rec),
        "claim_within_issue": CapStratum(pool=len(claim_pool), drawn=n_claim),
        "claim_cross_issue": CapStratum(pool=len(across_pool), drawn=n_across),
    }
    return chosen, {
        "max_pairs": cap,
        "same_comment_dropped": dropped,
        "strata": strata,
        "cross_issue_available": len(across_pool),
    }


def group_comments(gf: GroupsFile, occurrences: list[Occurrence]) -> dict[str, frozenset[str]]:
    """The comments each group's members come from (for the FR-7 cap)."""
    by_occ = {o.occurrence_id: o.comment_id for o in occurrences}
    return {g.group_id or "": frozenset(by_occ[m] for m in g.members) for g in gf.groups}


def group_text(
    group: Group, occ: dict[str, Occurrence], pages: dict[str, dict[tuple[str, int], str]]
) -> str:
    """What an annotator sees for one group: each member's statement and span text."""
    lines = []
    for m in group.members:
        o = occ[m]
        page = pages.get(o.comment_id, {})
        span = " … ".join(page.get((s.doc_id, s.page), "")[s.start : s.end] for s in o.spans)
        lines.append(f"• {o.normalized_statement}\n  “{span}”")
    return "\n".join(lines)


def pass3_tasks(
    pf: PairsFile,
    gf: GroupsFile,
    occurrences: list[Occurrence],
    pages: dict[str, dict[tuple[str, int], str]],
) -> tuple[PairsFile, list[dict[str, Any]]]:
    by_id = {g.group_id: g for g in gf.groups}
    occ = {o.occurrence_id: o for o in occurrences}
    tasks = []
    pairs = []
    for p in sorted(pf.pairs, key=lambda p: p.order):
        ta, tb = group_text(by_id[p.a], occ, pages), group_text(by_id[p.b], occ, pages)
        pairs.append(
            p.model_copy(
                update={"text_a_sha256": sha256_text(ta), "text_b_sha256": sha256_text(tb)}
            )
        )
        tasks.append({"data": {"pair_id": p.pair_id, "a": ta, "b": tb}})
    return pf.model_copy(update={"pairs": pairs}), tasks


def pairs_path(data_dir: Path, set_id: str) -> Path:
    return manifests_dir(data_dir, set_id) / "pairs.json"


def load_pairs(data_dir: Path, set_id: str) -> PairsFile:
    path = pairs_path(data_dir, set_id)
    if not path.is_file():
        raise AnnotateError(f"No pairs for {set_id}: run `annotate pairs`")
    return PairsFile.model_validate_json(path.read_text(encoding="utf-8"))


def write_pairs(data_dir: Path, pf: PairsFile, tasks: list[dict[str, Any]]) -> list[Path]:
    path = pairs_path(data_dir, pf.set_id)
    # Files built without a cap keep their earlier shape, byte for byte.
    skip = {"max_pairs", "same_comment_dropped", "strata"} if pf.max_pairs is None else set()
    text = json.dumps(pf.model_dump(mode="json", exclude=skip), indent=2, sort_keys=True) + "\n"
    if path.is_file() and path.read_text(encoding="utf-8") != text:
        raise AnnotateError(
            f"Pairs for {pf.set_id} already exist and differ; pass 3 tasks may be out with "
            "annotators. Remove pairs.json deliberately to rebuild them."
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    tpath = task_file_path(data_dir, pf.set_id, 3)
    tpath.parent.mkdir(parents=True, exist_ok=True)
    tpath.write_text(json.dumps(tasks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return [path, tpath]


# Pass 3 import


def _choice(result_by_name: dict[str, Any], name: str) -> str | None:
    v = result_by_name.get(name)
    if not v:
        return None
    if len(v) != 1:
        raise ValueError(f"{name} has {len(v)} choices")
    return str(v[0])


def import_pass3(
    data_dir: Path, export: Path, manifest: TaskManifest, annotator: str
) -> tuple[dict[str, str], dict[str, int], list[dict[str, Any]]]:
    pf = load_pairs(data_dir, manifest.set_id)
    try:
        tasks = json.loads(export.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise AnnotateError(f"Can't read export {export.name}: {type(err).__name__}") from None
    if not isinstance(tasks, list):
        raise AnnotateError("Not a Label Studio JSON export (expected a list of tasks)")
    problems: list[str] = []
    records: list[PairLabelRecord] = []
    timing: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, task in enumerate(tasks):
        data = task.get("data", {}) if isinstance(task, dict) else {}
        pid = data.get("pair_id")
        name = f"task {pid or f'#{i}'}"
        if pid is None or pid in seen:
            problems.append(f"{name}: missing or repeated pair_id")
            continue
        seen.add(pid)
        try:
            p = pf.pair(pid)
        except AnnotateError:
            problems.append(f"{name}: not a pair in set {manifest.set_id}")
            continue
        if (sha256_text(str(data.get("a", ""))), sha256_text(str(data.get("b", "")))) != (
            p.text_a_sha256,
            p.text_b_sha256,
        ):
            problems.append(f"{name}: task text differs from the pairs file hashes")
            continue
        anns = [a for a in task.get("annotations", []) if not a.get("was_cancelled")]
        if len(anns) != 1:
            problems.append(f"{name}: has {len(anns)} submitted annotations; expected exactly 1")
            continue
        ann = anns[0]
        by_name: dict[str, Any] = {}
        for res in ann.get("result", []):
            if res.get("type") == "choices":
                by_name[res["from_name"]] = res["value"].get("choices", [])
            elif res.get("type") == "textarea":
                by_name[res["from_name"]] = "\n".join(res["value"].get("text", [])).strip()
        try:
            label = _choice(by_name, c.LABEL)
            if label is None:
                raise ValueError("no label")
            records.append(
                PairLabelRecord(
                    pair_id=p.pair_id,
                    a=p.a,
                    b=p.b,
                    kind=p.kind,
                    label=label,
                    subtype=_choice(by_name, c.SUBTYPE),
                    dimension=_choice(by_name, c.DIMENSION),
                    indeterminate_reason=_choice(by_name, c.INDETERMINATE_REASON),
                    annotator=annotator,
                    pair_source=p.pair_source,
                    uncertain=c.UNCERTAIN_VALUE in (by_name.get(c.UNCERTAIN) or []),
                    notes=by_name.get(c.NOTES) or None,
                    rubric_version=manifest.rubric_version,
                )
            )
        except ValidationError as err:
            fields = ", ".join(".".join(str(x) for x in e["loc"]) or e["msg"] for e in err.errors())
            problems.append(f"{name}: invalid label ({fields})")
            continue
        except ValueError as err:
            problems.append(f"{name}: {err}")
            continue
        timing.append(
            {
                "pair_id": p.pair_id,
                "annotation_id": ann.get("id"),
                "lead_time": ann.get("lead_time"),
                "page_chars": len(str(data.get("a", ""))) + len(str(data.get("b", ""))),
                "created_at": ann.get("created_at"),
                "updated_at": ann.get("updated_at"),
            }
        )
    missing = sorted({p.pair_id for p in pf.pairs} - seen)
    if missing:
        problems.append(f"pairs not in the export: {', '.join(missing)}")
    if problems:
        raise AnnotateError("Import refused, nothing written:\n  " + "\n  ".join(problems))
    records.sort(key=lambda r: r.pair_id)
    timing.sort(key=lambda t: t["pair_id"])
    counts = {"pairs": len(records)}
    for source in PairSource:
        n = sum(r.pair_source == source for r in records)
        if n:
            counts[source.value] = n
    return {"pair_labels": jsonl(list(records))}, counts, timing
