"""G0b reader task files (g0b-acceptability task 3.2), in G0's format.

One Markdown file per comment, in the gitignored `data/work/g0b/<set>/tasks/`: the
instructions path (`docs/g0b/reader-u2m.md`), then the comment in one `<comment_data>` block,
each segment's header line followed by one `[<unit-id>] <text>` line per grid sentence (G0's
U2 lines, `evaluation/g0/tasks.py`).

- **dev30:** G0's committed dev30 grids, checked with G0's `check_grids`.
- **anchor:** `anchor.grids.json`. A cut comment shows only its kept sentences, and the
  segments after the last kept sentence are left out.

Before anything is written, each comment's rebuilt text must hash to its grid's
`text_sha256` and its rebuilt (and cut) grid must equal the committed one, so the unit IDs a
reader sees are exactly the grid's. An existing file is left alone if identical and refused
otherwise.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation.g0.grid import CommentGrid, GridsFile, comment_grid
from evidence_mapper.evaluation.g0.tasks import check_grids, header_line, one_line
from evidence_mapper.evaluation.g0b.anchor_set import AnchorGridsFile, cut_grid
from evidence_mapper.models.client import DATA_TAG, escape_data

INSTRUCTIONS = Path("docs") / "g0b" / "reader-u2m.md"


class G0bSet(StrEnum):
    dev30 = "dev30"
    anchor = "anchor"


class TaskFileError(Exception):
    pass


def tasks_dir(data_dir: Path, which: G0bSet) -> Path:
    return data_dir / "work" / "g0b" / str(which) / "tasks"


def lines(task: BuiltTask, grid: CommentGrid, *, cut: bool) -> list[str]:
    """Header lines and `[<unit-id>] <text>` lines. With `cut`, segments after the last kept
    sentence are left out."""
    last = max((s.segment for s in grid.sentences), default=-1)
    out: list[str] = []
    for i, seg in enumerate(task.record.segments):
        if cut and i > last:
            break
        out.append(header_line(task.text, seg.task_start))
        for s in grid.sentences:
            if s.segment == i:
                out.append(f"[{s.unit_id}] {one_line(task.text[s.start : s.end])}")
    return out


def render(task: BuiltTask, grid: CommentGrid, *, cut: bool) -> str:
    cid = task.record.comment_id
    head = [
        f"# G0b task: u2m, {cid}",
        "",
        f"Instructions: `{INSTRUCTIONS.as_posix()}`",
        "",
    ]
    if cut:
        head += [
            f"This comment is cut to its first {len(grid.sentences)} sentences. "
            "Read only the sentences below.",
            "",
        ]
    return "\n".join(
        [
            *head,
            f'<{DATA_TAG} id="{cid}">',
            escape_data("\n".join(lines(task, grid, cut=cut))),
            f"</{DATA_TAG}>",
            "",
        ]
    )


def check_anchor_grids(tasks: list[BuiltTask], grids: AnchorGridsFile) -> list[str]:
    """Problems (IDs only) if the rebuilt texts or cut grids differ from the committed file."""
    problems: list[str] = []
    by_id = {c.comment_id: c for c in grids.comments}
    built = {t.record.comment_id for t in tasks}
    problems += [
        f"{cid}: in the grids file but not in the anchor" for cid in by_id if cid not in built
    ]
    for t in tasks:
        cid = t.record.comment_id
        g = by_id.get(cid)
        if g is None:
            problems.append(f"{cid}: not in the grids file")
            continue
        if g.text_sha256 != t.record.text_sha256:
            problems.append(f"{cid}: task text differs from the grids file's hash")
            continue
        full = comment_grid(t)
        want = cut_grid(full, len(g.sentences)) if cid in grids.cuts else full
        if want != g:
            problems.append(f"{cid}: rebuilt grid differs from the grids file")
    return problems


def write_tasks(
    data_dir: Path, which: G0bSet, tasks: list[BuiltTask], grids: GridsFile
) -> tuple[list[Path], int]:
    """Write every task file for one set. Returns the paths and how many comments needed
    their data tag escaped."""
    if isinstance(grids, AnchorGridsFile):
        problems = check_anchor_grids(tasks, grids)
        cuts = set(grids.cuts)
    else:
        problems = check_grids(tasks, grids)
        cuts = set()
    if not (REPO_ROOT / INSTRUCTIONS).is_file():
        problems.append(f"no instructions file {INSTRUCTIONS.as_posix()}")
    if problems:
        raise TaskFileError("Refused, nothing written:\n  " + "\n  ".join(problems))
    out = tasks_dir(data_dir, which)
    bodies: dict[Path, str] = {}
    escaped = 0
    for t in tasks:
        cid = t.record.comment_id
        body = render(t, grids.comment(cid), cut=cid in cuts)
        if escape_data(t.text) != t.text:
            escaped += 1
        path = out / f"{cid}.md"
        if path.exists() and path.read_text(encoding="utf-8") != body:
            problems.append(f"{path} exists with different content")
        bodies[path] = body
    if problems:
        raise TaskFileError("Refused, nothing written:\n  " + "\n  ".join(problems))
    out.mkdir(parents=True, exist_ok=True)
    for path, body in bodies.items():
        if not path.exists():
            path.write_text(body, encoding="utf-8")
    return list(bodies), escaped
