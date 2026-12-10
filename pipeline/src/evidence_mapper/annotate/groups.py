"""Pass 2 equivalence groups (spec 006, FR-6; AC-9; rubric §3).

The groups file `data/manifests/annotation/<set-id>/groups.json` holds IDs only, so it is
committed. `annotate groups` creates it with every adjudicated occurrence in its own group;
the proposer edits it (merging members of `EQUIVALENT` groups), and each rerun validates it,
fills in group IDs and rewrites the local page of statements. `annotate groups-signoff`
records the reviewer and a hash of the groups; editing the groups afterwards voids the
sign-off, and `annotate pairs` refuses an unreviewed file.

Rules (rubric §3): each occurrence is in exactly one group; a group never mixes kinds or
primary issues; the file must have been made from the current adjudicated set.
"""

import hashlib
import html
import json
from collections import defaultdict
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from evidence_mapper.annotate.adjudicate import CSP, adjudicated_path
from evidence_mapper.annotate.inputs import (
    AnnotateError,
    annotations_dir,
    is_holdout,
    manifests_dir,
    work_dir,
)
from evidence_mapper.annotate.models import Kind, Occurrence
from evidence_mapper.split.text import sha256_file


class Group(BaseModel):
    group_id: str | None = None
    issue: str
    kind: Kind
    members: list[str]


class GroupsFile(BaseModel):
    set_id: str
    occurrences_sha256: str
    proposer: str
    reviewer: str | None = None
    reviewed_groups_sha256: str | None = None
    groups: list[Group]


def group_id(members: list[str]) -> str:
    return "grp_" + hashlib.sha256("|".join(sorted(members)).encode()).hexdigest()[:16]


def groups_path(data_dir: Path, set_id: str) -> Path:
    """Committed for dev sets (IDs only). For the holdout, group membership is a holdout
    label, so the file stays in the gitignored annotations folder and only its hash is
    committed, in the holdout log (FR-17, FR-18; plan decision 1)."""
    if is_holdout(set_id):
        return annotations_dir(data_dir, set_id) / "groups.json"
    return manifests_dir(data_dir, set_id) / "groups.json"


def page_path(data_dir: Path, set_id: str) -> Path:
    return work_dir(data_dir, set_id) / "groups.html"


def occurrences_sha256(data_dir: Path, set_id: str) -> str:
    path = adjudicated_path(data_dir, set_id, "occurrences")
    if not path.is_file():
        raise AnnotateError(f"No adjudicated pass 1 set for {set_id}: run `annotate adjudicate`")
    return sha256_file(path)


def initial_groups(
    set_id: str, occurrences: list[Occurrence], sha: str, proposer: str
) -> GroupsFile:
    groups = [
        Group(
            group_id=group_id([o.occurrence_id]),
            issue=o.issue_primary,
            kind=o.kind,
            members=[o.occurrence_id],
        )
        for o in sorted(occurrences, key=lambda o: (o.issue_primary, o.kind, o.occurrence_id))
    ]
    return GroupsFile(set_id=set_id, occurrences_sha256=sha, proposer=proposer, groups=groups)


def groups_hash(groups: list[Group]) -> str:
    payload = [g.model_dump(mode="json") for g in groups]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def normalize(gf: GroupsFile) -> GroupsFile:
    """Sorted members, recomputed group IDs, groups ordered by issue, kind and ID."""
    groups = [
        g.model_copy(update={"members": sorted(g.members), "group_id": group_id(g.members)})
        for g in gf.groups
    ]
    groups.sort(key=lambda g: (g.issue, g.kind, g.group_id or ""))
    return gf.model_copy(update={"groups": groups})


