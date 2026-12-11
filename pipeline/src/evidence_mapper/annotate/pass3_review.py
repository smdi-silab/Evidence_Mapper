"""The lead's review of positive pass 3 labels, and adoption (spec 008 FR-7, FR-8, AC-8, AC-9;
ADR 0026 items 3, 4, 6 and 8).

**Page (FR-7).** One card per pair `claude-draft` labeled `DIRECT_CONFLICT`,
`PARTIAL_OR_QUALIFIED_CONFLICT` or `EQUIVALENT` (AC-8), showing the label and both groups'
members (comment, highlighted quote, statement). No stratum, variant or labeler note is shown.
The lead clicks **Agree**, **Not sure**, or one of the other labels ("It's actually …"), with
an optional note. Each click is saved with the card's content hash.

**Readings fixed here.**
- Disagree offers `EQUIVALENT`, `DIRECT_CONFLICT`, `PARTIAL_OR_QUALIFIED_CONFLICT`,
  `RELATED_COMPATIBLE` and `UNRELATED`. `INDETERMINATE` isn't offered: it needs a reason the
  page doesn't ask for; the lead clicks Not sure instead.
- On Disagree the lead's label replaces the agent's. A dimension is kept only when both
  labels are conflicts; subtype is dropped (its meaning depends on the label). No positive
  label requires a field, so FR-7's "goes back for fields" never applies.
- Not sure keeps the agent's label and sets `uncertain`.
- `RELATED_COMPATIBLE`, `UNRELATED` and `INDETERMINATE` labels are adopted unreviewed.

**Adopt (FR-8, AC-9).** Refused while any positive is unanswered or answered on different
content. Writes the reference to the gitignored annotations dir and the committed
`pass3-adoption.json`: label counts, review counts, the second reading's same-label count out
of its pairs, and hashes. No text.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from evidence_mapper.annotate import adjudicate as adj_mod
from evidence_mapper.annotate import groups as groups_mod
from evidence_mapper.annotate import pass3_holdout as p3
from evidence_mapper.annotate import review as review_mod
from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.annotate.inputs import (
    AnnotateError,
    annotations_dir,
    manifests_dir,
    require_holdout,
)
from evidence_mapper.annotate.ls_import import jsonl
from evidence_mapper.annotate.models import CONFLICT_LABELS, PairLabel, PairLabelRecord
from evidence_mapper.split.text import sha256_file

POSITIVE = frozenset(
    {PairLabel.EQUIVALENT, PairLabel.DIRECT_CONFLICT, PairLabel.PARTIAL_OR_QUALIFIED_CONFLICT}
)
OFFERED = (
    PairLabel.EQUIVALENT,
    PairLabel.DIRECT_CONFLICT,
    PairLabel.PARTIAL_OR_QUALIFIED_CONFLICT,
    PairLabel.RELATED_COMPATIBLE,
    PairLabel.UNRELATED,
)
REFERENCE = "claude-draft+lead-review"
PLAIN = {
    PairLabel.EQUIVALENT: "Equivalent (they say the same thing)",
    PairLabel.DIRECT_CONFLICT: "Direct conflict",
    PairLabel.PARTIAL_OR_QUALIFIED_CONFLICT: "Partial or qualified conflict",
    PairLabel.RELATED_COMPATIBLE: "Related, compatible",
    PairLabel.UNRELATED: "Unrelated",
}


class PairAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: Literal["agree", "disagree", "not_sure"]
    label: PairLabel | None = None  # the lead's label on disagree
    note: str | None = None
    content_sha256: str
    at: str


class PairReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    set_id: str
    entries: dict[str, PairAnswer] = {}


def review_path(data_dir: Path, set_id: str) -> Path:
    return annotations_dir(data_dir, set_id) / "review" / "pairs.json"


def load_review(data_dir: Path, set_id: str) -> PairReview:
    path = review_path(data_dir, set_id)
    if not path.is_file():
        return PairReview(set_id=set_id)
    return PairReview.model_validate_json(path.read_text(encoding="utf-8"))


def positives(records: list[PairLabelRecord]) -> list[PairLabelRecord]:
    return [r for r in records if r.label in POSITIVE]


def content_sha256(r: PairLabelRecord, members: dict[str, list[str]]) -> str:
    key = {
        "pair": r.pair_id,
        "label": r.label.value,
        "a": members[r.a],
        "b": members[r.b],
    }
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()


# Page


def render_pairs_page(
    data_dir: Path, set_id: str, token: str, nonce: str
) -> tuple[str, dict[str, str]]:
    """The page and each positive pair's content hash."""
    records = p3.load_labels(data_dir, set_id, p3.FIRST)
    occ = {o.occurrence_id: o for o in adj_mod.load_adjudicated_occurrences(data_dir, set_id)}
    gf = groups_mod.load_groups(data_dir, set_id)
    if gf is None:
        raise AnnotateError("No pass 2 groups for the holdout")
    members = {str(g.group_id): g.members for g in gf.groups}
    manifest = tasks_mod.load_task_manifest(data_dir, set_id)
    texts = review_mod.task_texts(data_dir, set_id)
    review = load_review(data_dir, set_id)
    e = review_mod._e

    def member_html(oid: str) -> str:
        o = occ[oid]
        rng = review_mod._task_ranges(manifest.task(o.comment_id), o.spans)
        return (
            f"<div class='status'>{e(o.comment_id)}</div>"
            f"<div class='quote'>{e(review_mod._slice(texts[o.comment_id], rng))}</div>"
            f"<div class='statement'>{e(o.normalized_statement)}</div>"
        )

    hashes: dict[str, str] = {}
    sections = []
    for r in sorted(positives(records), key=lambda x: x.pair_id):
        sha = content_sha256(r, members)
        hashes[r.pair_id] = sha
        prior = review.entries.get(r.pair_id)
        val = ""
        if prior and prior.content_sha256 == sha:
            val = prior.answer if prior.answer != "disagree" else f"disagree:{prior.label}"
        others = "".join(
            f"<button data-answer='disagree:{lab.value}'>{e(PLAIN[lab])}</button>"
            for lab in OFFERED
            if lab != r.label
        )
        body = (
            "<p><strong>One side</strong></p>"
            + "".join(member_html(m) for m in members[r.a])
            + "<p><strong>Other side</strong></p>"
            + "".join(member_html(m) for m in members[r.b])
        )
        sections.append(
            f"<section data-unit='{e(r.pair_id)}' hidden><main><div class='cards'>"
            f"<div class='card' id='card-{e(r.pair_id)}' data-id='{e(r.pair_id)}' "
            f"data-route='/answer' data-val='{e(val)}'>"
            f"<div class='kind'>Labeled: {e(PLAIN[r.label])}</div>{body}"
            "<div><button data-answer='agree'>Agree</button>"
            "<button data-answer='not_sure'>Not sure</button></div>"
            f"<div>It's actually: {others}</div>"
            f"<textarea placeholder='Note (optional)'>{e((prior.note or '') if prior else '')}"
            "</textarea><div class='status'></div></div></div></main></section>"
        )
    answered = sum(
        1
        for pid, sha in hashes.items()
        if pid in review.entries and review.entries[pid].content_sha256 == sha
    )
    page = review_mod._page(
        "Holdout review, pass 3 positive labels",
        token,
        nonce,
        sections,
        {"answered": answered, "total": len(hashes)},
        "Each card is a pair labeled as equivalent or as a conflict. Agree if the label is "
        "right; if not, click the right label under “It's actually”; Not sure keeps it, "
        "marked uncertain. Every click is saved.",
    )
    return page, hashes


