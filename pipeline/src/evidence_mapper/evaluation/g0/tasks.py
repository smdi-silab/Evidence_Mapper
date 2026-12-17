"""G0 reader task files (g0-unit design Decisions 1 and 3; task 3.2).

One Markdown file per (unit, comment), in the gitignored `data/work/g0/<set-id>/tasks/<unit>/`:
the instructions path, then the comment in one `<comment_data>` block (the model client's
data tag, escaped the same way; SP-02).

- **U1:** the task text exactly as built (`annotate/tasks.py`), so readers can quote it.
- **U2 and U3:** each segment's header line, then one line per grid sentence,
  `[<unit-id>] <text>`.
- **U4:** the same, one line per grid passage.

The grid comes from the committed grids file. Before anything is written, each comment's
rebuilt text must hash to the grid's `text_sha256` and its rebuilt grid must equal the
committed one, so the unit IDs readers see are exactly the grid's.
"""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation.g0.grid import CommentGrid, GridsFile, comment_grid
from evidence_mapper.models.client import DATA_TAG, escape_data


class Unit(StrEnum):
    u1 = "u1"
    u2 = "u2"
    u3 = "u3"
    u4 = "u4"


INSTRUCTIONS_DIR = Path("docs") / "g0"


def instructions_path(unit: Unit) -> Path:
    """Repo-relative path of a unit's reader instructions."""
    return INSTRUCTIONS_DIR / f"reader-{unit}.md"


class TaskFileError(Exception):
    pass


def tasks_dir(data_dir: Path, set_id: str, unit: Unit) -> Path:
    return data_dir / "work" / "g0" / set_id / "tasks" / str(unit)


def header_line(text: str, task_start: int) -> str:
    """The segment's header line: the line just before the page text."""
    end = task_start - 1  # the newline after the header
    line = text[text.rfind("\n", 0, end) + 1 : end]
    if not (line.startswith("[") and line.endswith("]")):
        raise TaskFileError("a segment has no header line before it")
    return line


def one_line(piece: str) -> str:
    return " ".join(piece.split())


def unit_lines(task: BuiltTask, grid: CommentGrid, unit: Unit) -> list[str]:
    """The data block's lines for a gridded unit: headers, then `[<unit-id>] <text>`."""
    units = grid.sentences if unit in (Unit.u2, Unit.u3) else grid.passages
    lines: list[str] = []
    for i, seg in enumerate(task.record.segments):
        lines.append(header_line(task.text, seg.task_start))
        for u in units:
            if u.segment == i:
                lines.append(f"[{u.unit_id}] {one_line(task.text[u.start : u.end])}")
    return lines


def render(task: BuiltTask, grid: CommentGrid | None, unit: Unit) -> str:
    cid = task.record.comment_id
    if unit == Unit.u1:
        body = task.text
    else:
        assert grid is not None
        body = "\n".join(unit_lines(task, grid, unit))
    return "\n".join(
        [
            f"# G0 task: {unit}, {cid}",
            "",
            f"Instructions: `{instructions_path(unit).as_posix()}`",
            "",
            f'<{DATA_TAG} id="{cid}">',
            escape_data(body),
            f"</{DATA_TAG}>",
            "",
        ]
    )


def check_grids(tasks: list[BuiltTask], grids: GridsFile) -> list[str]:
    """Problems (IDs only) if the rebuilt texts or grids differ from the committed file."""
    problems: list[str] = []
    by_id = {c.comment_id: c for c in grids.comments}
    built = {t.record.comment_id for t in tasks}
    problems += [
        f"{cid}: in the grids file but not in the set" for cid in by_id if cid not in built
    ]
    for t in tasks:
        cid = t.record.comment_id
        g = by_id.get(cid)
        if g is None:
            problems.append(f"{cid}: not in the grids file")
        elif g.text_sha256 != t.record.text_sha256:
            problems.append(f"{cid}: task text differs from the grids file's hash")
        elif comment_grid(t) != g:
            problems.append(f"{cid}: rebuilt grid differs from the grids file")
    return problems


def unit_ids(grid: CommentGrid, unit: Unit) -> list[str]:
    if unit == Unit.u1:
        return []
    units = grid.sentences if unit in (Unit.u2, Unit.u3) else grid.passages
    return [u.unit_id for u in units]


def write_tasks(
    data_dir: Path, set_id: str, unit: Unit, tasks: list[BuiltTask], grids: GridsFile
) -> tuple[list[Path], int]:
    """Write every task file for one unit. An existing file is left alone if identical and
    refused otherwise, so a reader never gets a task that changed under it. Returns the
    paths and how many comments needed their data tag escaped."""
    problems = check_grids(tasks, grids)
    if not (REPO_ROOT / instructions_path(unit)).is_file():
        problems.append(f"no instructions file {instructions_path(unit).as_posix()}")
    if problems:
        raise TaskFileError("Refused, nothing written:\n  " + "\n  ".join(problems))
    out = tasks_dir(data_dir, set_id, unit)
    bodies: dict[Path, str] = {}
    escaped = 0
    for t in tasks:
        cid = t.record.comment_id
        grid = grids.comment(cid)
        body = render(t, grid, unit)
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
