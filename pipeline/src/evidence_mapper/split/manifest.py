"""The split manifest: make (FR-6 to FR-12; AC-4, AC-6, AC-10) and verify (FR-12; AC-7).

`make_split` builds clusters at the reviewed threshold, assigns strata, splits each stratum,
orders each side and writes `data/manifests/splits/<split-id>.json` with exclusive create:
an existing split ID is refused and nothing changes. Committing the file is the lock.

It refuses when:
- the review file is missing, or is for another threshold or MinHash parameters;
- the review items recomputed at the file's decisions include any not yet decided (AC-12);
- a text-bearing attachment over 15 pages has no page ranges in the sections file;
- `docs/experiment-design.md` has uncommitted changes (the manifest cites its commit).

The manifest holds IDs, hashes, parameters, counts and page numbers only (SP-01). JSON is
written with sorted keys, so two runs differ only in `split_id`, `created_at` and `git`.
"""

import json
import re
import subprocess
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from evidence_mapper import __version__
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.split import assign as assign_mod
from evidence_mapper.split import headings as headings_mod
from evidence_mapper.split import review as review_mod
from evidence_mapper.split.cluster import GroupIndex, Merge, MinHashParams, build_clusters
from evidence_mapper.split.strata import LENGTH_BUCKETS, SUBMITTER_GROUPS, Stratum, stratum_for
from evidence_mapper.split.text import (
    CLUSTERING_TEXT_VERSION,
    Freeze,
    SplitInputError,
    attachment_key,
    clustering_texts,
    load_freeze,
    sha256_file,
    splits_dir,
)

DESIGN_DOC = "docs/experiment-design.md"
_SPLIT_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class SplitExistsError(SplitInputError):
    """The split ID is already taken."""


class GitInfo(BaseModel):
    code_commit: str | None = None
    worktree_clean: bool | None = None
    design_commit: str | None = None
    design_sha256: str | None = None
    design_dirty: bool = False


class Member(BaseModel):
    comment_id: str
    clustering_text_sha256: str
    attachment_sha256: list[str]


class SectionRecord(BaseModel):
    pages: list[tuple[int, int]] | None = None
    excluded_pages: list[int] = []
    excluded: str | None = None
    note: str | None = None


class ClusterRecord(BaseModel):
    cluster_id: str
    representative: str
    size: int
    members: list[Member]
    stratum: Stratum
    stratum_key: str
    side: assign_mod.Side
    order: int
    annotate: bool
    sections: dict[str, SectionRecord] = {}


class SplitParams(BaseModel):
    seed: int
    shingle_words: int
    sketch_size: int
    threshold: float
    holdout_share: str
    length_buckets: list[int]
    long_attachment_pages: int
    targets: dict[str, int]
    clustering_text: str
    normalization: str | None
    submitter_groups: dict[str, str]


class SplitManifest(BaseModel):
    split_id: str
    freeze_id: str
    freeze_manifest_sha256: str
    created_at: str
    tool_version: str
    git: GitInfo
    params: SplitParams
    review_sha256: str
    sections_sha256: str | None
    notes: str | None = None
    counts: dict[str, object]
    skipped_merges: list[Merge]
    forced_merges: list[Merge] = []
    clusters: list[ClusterRecord]


# Git


def _git(args: list[str], repo: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", *args], cwd=repo, capture_output=True, text=True, check=False
        )
    except OSError:
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def git_info(repo: Path = REPO_ROOT) -> GitInfo:
    design = repo / DESIGN_DOC
    status = _git(["status", "--porcelain"], repo)
    design_status = _git(["status", "--porcelain", "--", DESIGN_DOC], repo)
    return GitInfo(
        code_commit=_git(["rev-parse", "HEAD"], repo),
        worktree_clean=(status == "") if status is not None else None,
        design_commit=_git(["log", "-1", "--format=%H", "--", DESIGN_DOC], repo) or None,
        design_sha256=sha256_file(design) if design.is_file() else None,
        design_dirty=bool(design_status),
    )


# Split IDs


def next_split_id(splits: Path, freeze_id: str) -> str:
    pattern = re.compile(re.escape(freeze_id) + r"\.split(\d+)\.json$")
    taken = [int(m.group(1)) for p in splits.glob("*.json") if (m := pattern.match(p.name))]
    return f"{freeze_id}.split{max(taken, default=0) + 1}"


def split_path(splits: Path, split_id: str) -> Path:
    if not _SPLIT_ID.match(split_id):
        raise SplitInputError(f"Split ID {split_id!r} may hold only letters, digits, . _ -")
    return splits / f"{split_id}.json"


# Sections