def problems(gf: GroupsFile, occurrences: list[Occurrence], sha: str) -> list[str]:
    out = []
    if gf.occurrences_sha256 != sha:
        out.append("the adjudicated occurrences changed since this groups file was made")
    occ = {o.occurrence_id: o for o in occurrences}
    seen: dict[str, int] = defaultdict(int)
    for n, g in enumerate(gf.groups, start=1):
        name = g.group_id or f"group #{n}"
        if not g.members:
            out.append(f"{name}: no members")
        for m in g.members:
            seen[m] += 1
            o = occ.get(m)
            if o is None:
                out.append(f"{name}: {m} isn't an adjudicated occurrence")
                continue
            if o.kind != g.kind:
                out.append(f"{name}: mixes kinds ({m} is a {o.kind}, the group a {g.kind})")
            if o.issue_primary != g.issue:
                out.append(
                    f"{name}: mixes primary issues ({m} is {o.issue_primary}, the group {g.issue})"
                )
    for oid in sorted(occ):
        if seen.get(oid, 0) == 0:
            out.append(f"{oid}: in no group")
    for oid, n in sorted(seen.items()):
        if n > 1:
            out.append(f"{oid}: in {n} groups")
    return out


def load_groups(data_dir: Path, set_id: str) -> GroupsFile | None:
    path = groups_path(data_dir, set_id)
    if not path.is_file():
        return None
    try:
        return GroupsFile.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as err:
        raise AnnotateError(f"Groups file for {set_id} is invalid: {err}") from None


