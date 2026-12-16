"""Gate scoring inputs, each checked against a committed hash (spec 009 FR-1, AC-1; plan 009 §1).

Everything scoring reads is loaded here, once, read-only:

- the adopted holdout references: pass 1 (`adoption.json`), pass 2 (`groups.json`, hashed in
  `holdout-log.json` and `pool.json`) and pass 3 (`pass3-adoption.json`);
- the pool (`pool.json`);
- every step 7 chain output, against `holdout-step7.json`'s `chain_sha256`, and each run's
  manifest and call records;
- the frozen page text, through `runs.holdout.prepare` (which also re-checks the frozen
  configuration and rebuilds the task texts against the holdout task manifest);
- the split manifest's stratum for each holdout comment (bootstrap strata, design §3.2).

**`holdout-step7.json` grows.** The pool recorded the file's hash when it was drawn, and
B's P1 (and spec 009's C P2) were added after. So the check is: some committed version of
the file has the pool's hash, and every entry in that version is unchanged in today's file.

A mismatch raises `GateInputError` naming the file; nothing is written. No network, no model.
"""

from __future__ import annotations

import itertools
import json
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from evidence_mapper.annotate import adjudicate as adj_mod
from evidence_mapper.annotate import groups as groups_mod
from evidence_mapper.annotate import holdout as holdout_mod
from evidence_mapper.annotate import pass3_review
from evidence_mapper.annotate import pool as pool_mod
from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.models import (
    EvidenceLink,
    Occurrence,
    PairLabelRecord,
    PremiseLink,
)
from evidence_mapper.evaluation.extraction import ScoredItem
from evidence_mapper.models.client import CallRecord
from evidence_mapper.runs import chain, holdout_cli
from evidence_mapper.runs import holdout as h
from evidence_mapper.runs.design import DesignRefusal
from evidence_mapper.runs.manifest import RunManifest, load_manifest, run_work_dir
from evidence_mapper.split.text import sha256_file

# Entries that classify the drawn pool itself (gold text in); never prediction sources.
POOL_CLASSIFIERS = ("B-P1", "C-P2")
GATE_RUN = "C"  # spec 009 Open question 1
C_RUNS = ("C", "C-run2", "C-run3")
CALLS_FILE = "calls.jsonl"


class GateInputError(AnnotateError):
    """An input is missing or differs from its committed hash. Nothing was written."""


@dataclass
class GateInputs:
    repo: Path
    data_dir: Path
    ctx: h.HoldoutContext
    set_id: str
    comment_ids: list[str]
    pages: dict[tuple[str, int], str]
    summary: holdout_cli.Step7Summary
    chains: dict[str, chain.ChainOutput]
    variants: dict[str, pool_mod.VariantInput]
    occurrences: list[Occurrence]
    evidence_links: list[EvidenceLink]
    premise_links: list[PremiseLink]
    groups: groups_mod.GroupsFile
    gold: pool_mod.Gold
    pool: pool_mod.PoolFile
    pass3: list[PairLabelRecord]
    unit_stratum: dict[str, str]  # comment ID -> split stratum key
    manifests: dict[str, RunManifest]  # run ID -> manifest
    calls: dict[str, list[CallRecord]]  # run ID -> call records
    hashes: dict[str, str] = field(default_factory=dict)  # repo-relative path -> SHA-256

    def rel(self, path: Path) -> str:
        try:
            return str(path.resolve().relative_to(self.repo.resolve()))
        except ValueError:
            return str(path)


def _check(path: Path, expected: str, what: str) -> str:
    if not path.is_file():
        raise GateInputError(f"{what}: missing file {path}")
    actual = sha256_file(path)
    if actual != expected:
        raise GateInputError(f"{what}: {path} differs from its committed hash")
    return actual


