"""T19: variant A pieces (spec 007 FR-7; plan R3, R4, R5). Synthetic text only."""

import pytest

from evidence_mapper.annotate.models import Kind, PairLabel
from evidence_mapper.classification import rules
from evidence_mapper.extraction import baseline as base

LEX = base.Lexicon(version="t", cues=["should", "urge", "need to", "require"], source="test")


def _sents(text: str) -> list[str]:
    return [text[s:e] for s, e in base.sentences(text, 0, len(text))]


def test_sentences_respect_abbreviations_initials_and_bullets() -> None:
    text = (
        "The U.S. EPA set 5 mg/L. It is too strict! See Fig. 2 for data, e.g. the summer. "
        "J. Smith agreed. • First point here • Second point"
    )
    assert _sents(text) == [
        "The U.S. EPA set 5 mg/L.",
        "It is too strict!",
        "See Fig. 2 for data, e.g. the summer.",
        "J. Smith agreed.",
        "First point here",
        "Second point",
    ]


def test_no_split_before_lowercase_or_digit() -> None:
    assert _sents("Levels fell by approx. 3 mg. per day. Then rose.") == [
        "Levels fell by approx. 3 mg. per day.",
        "Then rose.",
    ]


@pytest.mark.parametrize(
    "sentence",
    [
        "Dear Administrator Regan,",
        "Sincerely, the Board",
        "Thank you for the opportunity to comment on this rule.",
        "Re: Docket ID EPA-HQ-OW-2023-0222",
        "Contact me at someone@example.org with questions about this.",
        "Call 555-123-4567 for more information about the plan.",
        "Page 3 of 10",
    ],
)
def test_boilerplate(sentence: str) -> None:
    assert base.is_boilerplate(sentence)


def test_not_boilerplate() -> None:
    assert not base.is_boilerplate("The criteria will cost ratepayers $2 billion.")


def test_cue_matching_inflections_and_phrases() -> None:
    assert base.kind_of("We strongly urged EPA to act.", LEX) == Kind.recommendation
    assert base.kind_of("Utilities are urging delay.", LEX) == Kind.recommendation
    assert base.kind_of("Plants needs to upgrade.", LEX) == Kind.recommendation  # first word
    assert base.kind_of("Plants need more time.", LEX) == Kind.claim  # phrase incomplete
    assert base.kind_of("Plants need to upgrade.", LEX) == Kind.recommendation
    assert base.kind_of("The Act requires a review.", LEX) == Kind.recommendation
    assert base.kind_of("Shoulder season flows are low.", LEX) == Kind.claim


def test_r5_rule_order_conflict_before_equivalent() -> None:
    a, b = "Set the criterion at 5.0 mg/L.", "Set the criterion at 4 mg/L."
    assert rules.label(0.99, a, b, 0.85, 0.70) == PairLabel.DIRECT_CONFLICT
    assert rules.label(0.99, a, "Set the criterion at 5 mg/L.", 0.85, 0.70) == PairLabel.EQUIVALENT
    assert rules.label(0.75, "EPA should act.", "EPA shouldn't act.", 0.85, 0.70) == (
        PairLabel.DIRECT_CONFLICT
    )
    assert rules.label(0.75, "x", "y", 0.85, 0.70) == PairLabel.RELATED_COMPATIBLE
    assert rules.label(0.60, "x 5", "y 6", 0.85, 0.70) == PairLabel.UNRELATED


def test_number_mismatch_needs_numbers_on_both_sides() -> None:
    assert not rules.number_mismatch("costs rose", "costs rose 1,000 dollars")
    assert not rules.number_mismatch("1,000 dollars", "1000 dollars")
    assert rules.number_mismatch("2010 to 2016", "2010 to 2020")


def test_complete_linkage_never_chains() -> None:
    pytest.importorskip("scipy")
    from evidence_mapper.canonicalization.embed_cluster import cluster

    # a~b and b~c above 0.9, a~c below: complete linkage keeps a and c apart.
    a, b, c = [1.0, 0.0], [0.95, 0.312], [0.81, 0.586]
    d = [1.0, 0.0]
    items = [("a", Kind.claim, a), ("b", Kind.claim, b), ("c", Kind.claim, c)]
    items.append(("d", Kind.recommendation, d))  # same vector as a, other kind
    clusters = cluster(items, 0.9)
    assert ["d"] in clusters
    assert not any({"a", "c"} <= set(cl) for cl in clusters)
    assert sorted(x for cl in clusters for x in cl) == ["a", "b", "c", "d"]
    assert cluster(items, 0.5) == [["a", "b", "c"], ["d"]]