def _section_record(entry: headings_mod.SectionEntry, missing_text: list[int]) -> SectionRecord:
    if entry.excluded:
        return SectionRecord(
            excluded=entry.excluded, excluded_pages=list(range(1, entry.pages_total + 1))
        )
    selected: set[int] = set()
    for start, end in entry.pages or []:
        if end > entry.pages_total:
            raise SplitInputError(
                f"Page range [{start}, {end}] is past the last page ({entry.pages_total})"
            )
        selected.update(range(start, end + 1))
    selected -= set(missing_text)
    excluded = [p for p in range(1, entry.pages_total + 1) if p not in selected]
    return SectionRecord(pages=entry.pages, excluded_pages=excluded, note=entry.note)


# Make


def _checked_inputs(
    freeze: Freeze, splits: Path, threshold: float, params: MinHashParams
) -> tuple[review_mod.ReviewFile, Path, headings_mod.SectionsFile | None, Path | None]:
    rpath = review_mod.review_path(splits, freeze.freeze_id)
    review = review_mod.load_review(rpath)
    if review is None:
        raise SplitInputError(f"No review file at {rpath}: run `split review` first")
    if review.freeze_id != freeze.freeze_id:
        raise SplitInputError(f"Review file is for {review.freeze_id}")
    if review.threshold != threshold or review.minhash != params:
        raise SplitInputError(
            f"Review file is for threshold {review.threshold} and {review.minhash}; "
            f"rerun `split review` at {threshold}"
        )
    spath = headings_mod.sections_path(splits, freeze.freeze_id)
    long_atts = headings_mod.long_attachments(freeze)
    if not long_atts:
        return review, rpath, None, None
    sections = headings_mod.load_sections(spath)
    if sections is None:
        raise SplitInputError(f"No sections file at {spath}: run `split headings` first")
    expected = headings_mod.build_sections(freeze, sections)
    if sorted(expected.attachments) != sorted(sections.attachments):
        raise SplitInputError("Sections file doesn't list every long attachment: rerun headings")
    if unfilled := sections.unfilled():
        raise SplitInputError(f"Sections file has no pages for {', '.join(unfilled)}")
    return review, rpath, sections, spath


def make_split(
    data_dir: Path,
    freeze_id: str,
    *,
    threshold: float,
    params: MinHashParams,
    git: GitInfo,
    split_id: str | None = None,
    now: datetime | None = None,
    notes: str | None = None,
) -> tuple[Path, SplitManifest]:
    if git.design_dirty:
        raise SplitInputError(f"{DESIGN_DOC} has uncommitted changes: commit it first")
    freeze = load_freeze(data_dir, freeze_id)
    splits = splits_dir(data_dir)
    review, rpath, sections, spath = _checked_inputs(freeze, splits, threshold, params)
    sid = split_id or next_split_id(splits, freeze_id)
    out = split_path(splits, sid)
    if out.exists():
        raise SplitExistsError(f"Split {sid} already exists; a split is never overwritten")

    texts = clustering_texts(freeze)
    index = GroupIndex(texts, params)
    if open_items := review_mod.review_items(index, freeze, threshold, review.band, review):
        raise SplitInputError(
            f"{len(open_items)} review items are undecided at the current decisions, e.g. "
            f"{open_items[0].a} / {open_items[0].b}: rerun `split review` and decide them"
        )
    clustering = build_clusters(
        index,
        freeze,
        threshold,
        cannot_link=review.cannot_link(),
        must_link=review.must_link(),
    )
    strata = {
        c.cluster_id: stratum_for(c.representative, texts, freeze) for c in clustering.clusters
    }
    placed = assign_mod.assign({k: s.key for k, s in strata.items()}, params.seed)

    records = []
    for c in clustering.clusters:
        rep = freeze.comments[c.representative]
        secs = {}
        for att in rep.attachments:
            if sections is not None and att.attachment_id in sections.attachments:
                secs[att.attachment_id] = _section_record(
                    sections.attachments[att.attachment_id], att.excluded_pages
                )
        p = placed[c.cluster_id]
        records.append(
            ClusterRecord(
                cluster_id=c.cluster_id,
                representative=c.representative,
                size=len(c.members),
                members=[
                    Member(
                        comment_id=m,
                        clustering_text_sha256=texts[m].text_sha256,
                        attachment_sha256=[
                            attachment_key(a) for a in freeze.comments[m].attachments
                        ],
                    )
                    for m in c.members
                ],
                stratum=strata[c.cluster_id],
                stratum_key=strata[c.cluster_id].key,
                side=p.side,
                order=p.order,
                annotate=p.annotate,
                sections=secs,
            )
        )

    manifest = SplitManifest(
        split_id=sid,
        freeze_id=freeze_id,
        freeze_manifest_sha256=freeze.manifest_sha256,
        created_at=(now or datetime.now(UTC)).isoformat(timespec="seconds"),
        tool_version=__version__,
        git=git,
        params=SplitParams(
            seed=params.seed,
            shingle_words=params.shingle_words,
            sketch_size=params.sketch_size,
            threshold=threshold,
            holdout_share=str(assign_mod.HOLDOUT_SHARE),
            length_buckets=list(LENGTH_BUCKETS),
            long_attachment_pages=headings_mod.LONG_ATTACHMENT_PAGES,
            targets=dict(assign_mod.TARGETS),
            clustering_text=CLUSTERING_TEXT_VERSION,
            normalization=freeze.normalization,
            submitter_groups=dict(SUBMITTER_GROUPS),
        ),
        review_sha256=sha256_file(rpath),
        sections_sha256=sha256_file(spath) if spath else None,
        notes=notes,
        counts=_counts(freeze, index, records),
        skipped_merges=clustering.skipped,
        forced_merges=clustering.forced,
        clusters=records,
    )
    splits.mkdir(parents=True, exist_ok=True)
    data = json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"
    try:
        with out.open("x", encoding="utf-8") as f:
            f.write(data)
    except FileExistsError:
        raise SplitExistsError(
            f"Split {sid} already exists; a split is never overwritten"
        ) from None
    return out, manifest


