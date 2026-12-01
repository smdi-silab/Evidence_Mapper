"""Hand-made source folders for spec 004 tests: a bulk-download CSV with the real export's 60
columns, plus attachment files. Built at test time; no real comment data.

Comment bodies, titles and authors contain SENTINEL strings so tests can check that none of
them reach manifests, reports, stdout or logs.
"""

import csv
from dataclasses import dataclass, field
from pathlib import Path

COLUMNS = [
    "Document ID", "Agency ID", "Docket ID", "Tracking Number", "Document Type", "Posted Date",
    "Is Withdrawn?", "Federal Register Number", "FR Citation", "Title", "Comment Start Date",
    "Comment Due Date", "Allow Late Comments", "Comment on Document ID", "Effective Date",
    "Implementation Date", "Postmark Date", "Received Date", "Author Date", "Related RIN(s)",
    "Authors", "CFR", "Abstract", "Legacy ID", "Media", "Document Subtype", "Exhibit Location",
    "Exhibit Type", "Additional Field 1", "Additional Field 2", "Topics", "Duplicate Comments",
    "OMB/PRA Approval Number", "Page Count", "Page Length", "Paper Width",
    "Special Instructions", "Source Citation", "Start End Page", "Subject", "First Name",
    "Last Name", "City", "State/Province", "Zip/Postal Code", "Country", "Organization Name",
    "Submitter Representative", "Representative's Address",
    "Representative's City, State & Zip", "Government Agency", "Government Agency Type",
    "Comment", "Category", "Restrict Reason Type", "Restrict Reason", "Reason Withdrawn",
    "Content Files", "Attachment Files", "Display Properties (Name, Label, Tooltip)",
]  # fmt: skip

DOCKET = "EPA-HQ-OW-2099-0010"
BODY_SENTINEL = "SENTINEL-BODY-7f3a we strongly oppose the criteria because"
TITLE_SENTINEL = "SENTINEL-TITLE Comment submitted by Jane Sentinelperson"
AUTHOR_SENTINEL = "Sentinelperson, Jane"


@dataclass
class FakeComment:
    n: int
    body: str = BODY_SENTINEL
    attachments: list[str] = field(default_factory=list)  # extensions, e.g. ["pdf", "txt"]
    duplicate_comments: int = 1
    subtype: str = "Public Comment"

    @property
    def id(self) -> str:
        return f"{DOCKET}-{self.n:04d}"

    def urls(self) -> list[str]:
        return [
            f"https://downloads.regulations.gov/{self.id}/attachment_{i}.{ext}"
            for i, ext in enumerate(self.attachments, start=1)
        ]

    def file_name(self, i: int) -> str:
        return f"{self.id}_attachment_{i}.{self.attachments[i - 1]}"


def write_csv(path: Path, comments: list[FakeComment], docket: str = DOCKET) -> None:
    rows = [
        {
            "Document ID": f"{docket}-0001",
            "Docket ID": docket,
            "Document Type": "Proposed Rule",
            "Posted Date": "2099-01-02T05:00Z",
            "Title": "Fake Water Quality Standards",
            "Document Subtype": "Notice of Proposed Rulemaking (NPRM)",
            "Content Files": f"https://downloads.regulations.gov/{docket}-0001/content.pdf",
        },
        {
            "Document ID": f"{docket}-0002",
            "Docket ID": docket,
            "Document Type": "Supporting & Related Material",
            "Posted Date": "2099-01-02T05:00Z",
            "Title": "Fake Copyrighted Study",
            "Authors": AUTHOR_SENTINEL,
            "Document Subtype": "Publication - Copyrighted Materials",
            "Restrict Reason Type": "Copyrighted",
            "Duplicate Comments": "0",
        },
    ]
    for c in comments:
        rows.append(
            {
                "Document ID": c.id,
                "Docket ID": docket,
                "Document Type": "Public Submission",
                "Posted Date": "2099-03-01T05:00Z",
                "Received Date": "2099-02-20T05:00Z",
                "Title": TITLE_SENTINEL,
                "Comment on Document ID": f"{docket}-0001",
                "Document Subtype": c.subtype,
                "Duplicate Comments": str(c.duplicate_comments),
                "Comment": c.body,
                "Attachment Files": ",".join(c.urls()),
            }
        )
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({col: row.get(col, "") for col in COLUMNS})


def build_source(
    root: Path,
    comments: list[FakeComment],
    files: dict[str, bytes] | None = None,
    csv_name: str = "abc-123.csv",
) -> Path:
    """Write the CSV and the given attachment files (name -> bytes) under `root`."""
    root.mkdir(parents=True, exist_ok=True)
    write_csv(root / csv_name, comments)
    folder = root / "attachments"
    folder.mkdir(exist_ok=True)
    for name, data in (files or {}).items():
        (folder / name).write_bytes(data)
    return root
