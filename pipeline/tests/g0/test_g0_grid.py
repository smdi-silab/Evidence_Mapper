"""g0-unit tasks 2.2 and 2.4: the grids and the anchor order, on hand-made texts."""

from evidence_mapper.annotate.tasks import BuiltTask, Segment, TaskRecord
from evidence_mapper.evaluation.g0.grid import (
    AnchorRule,
    anchor_order,
    comment_grid,
    passage_grid,
    sentence_grid,
)

CID = "C-1"


def _task(*pages: str) -> BuiltTask:
    """A task text with a header line per page, like `annotate.tasks.build_task`."""
    parts, segments, pos = [], [], 0
    for i, page in enumerate(pages):
        prefix = ("\n\n" if i else "") + f"[Page {i + 1}]\n"
        parts.append(prefix)
        pos += len(prefix)
        segments.append(Segment(doc_id="d", page=i + 1, task_start=pos, task_end=pos + len(page)))
        parts.append(page)
        pos += len(page)
    text = "".join(parts)
    record = TaskRecord(
        comment_id=CID,
        cluster_id="cl",
        text_sha256="0" * 64,
        text_length=len(text),
        page_chars=sum(len(p) for p in pages),
        segments=segments,
    )
    return BuiltTask(record=record, text=text)


def _sentence(n: int) -> str:
    """A sentence of exactly n characters: a capital, then lowercase, then a full stop."""
    return "A" + ("x" * (n - 2)) + "."


def test_every_sentence_is_on_the_grid_unfiltered() -> None:
    # "Thank you." is boilerplate and "Yes." is under five tokens: both stay on the grid.
    task = _task("Thank you. Yes. The river is warmer than in 2010. Please act now.")
    grid = sentence_grid(task)
    assert [task.text[s.start : s.end] for s in grid] == [
        "Thank you.",
        "Yes.",
        "The river is warmer than in 2010.",
        "Please act now.",
    ]
    assert [s.unit_id for s in grid] == [
        f"{CID}#s0001",
        f"{CID}#s0002",
        f"{CID}#s0003",
        f"{CID}#s0004",
    ]


def test_headers_are_not_on_the_grid_and_ids_run_across_pages() -> None:
    task = _task("One here. Two here.", "Three here.")
    grid = sentence_grid(task)
    assert [task.text[s.start : s.end] for s in grid] == ["One here.", "Two here.", "Three here."]
    assert [s.segment for s in grid] == [0, 0, 1]
    assert grid[-1].unit_id == f"{CID}#s0003"
    assert all("[Page" not in task.text[s.start : s.end] for s in grid)


def test_passages_respect_the_800_character_cap() -> None:
    # Four 300-character sentences, one space apart: 300 + 1 + 300 = 601 fits, a third
    # sentence would reach 903.
    task = _task(" ".join(_sentence(300) for _ in range(4)))
    grid = comment_grid(task)
    assert [(p.first_sentence, p.last_sentence) for p in grid.passages] == [(0, 1), (2, 3)]
    assert all(p.end - p.start <= 800 for p in grid.passages)
    assert [p.unit_id for p in grid.passages] == [f"{CID}#p0001", f"{CID}#p0002"]


def test_the_cap_is_inclusive() -> None:
    task = _task(_sentence(400) + " " + _sentence(399))  # exactly 800 characters
    passages = comment_grid(task).passages
    assert len(passages) == 1
    assert passages[0].end - passages[0].start == 800


def test_a_passage_never_crosses_a_segment() -> None:
    task = _task("Short one. Short two.", "Short three.")
    passages = comment_grid(task).passages
    assert [(p.first_sentence, p.last_sentence, p.segment) for p in passages] == [
        (0, 1, 0),
        (2, 2, 1),
    ]


def test_an_over_long_sentence_is_a_passage_by_itself() -> None:
    task = _task("Short before. " + _sentence(900) + " Short after.")
    passages = comment_grid(task).passages
    assert [(p.first_sentence, p.last_sentence) for p in passages] == [(0, 0), (1, 1), (2, 2)]
    assert passages[1].end - passages[1].start == 900


def test_every_passage_is_a_union_of_whole_sentences() -> None:
    lengths = [120, 500, 90, 820, 40, 300, 300, 300, 10]
    task = _task(
        " ".join(_sentence(n) for n in lengths[:5]), " ".join(_sentence(n) for n in lengths[5:])
    )
    grid = comment_grid(task)
    covered: list[int] = []
    for p in grid.passages:
        first, last = grid.sentences[p.first_sentence], grid.sentences[p.last_sentence]
        assert (p.start, p.end) == (first.start, last.end)
        assert {s.segment for s in grid.sentences[p.first_sentence : p.last_sentence + 1]} == {
            p.segment
        }
        covered += range(p.first_sentence, p.last_sentence + 1)
    assert covered == list(range(len(grid.sentences)))  # each sentence once, in order


def test_empty_task_has_empty_grids() -> None:
    grid = comment_grid(_task(""))
    assert grid.sentences == [] and grid.passages == []
    assert passage_grid(CID, []) == []


# --- anchor order (task 2.4) ---


def test_anchor_skips_short_and_takes_eight_fewest_first() -> None:
    counts = {f"c{i:02d}": n for i, n in enumerate([3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 30, 40])}
    a = anchor_order(counts)
    assert a.skipped == ["c00", "c01"]
    assert a.anchor == [f"c{i:02d}" for i in range(2, 10)]  # 5+6+...+12 = 68 >= 60
    assert a.anchor_sentences == 68 and a.reached_min_total
    assert [r.comment_id for r in a.order][:8] == a.anchor  # replacements come next


def test_anchor_extends_until_60_sentences() -> None:
    counts = {f"c{i:02d}": n for i, n in enumerate([5] * 8 + [6, 7, 8, 9, 10])}
    a = anchor_order(counts)
    # 8 x 5 = 40; + 6 = 46; + 7 = 53; + 8 = 61 >= 60 -> 11 comments
    assert len(a.anchor) == 11 and a.anchor_sentences == 61


def test_anchor_stops_at_twelve() -> None:
    a = anchor_order({f"c{i:02d}": 5 for i in range(20)})
    assert len(a.anchor) == 12 and a.anchor_sentences == 60


def test_anchor_stops_at_twelve_even_below_60() -> None:
    a = anchor_order({f"c{i:02d}": 5 for i in range(20)}, AnchorRule(min_total=100))
    assert len(a.anchor) == 12 and not a.reached_min_total


def test_anchor_ties_break_by_comment_id() -> None:
    a = anchor_order({"b": 6, "a": 6, "c": 5}, AnchorRule(take=2))
    assert a.anchor[:2] == ["c", "a"]