def write_groups(data_dir: Path, gf: GroupsFile) -> Path:
    path = groups_path(data_dir, gf.set_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(gf.model_dump(mode="json"), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return path


def is_reviewed(gf: GroupsFile) -> bool:
    return bool(gf.reviewer) and gf.reviewed_groups_sha256 == groups_hash(gf.groups)


def checked(data_dir: Path, set_id: str, occurrences: list[Occurrence]) -> GroupsFile:
    """The groups file, normalized and valid, or AnnotateError naming every problem."""
    gf = load_groups(data_dir, set_id)
    if gf is None:
        raise AnnotateError(f"No groups file for {set_id}: run `annotate groups`")
    gf = normalize(gf)
    if found := problems(gf, occurrences, occurrences_sha256(data_dir, set_id)):
        raise AnnotateError("Groups file refused:\n  " + "\n  ".join(found))
    return gf


def render_page(gf: GroupsFile, occurrences: list[Occurrence]) -> str:
    """Statements by issue and group. Holds comment text: write only under data/work/."""
    e = html.escape
    occ = {o.occurrence_id: o for o in occurrences}
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">',
        f"<title>Groups {e(gf.set_id)}</title>",
        "<style>body{font-family:sans-serif;margin:1.5rem}.g{border:1px solid #ccc;"
        "margin:.5rem 0;padding:.5rem}.id{font-size:.8rem;color:#555}</style></head><body>",
        f"<h1>Pass 2 groups: {e(gf.set_id)}</h1>",
        "<p>Merge groups whose members are <code>EQUIVALENT</code> (rubric §3) by moving IDs "
        "into one group's <code>members</code> in the groups file. Same issue and kind only. "
        "When in doubt, don't merge.</p>",
    ]
    by_issue: dict[tuple[str, str], list[Group]] = defaultdict(list)
    for g in gf.groups:
        by_issue[(g.issue, g.kind)].append(g)
    for (issue, kind), groups in sorted(by_issue.items()):
        parts.append(f"<h2>{e(issue)} · {e(kind)} ({len(groups)} groups)</h2>")
        for g in groups:
            rows = "".join(
                f"<li>{e(occ[m].normalized_statement)} <span class=id>{e(m)} "
                f"({e(occ[m].comment_id)})</span>"
                f"{' <b>[flagged]</b>' if occ[m].flagged else ''}</li>"
                for m in g.members
                if m in occ
            )
            parts.append(
                f'<div class="g"><div class=id>{e(g.group_id or "")}</div><ul>{rows}</ul></div>'
            )
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


# Holdout pass 2: flagged pairs and the positive review (FR-17; spec Q9, Q10)


class FlagPair(BaseModel):
    a: str
    b: str
    note: str | None = None
    # Reviewed-draft holdout (FR-24): the lead's Keep or Change on the pair, with a reason.
    decision: Literal["kept", "changed"] | None = None
    reason: str | None = None


class FlagsFile(BaseModel):
    """Gitignored (notes are free text). Pairs of group IDs the annotator flagged while
    reading (design v1 §5.3 item 5), and flagged occurrences dismissed on reflection."""

    set_id: str
    pairs: list[FlagPair] = []
    dismissed: list[str] = []


class ReviewEntry(BaseModel):
    group_id: str
    decision: Literal["kept", "changed"] | None = None
    reason: str | None = None


class ReviewFile(BaseModel):
    """Gitignored (reasons are free text). One entry per multi-member group: the positive
    review at the end of pass 2 (design v1 §4)."""

    set_id: str
    entries: list[ReviewEntry]


def flags_path(data_dir: Path, set_id: str) -> Path:
    return annotations_dir(data_dir, set_id) / "flags.json"


def review_path(data_dir: Path, set_id: str) -> Path:
    return annotations_dir(data_dir, set_id) / "groups-review.json"


def _load[M: BaseModel](path: Path, model: type[M], what: str) -> M | None:
    if not path.is_file():
        return None
    try:
        return model.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as err:
        raise AnnotateError(f"The {what} file is invalid: {err}") from None


def load_flags(data_dir: Path, set_id: str) -> FlagsFile | None:
    return _load(flags_path(data_dir, set_id), FlagsFile, "flags")


def load_review(data_dir: Path, set_id: str) -> ReviewFile | None:
    return _load(review_path(data_dir, set_id), ReviewFile, "review")


def _write(path: Path, model: BaseModel) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(model.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return path


def write_flags(data_dir: Path, ff: FlagsFile) -> Path:
    return _write(flags_path(data_dir, ff.set_id), ff)


def write_review(data_dir: Path, rf: ReviewFile) -> Path:
    return _write(review_path(data_dir, rf.set_id), rf)


def flags_problems(ff: FlagsFile, gf: GroupsFile, occurrences: list[Occurrence]) -> list[str]:
    """Both ends of each pair are groups in the file, and differ; every flagged occurrence's
    group is in a pair, or the occurrence is dismissed, so no flag is lost (spec Q9)."""
    out = []
    of_member = {m: g.group_id for g in gf.groups for m in g.members}
    groups = set(of_member.values())
    in_pairs: set[str | None] = set()
    for n, p in enumerate(ff.pairs, start=1):
        for end in (p.a, p.b):
            if end not in groups:
                out.append(f"flag pair #{n}: {end} isn't a group in the groups file")
        if p.a == p.b:
            out.append(f"flag pair #{n}: both ends are {p.a}")
        in_pairs |= {p.a, p.b}
    flagged = {o.occurrence_id for o in occurrences if o.flagged}
    for oid in ff.dismissed:
        if oid not in flagged:
            out.append(f"dismissed {oid} isn't a flagged occurrence")
    for oid in sorted(flagged - set(ff.dismissed)):
        if of_member.get(oid) not in in_pairs:
            out.append(f"{oid} is flagged: put its group in a flag pair, or dismiss it")
    return out


def flag_decision_problems(ff: FlagsFile) -> list[str]:
    """Reviewed-draft holdout (FR-24): every flagged pair has the lead's decision and reason."""
    return [
        f"flag pair #{n}: needs a decision (kept or changed) and a reason"
        for n, p in enumerate(ff.pairs, start=1)
        if p.decision is None or not (p.reason or "").strip()
    ]


def multi_member(gf: GroupsFile) -> list[str]:
    return [str(g.group_id) for g in gf.groups if len(g.members) > 1]


def review_template(gf: GroupsFile, old: ReviewFile | None) -> ReviewFile:
    """One entry per multi-member group; decisions already made for a group ID are kept."""
    kept = {e.group_id: e for e in old.entries} if old else {}
    return ReviewFile(
        set_id=gf.set_id,
        entries=[kept.get(gid, ReviewEntry(group_id=gid)) for gid in multi_member(gf)],
    )


def review_problems(rf: ReviewFile, gf: GroupsFile) -> list[str]:
    out = []
    wanted = set(multi_member(gf))
    have = {e.group_id: e for e in rf.entries}
    for gid in sorted(wanted - set(have)):
        out.append(f"{gid}: a group with two or more members has no review entry")
    for gid, e in sorted(have.items()):
        if gid not in wanted:
            out.append(f"{gid}: not a group with two or more members in the groups file")
        elif e.decision is None or not (e.reason or "").strip():
            out.append(f"{gid}: needs a decision (kept or changed) and a reason")
    return out
