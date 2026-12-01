"""Helpers for downloading attachments in a browser (spec 004, plan "Download helpers").

`downloads.regulations.gov` refuses scripted downloads (HTTP 403, spec 003), and the site names
each file `<comment-id>_attachment_<n>.<ext>`. So:

- `render_links_html` writes a page of plain links to click, grouped by comment.
- `collect` moves files with exactly those names from a folder such as ~/Downloads into the
  source folder's `attachments/`. It never overwrites, never renames and never guesses.

Neither touches the network, and neither writes comment text: the page holds IDs and URLs only.
"""

import html
import re
import shutil
from pathlib import Path

from pydantic import BaseModel, Field

from evidence_mapper.acquisition.sources.base import AttachmentRef, DocketRecord
from evidence_mapper.acquisition.sources.csv_export import ATTACHMENTS_DIR, attachment_file_name

_BROWSER_DUPLICATE = re.compile(r" ?\(\d+\)(?=\.[^.]+$)")


def wanted_refs(record: DocketRecord, comment_ids: list[str] | None = None) -> list[AttachmentRef]:
    keep = set(comment_ids) if comment_ids is not None else None
    return [
        ref
        for c in record.comments()
        if keep is None or c.item_id in keep
        for ref in c.attachments
        if ref.url
    ]


def _file_name(ref: AttachmentRef) -> str:
    return attachment_file_name(ref.comment_id, ref.n, ref.format)


def render_links_html(record: DocketRecord, refs: list[AttachmentRef], title_note: str) -> str:
    present = sum(1 for r in refs if r.file is not None)
    groups: dict[str, list[AttachmentRef]] = {}
    for ref in refs:
        groups.setdefault(ref.comment_id, []).append(ref)
    parts = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        f"<title>Attachments: {html.escape(record.docket_id)}</title>",
        "<style>body{font:15px/1.5 system-ui,sans-serif;max-width:52rem;margin:2rem auto;"
        "padding:0 1rem}li{margin:.2rem 0}.have{color:#777}code{font-size:90%}</style>",
        "</head><body>",
        f"<h1>Attachments to download: {html.escape(record.docket_id)}</h1>",
        f"<p>{len(refs)} attachment(s) from {len(groups)} comment(s){html.escape(title_note)}; "
        f"{present} already in <code>{ATTACHMENTS_DIR}/</code> (greyed out).</p>",
        "<p>Click each link; your browser saves it as "
        "<code>&lt;comment-id&gt;_attachment_&lt;n&gt;.&lt;ext&gt;</code>. Then run "
        f"<code>uv run evidence-mapper collect-attachments {html.escape(record.docket_id)}</code>"
        ".</p>",
    ]
    for comment_id, group in groups.items():
        parts.append(f"<h2>{html.escape(comment_id)}</h2><ul>")
        for ref in group:
            cls = ' class="have"' if ref.file is not None else ""
            url = html.escape(ref.url or "", quote=True)
            parts.append(f'<li{cls}><a href="{url}">{html.escape(_file_name(ref))}</a></li>')
        parts.append("</ul>")
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


class CollectResult(BaseModel):
    moved: list[str] = Field(default_factory=list)
    already_present: list[str] = Field(default_factory=list)
    still_missing: list[str] = Field(default_factory=list)
    near_misses: list[str] = Field(default_factory=list)


def collect(record: DocketRecord, refs: list[AttachmentRef], from_dir: Path) -> CollectResult:
    """Move files named exactly as expected from `from_dir` into `<source>/attachments/`."""
    dest = record.source_root / ATTACHMENTS_DIR
    dest.mkdir(exist_ok=True)
    expected = {_file_name(r).lower(): _file_name(r) for r in refs}
    result = CollectResult()
    found: set[str] = set()
    for path in sorted(from_dir.iterdir()) if from_dir.is_dir() else []:
        if path.is_symlink() or not path.is_file():
            continue
        key = path.name.lower()
        if key in expected:
            found.add(key)
            target = dest / path.name
            if target.exists() or (dest / expected[key]).exists():
                result.already_present.append(path.name)
                continue
            shutil.move(path, target)
            result.moved.append(path.name)
        elif _BROWSER_DUPLICATE.sub("", key) in expected:
            result.near_misses.append(path.name)
    on_disk = {p.name.lower() for p in dest.iterdir()} if dest.is_dir() else set()
    result.still_missing = sorted(name for key, name in expected.items() if key not in on_disk)
    return result
