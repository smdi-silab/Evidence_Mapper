"""Merge review (spec 005, FR-5 as amended 2026-12-02; AC-11, AC-12).

Review covers only the decisions that change the clusters at threshold τ, recomputed on every
run at the current decisions:
- **merge:** each merge that joins two clusters, with τ <= estimate < τ + band;
- **near-miss:** for each pair of clusters linked by a pair with τ - band <= estimate < τ,
  the closest such pair (cluster pairs already kept apart by a `different` decision are not
  listed again).
Each item records the two clusters' sizes and the exact Jaccard similarity.

Decisions: `same` is a must-link pair (merged even below τ); `different` is a cannot-link
pair (never in one cluster). Decided pairs persist across reruns (`in_band: false` once they
are no longer items). Decisions change the clusters, so the review is rerun until no item is
undecided; `split make` recomputes the items and refuses while any remain.

- The local HTML page (gitignored `data/work/splits/<freeze-id>/`) shows each item's two
  clustering texts side by side, HTML-escaped, with differing words highlighted. It has no
  scripts or remote resources, and a Content-Security-Policy that blocks them (SP-02).
- The committed review file (`<freeze-id>.review.json`) holds IDs, sizes, scores and
  decisions only.

Review happens before any split exists, so a reviewer can't know a comment's side.
"""

import difflib
import html
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from evidence_mapper.split.cluster import GroupIndex, Merge, MinHashParams, build_clusters
from evidence_mapper.split.minhash import exact_jaccard
from evidence_mapper.split.text import Freeze, SplitInputError

REVIEW_BAND = 0.10
HIGHLIGHT_MAX_TOKENS = 20_000

Decision = Literal["same", "different"]


class ReviewPair(BaseModel):
    a: str
    b: str
    kind: Literal["merge", "near_miss"] | None = None
    size_a: int | None = None
    size_b: int | None = None
    estimate: float | None = None
    exact: float | None = None
    in_band: bool = True
    decision: Decision | None = None


class ReviewFile(BaseModel):
    freeze_id: str
    threshold: float
    band: float
    minhash: MinHashParams
    pairs: list[ReviewPair]

    def cannot_link(self) -> list[tuple[str, str]]:
        return [(p.a, p.b) for p in self.pairs if p.decision == "different"]

    def must_link(self) -> list[tuple[str, str]]:
        return [(p.a, p.b) for p in self.pairs if p.decision == "same"]

    def undecided(self) -> list[ReviewPair]:
        return [p for p in self.pairs if p.in_band and p.decision is None]


def review_path(splits: Path, freeze_id: str) -> Path:
    return splits / f"{freeze_id}.review.json"


def load_review(path: Path) -> ReviewFile | None:
    if not path.is_file():
        return None
    try:
        return ReviewFile.model_validate_json(path.read_text(encoding="utf-8"))
    except ValueError as err:
        raise SplitInputError(f"Review file {path} is not valid: {err}") from None


def write_review(path: Path, review: ReviewFile) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = review.model_dump(mode="json")
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def review_items(
    index: GroupIndex,
    freeze: Freeze,
    threshold: float,
    band: float = REVIEW_BAND,
    decisions: ReviewFile | None = None,
) -> list[ReviewPair]:
    """The merges and near-misses that the current decisions leave open (FR-5)."""
    cannot = decisions.cannot_link() if decisions else []
    must = decisions.must_link() if decisions else []
    candidates = index.candidate_pairs(max(threshold - band, 1e-9))
    result = build_clusters(
        index, freeze, threshold, candidates=candidates, cannot_link=cannot, must_link=must
    )
    items = [
        ReviewPair(
            a=m.a, b=m.b, kind="merge", size_a=m.size_a, size_b=m.size_b, estimate=m.similarity
        )
        for m in result.applied
        if m.similarity < threshold + band
    ]
    cluster_of = {m: c.cluster_id for c in result.clusters for m in c.members}
    size = {c.cluster_id: len(c.members) for c in result.clusters}
    apart = {frozenset((cluster_of[x], cluster_of[y])) for x, y in cannot}
    closest: dict[frozenset[str], Merge] = {}
    for m in sorted(candidates, key=lambda p: (-p.similarity, p.a, p.b)):
        if m.similarity >= threshold:
            continue
        key = frozenset((cluster_of[m.a], cluster_of[m.b]))
        if len(key) == 1 or key in apart or key in closest:
            continue
        closest[key] = m
    for m in closest.values():
        items.append(
            ReviewPair(
                a=m.a,
                b=m.b,
                kind="near_miss",
                size_a=size[cluster_of[m.a]],
                size_b=size[cluster_of[m.b]],
                estimate=m.similarity,
            )
        )
    shingle_words = index.params.shingle_words
    return [
        p.model_copy(
            update={
                "estimate": round(p.estimate or 0.0, 4),
                "exact": round(
                    exact_jaccard(index.texts[p.a].text, index.texts[p.b].text, shingle_words), 4
                ),
            }
        )
        for p in items
    ]


