"""Merge review (spec 005, FR-5).

At a chosen threshold τ, every pair of exact groups with τ − band ≤ estimate < τ + band is
put up for review. For these few pairs the exact Jaccard similarity is computed too, so a
borderline call doesn't rest on an estimate.

- The local HTML page (gitignored `data/work/splits/<freeze-id>/`) shows each pair's two
  clustering texts side by side, HTML-escaped, with differing words highlighted. It has no
  scripts or remote resources, and a Content-Security-Policy that blocks them (SP-02).
- The committed review file (`<freeze-id>.review.json`) holds IDs, scores and decisions only.
  `decision` is `same`, `different` or null; `different` makes a cannot-link pair.
- Rerunning keeps every earlier decision, by pair, even for pairs now outside the band: a
  `different` decision must survive a lower threshold. Band pairs not yet in the file are
  added as null.

Review happens before any split exists, so a reviewer can't know a comment's side.
"""

import difflib
import html
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from evidence_mapper.split.cluster import GroupIndex, MinHashParams
from evidence_mapper.split.minhash import exact_jaccard
from evidence_mapper.split.text import SplitInputError

REVIEW_BAND = 0.10
HIGHLIGHT_MAX_TOKENS = 20_000

Decision = Literal["same", "different"]


class ReviewPair(BaseModel):
    a: str
    b: str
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


def band_pairs(index: GroupIndex, threshold: float, band: float = REVIEW_BAND) -> list[ReviewPair]:
    low = max(threshold - band, 1e-9)
    out = []
    for m in index.candidate_pairs(low):
        if m.similarity >= threshold + band:
            continue
        exact = exact_jaccard(
            index.texts[m.a].text, index.texts[m.b].text, index.params.shingle_words
        )
        out.append(ReviewPair(a=m.a, b=m.b, estimate=round(m.similarity, 4), exact=round(exact, 4)))
    return out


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
        f"{len([p for p in review.pairs if p.in_band])} pairs. Highlighted words differ. "
        "Record each decision as <code>same</code> or <code>different</code> in the committed "
        "review file. This page holds comment text: keep it local.</p>",
    ]
    for n, p in enumerate((p for p in review.pairs if p.in_band), start=1):
        ha, hb = _highlighted(index.texts[p.a].text, index.texts[p.b].text)
        decided = p.decision or "undecided"
        parts += [
            '<section class="pair">',
            f"<h2>{n}. {html.escape(p.a)} / {html.escape(p.b)}</h2>",
            f"<p>Estimate {p.estimate:.3f}; exact Jaccard {p.exact:.3f}; "
            f"decision: <strong>{decided}</strong></p>",
            f'<div class="cols"><div>{ha}</div><div>{hb}</div></div>',
            "</section>",
        ]
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"