def record_answer(
    data_dir: Path, set_id: str, hashes: dict[str, str], body: dict[str, Any]
) -> dict[str, Any]:
    pid = body.get("id")
    if pid not in hashes:
        raise AnnotateError("unknown pair")
    raw = str(body.get("answer") or "")
    label: PairLabel | None = None
    if raw in ("agree", "not_sure"):
        answer = raw
    elif raw.startswith("disagree:"):
        try:
            label = PairLabel(raw.split(":", 1)[1])
        except ValueError:
            raise AnnotateError("unknown label") from None
        if label not in OFFERED:
            raise AnnotateError("that label isn't offered here")
        answer = "disagree"
    else:
        raise AnnotateError("answer must be agree, not_sure or disagree:<label>")
    review = load_review(data_dir, set_id)
    note = str(body.get("note") or "").strip() or None
    review.entries[pid] = PairAnswer(
        answer=answer,  # type: ignore[arg-type]
        label=label,
        note=note,
        content_sha256=hashes[pid],
        at=datetime.now(UTC).isoformat(timespec="seconds"),
    )
    review_mod._write_json(review_path(data_dir, set_id), review.model_dump(mode="json"))
    answered = sum(
        1
        for p, sha in hashes.items()
        if p in review.entries and review.entries[p].content_sha256 == sha
    )
    return {"answered": answered, "total": len(hashes)}


def pairs_server(data_dir: Path, set_id: str, port: int = 0) -> review_mod.ReviewServer:
    require_holdout(set_id, "review-pairs")
    state: dict[str, dict[str, str]] = {}

    def render(token: str, nonce: str) -> str:
        page, hashes = render_pairs_page(data_dir, set_id, token, nonce)
        state["hashes"] = hashes
        return page

    render("", "")
    return review_mod.ReviewServer(
        render,
        {"/answer": lambda body: record_answer(data_dir, set_id, state["hashes"], body)},
        port,
    )


