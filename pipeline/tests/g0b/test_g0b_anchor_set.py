"""g0b-acceptability task 2.1: the anchor rule (gate.md Data; design Decision 2), on
synthetic counts."""

import pytest

from evidence_mapper.evaluation.g0.grid import CommentGrid, Passage, Sentence
from evidence_mapper.evaluation.g0b.anchor_set import (
    AnchorRule,
    AnchorRuleError,
    Stratum,
    apply_rule,
    cut_grid,
)


def _pool(*counts: int) -> list[tuple[str, int, int]]:
    return [(f"c{i:02d}", i, n) for i, n in enumerate(counts)]


def test_both_strata_in_split_order() -> None:
    out = apply_rule(_pool(3, 30, 50, 40, 45, 70, 35, 20))
    assert [p.stratum for p in out.pool[:3]] == [Stratum.excluded, Stratum.short, Stratum.long]
    # 40 is short (5 to 40); 30 + 40 + 35 = 105, + 20 = 125: the pool runs out.
    short = [a.comment_id for a in out.anchor if a.stratum == Stratum.short]
    assert short == ["c01", "c03", "c06", "c07"]
    long = [a for a in out.anchor if a.stratum == Stratum.long]
    assert [a.comment_id for a in long] == ["c02", "c04"]  # the first 2; c05 not taken
    assert out.long_found == 3
    assert not out.short_reached_min_total


def test_short_stratum_stops_at_150() -> None:
    out = apply_rule(_pool(40, 40, 40, 30, 10, 41, 41))
    short = [a for a in out.anchor if a.stratum == Stratum.short]
    # 40 + 40 + 40 = 120 < 150, + 30 = 150: stop; the 10 isn't taken.
    assert [a.comment_id for a in short] == ["c00", "c01", "c02", "c03"]
    assert out.short_sentences == 150 and out.short_reached_min_total


def test_threshold_crossed_by_one_comment() -> None:
    out = apply_rule(_pool(40, 40, 40, 29, 39, 5))
    assert out.short_sentences == 40 * 3 + 29 + 39
    assert "c05" not in [a.comment_id for a in out.anchor]


def test_long_comments_are_cut_to_60() -> None:
    out = apply_rule(_pool(40, 40, 40, 40, 200, 55))
    long = {a.comment_id: a for a in out.anchor if a.stratum == Stratum.long}
    assert long["c04"].kept == 60 and long["c04"].cut and long["c04"].sentences == 200
    assert long["c05"].kept == 55 and not long["c05"].cut
    assert out.long_sentences == 115
    assert out.total == 160 + 115


def test_too_few_long_comments() -> None:
    out = apply_rule(_pool(40, 40, 40, 40, 90))
    assert [a.comment_id for a in out.anchor if a.stratum == Stratum.long] == ["c04"]
    assert out.long_found == 1
    none = apply_rule(_pool(40, 40, 40, 40))
    assert none.long_found == 0 and none.long_sentences == 0


def test_largest_anchor_the_rule_allows_is_under_the_cap() -> None:
    """Short stops at under 150 plus one comment of at most 40; long is at most 2 x 60."""
    out = apply_rule(_pool(37, 37, 37, 38, 40, 100, 100))
    assert out.short_sentences == 149 + 40 and out.long_sentences == 120
    assert out.total == 309 <= out.rule.cap


def test_cap_refuses_and_reports() -> None:
    rule = AnchorRule(cap=300)
    with pytest.raises(AnchorRuleError) as info:
        apply_rule(_pool(37, 37, 37, 38, 40, 100, 100), rule)
    message = str(info.value)
    assert "309 sentences" in message and "cap of 300" in message
    assert apply_rule(_pool(40, 40, 40, 30, 100, 100), rule).total == 270


def test_cut_grid_ids_are_a_prefix() -> None:
    sents = [
        Sentence(unit_id=f"c#s{i + 1:04d}", segment=i // 50, start=i, end=i + 1) for i in range(120)
    ]
    passages = [
        Passage(
            unit_id=f"c#p{j + 1:04d}", segment=0, start=0, end=1, first_sentence=a, last_sentence=b
        )
        for j, (a, b) in enumerate([(0, 29), (30, 59), (60, 89), (90, 119)])
    ]
    full = CommentGrid(
        comment_id="c", text_sha256="x", text_length=1, sentences=sents, passages=passages
    )
    cut = cut_grid(full, 60)
    ids = [s.unit_id for s in cut.sentences]
    assert ids == [s.unit_id for s in full.sentences][:60]
    assert ids[-1] == "c#s0060"
    assert cut.sentences == full.sentences[:60]
    assert [p.unit_id for p in cut.passages] == ["c#p0001", "c#p0002"]


def test_empty_anchor_is_refused() -> None:
    with pytest.raises(AnchorRuleError) as info:
        apply_rule(_pool(1, 2, 4))
    assert "empty" in str(info.value)