def update_review(
    existing: ReviewFile | None,
    freeze_id: str,
    threshold: float,
    band: float,
    params: MinHashParams,
    current: list[ReviewPair],
) -> ReviewFile:
    """Merge the current band pairs into the existing file, keeping every decision."""
    if existing is not None and existing.freeze_id != freeze_id:
        raise SplitInputError(f"Review file is for {existing.freeze_id}, not {freeze_id}")
    old = {(p.a, p.b): p for p in existing.pairs} if existing else {}
    pairs: dict[tuple[str, str], ReviewPair] = {}
    for p in current:
        prior = old.get((p.a, p.b))
        pairs[(p.a, p.b)] = p.model_copy(update={"decision": prior.decision if prior else None})
    for key, p in old.items():
        if key not in pairs and p.decision is not None:
            pairs[key] = p.model_copy(update={"in_band": False})
    return ReviewFile(
        freeze_id=freeze_id,
        threshold=threshold,
        band=band,
        minhash=params,
        pairs=[pairs[k] for k in sorted(pairs)],
    )


def _highlighted(a: str, b: str) -> tuple[str, str]:
    ta, tb = a.split(), b.split()
    if len(ta) + len(tb) > HIGHLIGHT_MAX_TOKENS:
        return html.escape(a), html.escape(b)
    out_a: list[str] = []
    out_b: list[str] = []
    matcher = difflib.SequenceMatcher(a=ta, b=tb, autojunk=False)
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        sa = html.escape(" ".join(ta[i1:i2]))
        sb = html.escape(" ".join(tb[j1:j2]))
        if op == "equal":
            out_a.append(sa)
            out_b.append(sb)
        else:
            if sa:
                out_a.append(f"<mark>{sa}</mark>")
            if sb:
                out_b.append(f"<mark>{sb}</mark>")
    return " ".join(out_a), " ".join(out_b)


def render_html(index: GroupIndex, review: ReviewFile) -> str:
    """The local side-by-side page. Holds comment text: write only under data/work/."""
    parts = [
        "<!DOCTYPE html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">",
        f"<title>Merge review {html.escape(review.freeze_id)} at {review.threshold:.2f}</title>",
        "<style>body{font-family:sans-serif;margin:1.5rem}"
        ".pair{border-top:2px solid #444;margin-top:2rem;padding-top:.5rem}"
        ".cols{display:grid;grid-template-columns:1fr 1fr;gap:1rem}"
        ".cols div{white-space:pre-wrap;font-size:.9rem;max-height:40rem;overflow:auto;"
        "border:1px solid #ccc;padding:.5rem}mark{background:#ffe08a}</style>",
        "</head><body>",
        f"<h1>Merge review: {html.escape(review.freeze_id)}</h1>",
        f"<p>Threshold {review.threshold:.2f}, band ±{review.band:.2f}. "
        f"{len([p for p in review.pairs if p.in_band])} items: merges that would join two "
        "clusters, and the closest near-miss between clusters. Highlighted words differ. "
        "Record each decision as <code>same</code> (merge, even below the threshold) or "
        "<code>different</code> (keep apart) in the committed review file, then rerun the "
        "review until nothing is undecided. This page holds comment text: keep it local.</p>",
    ]
    for n, p in enumerate((p for p in review.pairs if p.in_band), start=1):
        ha, hb = _highlighted(index.texts[p.a].text, index.texts[p.b].text)
        decided = p.decision or "undecided"
        parts += [
            '<section class="pair">',
            f"<h2>{n}. {html.escape(p.a)} / {html.escape(p.b)}</h2>",
            f"<p>{'Merge joining' if p.kind == 'merge' else 'Near-miss between'} clusters of "
            f"{p.size_a} and {p.size_b} comments. Estimate {p.estimate:.3f}; exact Jaccard "
            f"{p.exact:.3f}; decision: <strong>{decided}</strong></p>",
            f'<div class="cols"><div>{ha}</div><div>{hb}</div></div>',
            "</section>",
        ]
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"