def _counts(freeze: Freeze, index: GroupIndex, records: list[ClusterRecord]) -> dict[str, object]:
    per_stratum: dict[str, dict[str, int]] = {}
    for r in records:
        row = per_stratum.setdefault(r.stratum_key, {"clusters": 0, "holdout": 0})
        row["clusters"] += 1
        row["holdout"] += r.side == "holdout"
    sides: dict[str, dict[str, int]] = {}
    for side in ("dev", "holdout"):
        mine = [r for r in records if r.side == side]
        sides[side] = {
            "clusters": len(mine),
            "comments": sum(r.size for r in mine),
            "annotate": sum(r.annotate for r in mine),
        }
    return {
        "comments": len(freeze.comments),
        "exact_groups": len(index.groups),
        "clusters": len(records),
        "cluster_sizes": dict(sorted(Counter(r.size for r in records).items())),
        "sides": sides,
        "strata": dict(sorted(per_stratum.items())),
    }


# Verify


class VerifyReport(BaseModel):
    split_id: str
    checked_comments: int
    problems: list[str]

    @property
    def ok(self) -> bool:
        return not self.problems


def load_manifest(path: Path) -> SplitManifest:
    if not path.is_file():
        raise SplitInputError(f"No split manifest at {path}")
    try:
        return SplitManifest.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as err:
        raise SplitInputError(f"Split manifest {path} is not valid: {err}") from None


def verify_split(data_dir: Path, split_id: str) -> VerifyReport:
    """Recompute hashes from the freeze and compare them with the manifest (FR-12).

    Reads clustering text only to hash it; reports differences by comment ID.
    """
    m = load_manifest(split_path(splits_dir(data_dir), split_id))
    freeze = load_freeze(data_dir, m.freeze_id)
    problems: list[str] = []
    if freeze.manifest_sha256 != m.freeze_manifest_sha256:
        problems.append(f"freeze manifest {freeze.manifest_path.name}: SHA-256 differs")
    texts = clustering_texts(freeze)
    seen: Counter[str] = Counter()
    for cluster in m.clusters:
        for member in cluster.members:
            cid = member.comment_id
            seen[cid] += 1
            comment = freeze.comments.get(cid)
            if comment is None:
                problems.append(f"{cid}: in the split but not in the freeze")
                continue
            if texts[cid].text_sha256 != member.clustering_text_sha256:
                problems.append(f"{cid}: clustering text SHA-256 differs")
            for att, recorded in zip(comment.attachments, member.attachment_sha256, strict=False):
                if att.file is None:
                    if recorded != attachment_key(att):
                        problems.append(f"{cid}: attachment {att.n} differs from the split")
                    continue
                path = freeze.files_dir / att.file
                if not path.is_file():
                    problems.append(f"{cid}: attachment {att.n} file is missing")
                elif sha256_file(path) != recorded:
                    problems.append(f"{cid}: attachment {att.n} file SHA-256 differs")
            if len(comment.attachments) != len(member.attachment_sha256):
                problems.append(f"{cid}: attachment count differs")
    for cid in sorted(freeze.comments):
        if seen[cid] == 0:
            problems.append(f"{cid}: in the freeze but in no cluster")
        elif seen[cid] > 1:
            problems.append(f"{cid}: in {seen[cid]} clusters")
    return VerifyReport(split_id=split_id, checked_comments=sum(seen.values()), problems=problems)