def _git_versions(repo: Path, path: Path) -> list[bytes]:
    rel = str(path.resolve().relative_to(repo.resolve()))
    log = subprocess.run(
        ["git", "log", "--format=%H", "--", rel],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    out = []
    for commit in log.stdout.split():
        show = subprocess.run(
            ["git", "show", f"{commit}:{rel}"], cwd=repo, capture_output=True, check=False
        )
        if show.returncode == 0:
            out.append(show.stdout)
    return out


def check_step7_append_only(repo: Path, path: Path, pool_sha256: str) -> None:
    """The pool's version of `holdout-step7.json` is committed, and today's file keeps every
    one of its entries unchanged (only entries were added since)."""
    import hashlib

    current = json.loads(path.read_text(encoding="utf-8"))
    if sha256_file(path) == pool_sha256:
        return
    for blob in _git_versions(repo, path):
        if hashlib.sha256(blob).hexdigest() != pool_sha256:
            continue
        old = json.loads(blob)
        for key in ("frozen", "frozen_sha256", "set_id", "comment_ids"):
            if old.get(key) != current.get(key):
                raise GateInputError(f"{path}: '{key}' changed since the pool was drawn")
        for name, entry in old["entries"].items():
            if current["entries"].get(name) != entry:
                raise GateInputError(f"{path}: entry '{name}' changed since the pool was drawn")
        return
    raise GateInputError(
        f"{path}: no committed version has the hash the pool recorded ({pool_sha256[:12]}…)"
    )


def load_calls(data_dir: Path, run_id: str) -> list[CallRecord]:
    path = run_work_dir(data_dir, run_id) / CALLS_FILE
    if not path.is_file():
        raise GateInputError(f"{run_id}: missing {CALLS_FILE}")
    return [
        CallRecord.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _variant_input(name: str, c: chain.ChainOutput) -> pool_mod.VariantInput:
    return pool_mod.VariantInput(
        variant=name,
        occurrences=[ScoredItem(**o.model_dump()) for o in c.occurrences],
        propositions=c.propositions,
        ranks=c.ranks,
        k=c.k,
        labels=c.labels,
    )


def _jsonl(path: Path, model: type, what: str) -> list:  # type: ignore[type-arg]
    if not path.is_file():
        raise GateInputError(f"{what}: missing file {path}")
    return [
        model.model_validate_json(line)  # type: ignore[attr-defined]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def load(data_dir: Path, repo: Path, split_id: str) -> GateInputs:
    """Load and check every input (AC-1). Raises `GateInputError` naming the first problem."""
    try:
        ctx = h.prepare(data_dir, repo, split_id, require_clean=False)
    except (AnnotateError, DesignRefusal) as err:
        raise GateInputError(str(err)) from None
    set_id = ctx.selection.set_id
    hashes: dict[str, str] = {}

    def note(path: Path, sha: str) -> None:
        try:
            hashes[str(path.resolve().relative_to(repo.resolve()))] = sha
        except ValueError:
            hashes[str(path)] = sha

    # Pass 1
    adoption_file = adj_mod.adoption_path(data_dir, set_id)
    adoption = json.loads(adoption_file.read_text(encoding="utf-8"))
    note(adoption_file, sha256_file(adoption_file))
    ref = adoption["reference_sha256"]
    p1 = {
        kind: adj_mod.adjudicated_path(data_dir, set_id, kind)
        for kind in ("occurrences", "evidence_links", "premise_links")
    }
    for kind, path in p1.items():
        note(path, _check(path, ref[f"pass1.{kind}.jsonl"], f"pass 1 {kind}"))
    occurrences = _jsonl(p1["occurrences"], Occurrence, "pass 1 occurrences")
    evidence_links = _jsonl(p1["evidence_links"], EvidenceLink, "pass 1 evidence links")
    premise_links = _jsonl(p1["premise_links"], PremiseLink, "pass 1 premise links")

    # Pass 2
    log_file = holdout_mod.log_path(data_dir, set_id)
    log = json.loads(log_file.read_text(encoding="utf-8"))
    note(log_file, sha256_file(log_file))
    groups_file = groups_mod.groups_path(data_dir, set_id)
    groups_sha = _check(groups_file, log["files"]["groups.json"], "pass 2 groups")
    note(groups_file, groups_sha)
    gf = groups_mod.load_groups(data_dir, set_id)
    if gf is None or not groups_mod.is_reviewed(gf):
        raise GateInputError("pass 2 groups: not reviewed")

    # Pool
    pool_file = pool_mod.pool_path(data_dir, set_id)
    pool = pool_mod.load_pool(data_dir, set_id)
    note(pool_file, sha256_file(pool_file))
    if pool.groups_sha256 != groups_sha:
        raise GateInputError(f"{pool_file}: drawn on other pass 2 groups")

    # Pass 3
    p3_adoption_file = pass3_review.adoption_path(data_dir, set_id)
    p3a = json.loads(p3_adoption_file.read_text(encoding="utf-8"))
    note(p3_adoption_file, sha256_file(p3_adoption_file))
    p3_ref = pass3_review.reference_path(data_dir, set_id)
    note(p3_ref, _check(p3_ref, p3a["reference_sha256"], "pass 3 reference"))
    pass3 = _jsonl(p3_ref, PairLabelRecord, "pass 3 reference")
    pool_ids = {p.pair_id for p in pool.pairs}
    if {r.pair_id for r in pass3} != pool_ids:
        raise GateInputError(f"{p3_ref}: its pairs aren't exactly the pool's")

    # Step 7
    step7_file = holdout_cli.summary_path(data_dir)
    check_step7_append_only(repo, step7_file, pool.step7_sha256)
    note(step7_file, sha256_file(step7_file))
    summary = holdout_cli.load_summary(data_dir, ctx)
    chains: dict[str, chain.ChainOutput] = {}
    manifests: dict[str, RunManifest] = {}
    calls: dict[str, list[CallRecord]] = {}
    for name, e in sorted(summary.entries.items()):
        if not e.complete:
            raise GateInputError(f"step 7 {name}: recorded as incomplete")
        path = run_work_dir(data_dir, e.chain_run) / chain.CHAIN_FILE
        note(path, _check(path, e.chain_sha256, f"step 7 {name} chain output"))
        chains[name] = chain.load_chain(data_dir, e.chain_run)
        for run_id in e.run_ids.values():
            if run_id not in manifests:
                manifests[run_id] = load_manifest(data_dir, run_id)
                made = manifests[run_id].calls.calls if manifests[run_id].calls else 0
                calls[run_id] = load_calls(data_dir, run_id) if made else []
    for c in C_RUNS:
        if c not in chains:
            raise GateInputError(f"step 7: {c} is missing")
    variants = {n: _variant_input(n, c) for n, c in chains.items() if n not in POOL_CLASSIFIERS}

    # Split strata (bootstrap)
    clusters = {c.cluster_id: c for c in ctx.index.manifest.clusters}
    unit_stratum = {
        cid: clusters[ctx.index.assignment(cid).cluster_id].stratum_key
        for cid in ctx.selection.comment_ids
    }

    return GateInputs(
        repo=repo,
        data_dir=data_dir,
        ctx=ctx,
        set_id=set_id,
        comment_ids=list(ctx.selection.comment_ids),
        pages=ctx.pages,
        summary=summary,
        chains=chains,
        variants=variants,
        occurrences=occurrences,
        evidence_links=evidence_links,
        premise_links=premise_links,
        groups=gf,
        gold=pool_mod.Gold.build(gf.groups, occurrences),
        pool=pool,
        pass3=pass3,
        unit_stratum=unit_stratum,
        manifests=manifests,
        calls=calls,
        hashes=hashes,
    )


def mapped(inp: GateInputs) -> Mapping[str, pool_mod.Mapped]:
    """Every prediction source mapped exactly as the pool mapped it (plan 009 §2)."""
    return {
        name: pool_mod.map_variant(v, inp.gold, inp.pages, inp.comment_ids)
        for name, v in inp.variants.items()
    }


def eligible(gold: pool_mod.Gold) -> set[pool_mod.GPair]:
    """Same-kind group pairs across comments: the pool's universe (design §5.3.2)."""
    gids = sorted(gold.groups)
    return {
        (a, b)
        for a, b in itertools.combinations(gids, 2)
        if gold.same_kind((a, b)) and not gold.same_comment((a, b))
    }


def check_mapping(inp: GateInputs, m: Mapping[str, pool_mod.Mapped]) -> None:
    """The re-mapping reproduces the pool's per-variant counts (merges and conflicts over
    eligible pairs, as `build_pool` counts them)."""
    ok = eligible(inp.gold)
    for name, counts in inp.pool.variants.items():
        got = m.get(name)
        if got is None:
            raise GateInputError(f"pool variant {name} has no step 7 chain")
        if (got.matched, got.unmatched, len(got.merges & ok), len(got.conflicts & ok)) != (
            counts.matched_predictions,
            counts.unmatched_predictions,
            counts.merges,
            counts.conflicts,
        ):
            raise GateInputError(f"{name}: re-mapping doesn't reproduce pool.json's counts")
