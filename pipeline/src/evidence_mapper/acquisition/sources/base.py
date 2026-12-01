"""Normalized docket record and the source adapter protocol (spec 004, FR-2; ADR 0009, 0014).

Fields a source doesn't provide are `None`, never guessed. Comment bodies are raw comment text:
they go to the gitignored `data/extracted/` only, never to manifests or logs.
"""

from datetime import date
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field


class SourceError(Exception):
    """The source can't be read at all (for example, no CSV, or a required column is missing).
    The message names files and columns, never content."""


class SourceInfo(BaseModel):
    adapter: str
    adapter_version: str
    obtained: str
    obtained_on: date | None = None


class AttachmentRef(BaseModel):
    """One attachment a comment refers to, and the local file that matched it, if any."""

    attachment_id: str  # <comment-id>_attachment_<n>
    comment_id: str
    n: int
    url: str | None = None
    format: str
    file: Path | None = None


class Item(BaseModel):
    """One docket item: a public comment, or a document (rule, supporting material)."""

    item_id: str
    kind: Literal["comment", "document"]
    document_type: str | None = None
    subtype: str | None = None
    posted_date: str | None = None
    received_date: str | None = None
    comment_on: str | None = None
    duplicate_comments: int | None = None
    restricted: str | None = None
    body: str | None = None
    attachments: list[AttachmentRef] = Field(default_factory=list)


ProblemKind = Literal["unparsable_reference", "unmatched_file", "near_miss", "symlink"]


class SourceProblem(BaseModel):
    """Something in the source that couldn't be used. `name` is a file name or URL, never
    content."""

    kind: ProblemKind
    name: str
    item_id: str | None = None


class DocketRecord(BaseModel):
    docket_id: str
    source: SourceInfo
    source_root: Path
    metadata_files: list[Path]
    items: list[Item]
    problems: list[SourceProblem] = Field(default_factory=list)

    def comments(self) -> list[Item]:
        return [i for i in self.items if i.kind == "comment"]

    def documents(self) -> list[Item]:
        return [i for i in self.items if i.kind == "document"]


class SourceAdapter(Protocol):
    name: str
    version: str

    def read(self) -> DocketRecord: ...
