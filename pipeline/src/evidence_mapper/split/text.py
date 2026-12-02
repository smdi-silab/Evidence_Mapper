"""Freeze loading, clustering text and exact groups (spec 005, FR-1, FR-2).

Clustering text v1: the comment's normalized body row, then its attachments' page rows in
attachment `n` order and page order, joined with single spaces. The text is already
normalized by the freeze (normalization v1), so no further cleaning is done here.

The exact key is (SHA-256 of the clustering text, sorted SHA-256s of the comment's attachment
files). Body text alone never groups comments. An attachment with no file has no hash, so it
contributes `missing:<attachment-id>`, which keeps that comment out of every exact group.

Clustering text is held in memory only. It is never logged or written to committed outputs.
"""

import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from pydantic import BaseModel

CLUSTERING_TEXT_VERSION = "v1"


class SplitInputError(Exception):
    """The freeze or a split input file is missing or inconsistent."""


class FreezeAttachment(BaseModel):
    attachment_id: str
    comment_id: str
    n: int
    format: str | None = None
    file: str | None = None
    sha256: str | None = None
    status: str
    reason: str | None = None
    pages_total: int | None = None
    pages_with_text: int | None = None
    excluded_pages: list[int] = []


class FreezeComment(BaseModel):
    comment_id: str
    subtype: str | None = None
    posted_date: str | None = None
    duplicate_comments: int | None = None
    attachments: list[FreezeAttachment] = []


class Freeze(BaseModel):
    """The metadata of a frozen docket, from its manifest (no comment text)."""

    freeze_id: str
    data_dir: Path
    manifest_path: Path
    manifest_sha256: str
    normalization: str | None
    comments: dict[str, FreezeComment]

    @property
    def extracted_dir(self) -> Path:
        return self.data_dir / "extracted" / self.freeze_id

    @property
    def files_dir(self) -> Path:
        return self.data_dir / "raw" / self.freeze_id / "files"


class CommentText(BaseModel):
    comment_id: str
    text: str
    text_sha256: str
    attachment_keys: list[str]
    has_attachment_text: bool

    @property
    def exact_key(self) -> tuple[str, tuple[str, ...]]:
        return (self.text_sha256, tuple(self.attachment_keys))


def splits_dir(data_dir: Path) -> Path:
    """Committed split outputs: IDs, hashes, scores, parameters and page numbers only."""
    return data_dir / "manifests" / "splits"


def work_dir(data_dir: Path, freeze_id: str) -> Path:
    """Local, gitignored files that may hold comment text (review pages, headings)."""
    return data_dir / "work" / "splits" / freeze_id


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load_freeze(data_dir: Path, freeze_id: str) -> Freeze:
    """Read a freeze's manifest. Raises SplitInputError if the freeze is missing."""
    manifest = data_dir / "manifests" / "freezes" / f"{freeze_id}.jsonl"
    if not manifest.is_file():
        raise SplitInputError(f"No freeze manifest at {manifest}")
    rows = _read_jsonl(manifest)
    header = next((r for r in rows if r.get("kind") == "header"), None)
    if header is None or header.get("freeze_id") != freeze_id:
        raise SplitInputError(f"Freeze manifest {manifest} has no header for {freeze_id}")
    comments: dict[str, FreezeComment] = {}
    for row in rows:
        if row.get("kind") == "comment":
            comments[row["item_id"]] = FreezeComment(
                comment_id=row["item_id"],
                subtype=row.get("subtype"),
                posted_date=row.get("posted_date"),
                duplicate_comments=row.get("duplicate_comments"),
            )
    for row in rows:
        if row.get("kind") == "attachment":
            owner = comments.get(row["comment_id"])
            if owner is None:
                raise SplitInputError(f"Attachment {row['attachment_id']} has no comment row")
            owner.attachments.append(FreezeAttachment.model_validate(row))
    for c in comments.values():
        c.attachments.sort(key=lambda a: a.n)
    return Freeze(
        freeze_id=freeze_id,
        data_dir=data_dir,
        manifest_path=manifest,
        manifest_sha256=sha256_file(manifest),
        normalization=header.get("normalization"),
        comments=comments,
    )


def attachment_key(att: FreezeAttachment) -> str:
    return att.sha256 if att.sha256 else f"missing:{att.attachment_id}"


def clustering_texts(freeze: Freeze) -> dict[str, CommentText]:
    """Build every comment's clustering text from the freeze's pages.jsonl (FR-1)."""
    pages_path = freeze.extracted_dir / "pages.jsonl"
    if not pages_path.is_file():
        raise SplitInputError(f"No extracted pages at {pages_path}")
    bodies: dict[str, str] = {}
    att_pages: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for row in _read_jsonl(pages_path):
        if row["source"] == "comment_body":
            bodies[row["item_id"]] = row["text"]
        else:
            att_pages[row["item_id"]].append((row["page"], row["text"]))

    out: dict[str, CommentText] = {}
    for cid in sorted(freeze.comments):
        comment = freeze.comments[cid]
        parts = [bodies[cid]] if bodies.get(cid) else []
        has_attachment_text = False
        for att in comment.attachments:
            pages = sorted(att_pages.get(att.attachment_id, []))
            texts = [t for _, t in pages if t]
            if texts:
                has_attachment_text = True
                parts.extend(texts)
        text = " ".join(parts)
        out[cid] = CommentText(
            comment_id=cid,
            text=text,
            text_sha256=sha256_text(text),
            attachment_keys=sorted(attachment_key(a) for a in comment.attachments),
            has_attachment_text=has_attachment_text,
        )
    return out


def exact_groups(texts: dict[str, CommentText]) -> list[list[str]]:
    """Group comments with identical clustering text and attachment files (FR-2).

    Returns groups of comment IDs, each sorted, ordered by their lowest ID. A comment with a
    missing attachment file always forms its own group.
    """
    by_key: dict[tuple[str, tuple[str, ...]], list[str]] = defaultdict(list)
    singles: list[list[str]] = []
    for cid in sorted(texts):
        ct = texts[cid]
        if any(k.startswith("missing:") for k in ct.attachment_keys):
            singles.append([cid])
        else:
            by_key[ct.exact_key].append(cid)
    groups = [sorted(g) for g in by_key.values()] + singles
    return sorted(groups, key=lambda g: g[0])
