"""Which side is a comment on? (spec 005, FR-13; AC-9)

Later stages ask this module, and only this module, whether a comment is development or
holdout, so no stage decides that on its own. The manifest is validated as it loads.
"""

from pathlib import Path

from pydantic import BaseModel

from evidence_mapper.split.assign import Side
from evidence_mapper.split.manifest import SplitManifest, load_manifest


class NotInSplit(KeyError):
    """The comment ID is not in this split."""


class Assignment(BaseModel):
    side: Side
    cluster_id: str
    representative: str
    annotate: bool


class SplitIndex:
    def __init__(self, manifest: SplitManifest) -> None:
        self.manifest = manifest
        self._by_comment: dict[str, Assignment] = {}
        for c in manifest.clusters:
            a = Assignment(
                side=c.side,
                cluster_id=c.cluster_id,
                representative=c.representative,
                annotate=c.annotate,
            )
            for m in c.members:
                self._by_comment[m.comment_id] = a

    @classmethod
    def load(cls, path: Path) -> "SplitIndex":
        return cls(load_manifest(path))

    @property
    def split_id(self) -> str:
        return self.manifest.split_id

    def assignment(self, comment_id: str) -> Assignment:
        try:
            return self._by_comment[comment_id]
        except KeyError:
            raise NotInSplit(comment_id) from None

    def comment_ids(self, side: Side) -> list[str]:
        return sorted(c for c, a in self._by_comment.items() if a.side == side)