# Apply and adopt


def apply_review(
    records: list[PairLabelRecord],
    review: PairReview,
    members: dict[str, list[str]],
) -> tuple[list[PairLabelRecord], Counter[str]]:
    """AC-9: refuses an unanswered or stale positive; returns the reference and counts."""
    out: list[PairLabelRecord] = []
    counts: Counter[str] = Counter()
    problems: list[str] = []
    for r in records:
        if r.label not in POSITIVE:
            out.append(r.model_copy(update={"annotator": REFERENCE}))
            continue
        a = review.entries.get(r.pair_id)
        if a is None or a.content_sha256 != content_sha256(r, members):
            problems.append(r.pair_id)
            continue
        counts[a.answer] += 1
        if a.answer == "agree":
            out.append(r.model_copy(update={"annotator": REFERENCE}))
        elif a.answer == "not_sure":
            out.append(r.model_copy(update={"annotator": REFERENCE, "uncertain": True}))
        else:
            assert a.label is not None
            keep_dim = r.label in CONFLICT_LABELS and a.label in CONFLICT_LABELS
            out.append(
                PairLabelRecord.model_validate(
                    {
                        **r.model_dump(),
                        "annotator": REFERENCE,
                        "label": a.label,
                        "subtype": None,
                        "dimension": r.dimension if keep_dim else None,
                        "indeterminate_reason": None,
                    }
                )
            )
    if problems:
        raise AnnotateError(
            "Not adopted: positive labels not yet reviewed (or changed since):\n"
            + "\n".join(f"  {p}" for p in problems)
        )
    return out, counts


class Pass3Adoption(BaseModel):
    """Committed: counts and hashes only."""

    model_config = ConfigDict(extra="forbid")

    set_id: str
    adopted_at: str
    pairs: int
    labels: dict[str, int]
    positives: int
    review: dict[str, int]  # agree, disagree, not_sure
    second_reading_pairs: int
    second_reading_same_label: int
    labels_sha256: str
    review_sha256: str
    reference_sha256: str
    pass3_record_sha256: str


def reference_path(data_dir: Path, set_id: str) -> Path:
    return annotations_dir(data_dir, set_id) / adj_mod.ADJUDICATED / "pass3.pair_labels.jsonl"


def adoption_path(data_dir: Path, set_id: str) -> Path:
    return manifests_dir(data_dir, set_id) / "pass3-adoption.json"


def adopt(data_dir: Path, set_id: str) -> tuple[Path, Pass3Adoption]:
    require_holdout(set_id, "pass3-adopt")
    rec = p3.load_record(data_dir, set_id)
    if rec is None or p3.FIRST not in rec.imports:
        raise AnnotateError("No imported pass 3 labels from claude-draft")
    if p3.SECOND not in rec.imports:
        raise AnnotateError("The second reading (claude-draft-2) isn't imported yet")
    records = p3.load_labels(data_dir, set_id, p3.FIRST)
    gf = groups_mod.load_groups(data_dir, set_id)
    if gf is None:
        raise AnnotateError("No pass 2 groups for the holdout")
    members = {str(g.group_id): g.members for g in gf.groups}
    review = load_review(data_dir, set_id)
    reference, counts = apply_review(records, review, members)
    path = reference_path(data_dir, set_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(jsonl(reference), encoding="utf-8")
    first = {r.pair_id: r.label for r in records}
    second = p3.load_labels(data_dir, set_id, p3.SECOND)
    same = sum(1 for r in second if first.get(r.pair_id) == r.label)
    labels = Counter(r.label.value for r in reference)
    out = Pass3Adoption(
        set_id=set_id,
        adopted_at=datetime.now(UTC).isoformat(timespec="seconds"),
        pairs=len(reference),
        labels={lab.value: labels.get(lab.value, 0) for lab in PairLabel},
        positives=len(positives(records)),
        review={k: counts.get(k, 0) for k in ("agree", "disagree", "not_sure")},
        second_reading_pairs=len(second),
        second_reading_same_label=same,
        labels_sha256=rec.imports[p3.FIRST].raw_sha256,
        review_sha256=sha256_file(review_path(data_dir, set_id))
        if review_path(data_dir, set_id).is_file()
        else "",
        reference_sha256=sha256_file(path),
        pass3_record_sha256=sha256_file(p3.record_path(data_dir, set_id)),
    )
    ap = adoption_path(data_dir, set_id)
    ap.write_text(
        json.dumps(out.model_dump(mode="json"), indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return ap, out
