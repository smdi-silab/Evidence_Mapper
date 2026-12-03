"""Strata (spec 005, FR-7), computed from each cluster's representative.

- Length: clustering-text characters, bucketed `<200`, `200-1000`, `1000-5000`, `>5000`.
- Attachment: whether the comment has extracted attachment text.
- Submitter group: from the freeze manifest's subtype, through the explicit table below
  (built from EPA-HQ-OW-2023-0222.v1's seven subtype values). Any comment with
  `duplicate_comments > 1` is also `campaign`. An unknown or missing subtype is an error that
  names the value: it is metadata, not comment text.
- Long attachment: any attachment over 15 pages.
"""

from pydantic import BaseModel

from evidence_mapper.split.headings import is_long
from evidence_mapper.split.text import CommentText, Freeze, SplitInputError

LENGTH_BUCKETS = (200, 1000, 5000)

SUBMITTER_GROUPS: dict[str, str] = {
    "Public Comment": "individual",
    "Late Comment": "individual",
    "Company/Organization Comment": "organization",
    "Government Local": "government",
    "Government State": "government",
    "Government Federal": "government",
    "Mass Mail Campaign": "campaign",
}


class Stratum(BaseModel):
    length: str
    attachment: bool
    submitter: str
    long_attachment: bool

    @property
    def key(self) -> str:
        return (
            f"len={self.length}|att={'yes' if self.attachment else 'no'}"
            f"|sub={self.submitter}|long={'yes' if self.long_attachment else 'no'}"
        )


def length_bucket(chars: int) -> str:
    low, mid, high = LENGTH_BUCKETS
    if chars < low:
        return f"<{low}"
    if chars < mid:
        return f"{low}-{mid}"
    if chars <= high:
        return f"{mid}-{high}"
    return f">{high}"


def submitter_group(subtype: str | None, duplicate_comments: int | None) -> str:
    if duplicate_comments is not None and duplicate_comments > 1:
        return "campaign"
    if subtype is None or subtype not in SUBMITTER_GROUPS:
        raise SplitInputError(
            f"Unknown submitter subtype {subtype!r}: add it to SUBMITTER_GROUPS in strata.py"
        )
    return SUBMITTER_GROUPS[subtype]


def stratum_for(representative: str, texts: dict[str, CommentText], freeze: Freeze) -> Stratum:
    comment = freeze.comments[representative]
    ct = texts[representative]
    return Stratum(
        length=length_bucket(len(ct.text)),
        attachment=ct.has_attachment_text,
        submitter=submitter_group(comment.subtype, comment.duplicate_comments),
        long_attachment=any(is_long(a) for a in comment.attachments),
    )
