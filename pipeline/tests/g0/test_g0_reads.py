"""g0-unit task 4.1: reader output schemas and grid checks, on hand-made grids."""

import json

import pytest

from evidence_mapper.annotate.models import Kind
from evidence_mapper.annotate.review import LabelComment
from evidence_mapper.evaluation.g0.grid import CommentGrid, Passage, Sentence
from evidence_mapper.evaluation.g0.reads import (
    Label,
    LabelledComment,
    ReadError,
    U2Comment,
    grid_problems,
    parse,
    positives,
)
from evidence_mapper.evaluation.g0.tasks import Unit

SET = "F.v1.dev30"
C1, C2 = "C-0001", "C-0002"


def _grid(cid: str, n: int) -> CommentGrid:
    sents = [
        Sentence(unit_id=f"{cid}#s{i:04d}", segment=0, start=10 * (i - 1), end=10 * i - 1)
        for i in range(1, n + 1)
    ]
    passages = [
        Passage(
            unit_id=f"{cid}#p0001",
            segment=0,
            start=0,
            end=sents[-1].end,
            first_sentence=0,
            last_sentence=n - 1,
        )
    ]
    return CommentGrid(
        comment_id=cid, text_sha256="0" * 64, text_length=10 * n, sentences=sents, passages=passages
    )


def _u2(comments: list[object], unit: str = "u2", set_id: str = SET) -> str:
    return json.dumps({"set_id": set_id, "unit": unit, "comments": comments})


GOOD_U2 = {
    "comment_id": C1,
    "units": {
        f"{C1}#s0002": [
            {"kind": "claim", "statement": "X is high."},
            {"kind": "claim", "statement": "Y is low."},
            {"kind": "recommendation", "statement": "EPA should do Z."},
        ]
    },
}


def test_u2_valid_and_counted() -> None:
    p = parse(_u2([GOOD_U2, {"comment_id": C2, "units": {}}]), Unit.u2, SET)
    assert not p.failed and list(p.comments) == [C1, C2]
    r = p.comments[C1]
    assert isinstance(r, U2Comment)
    assert grid_problems(r, _grid(C1, 3), Unit.u2) == []
    assert positives(r, Unit.u2) == {
        (f"{C1}#s0002", Kind.claim): 2,
        (f"{C1}#s0002", Kind.recommendation): 1,
    }


@pytest.mark.parametrize(
    "comment, why",
    [
        ({**GOOD_U2, "extra": 1}, "extra_forbidden"),
        (
            {"comment_id": C1, "units": {f"{C1}#s0001": [{"kind": "both", "statement": "x"}]}},
            "enum",
        ),
        (
            {"comment_id": C1, "units": {f"{C1}#s0001": [{"kind": "claim", "statement": ""}]}},
            "short",
        ),
        ({"comment_id": C1, "units": {f"{C1}#s0001": [{"kind": "claim"}]}}, "missing"),
        ({"comment_id": C1}, "missing"),
    ],
)
def test_u2_invalid_comment_is_failed_by_id_without_values(comment: object, why: str) -> None:
    p = parse(_u2([comment, {"comment_id": C2, "units": {}}]), Unit.u2, SET)
    assert list(p.comments) == [C2]
    assert why in " ".join(p.failed[C1])
    assert "X is high" not in json.dumps(p.failed)


def test_repeated_unit_id_is_caught_before_json_drops_it() -> None:
    sid = f"{C1}#s0001"
    labels = f'{{"{sid}": "claim", "{sid}": "none"}}'
    comment = f'{{"comment_id": "{C1}", "labels": {labels}}}'
    body = f'{{"set_id": "{SET}", "unit": "u3", "comments": [{comment}]}}'
    p = parse(body, Unit.u3, SET)
    assert p.failed[C1] == [f"{sid}: repeated unit ID"]


def test_repeated_comment_fails_every_copy() -> None:
    p = parse(_u2([GOOD_U2, GOOD_U2]), Unit.u2, SET)
    assert C1 not in p.comments and "more than once" in p.failed[C1][0]


def test_unknown_and_other_comments_units() -> None:
    r = U2Comment.model_validate(
        {
            "comment_id": C1,
            "units": {
                f"{C1}#s0009": [{"kind": "claim", "statement": "x"}],
                f"{C2}#s0001": [{"kind": "claim", "statement": "x"}],
                f"{C1}#p0001": [{"kind": "claim", "statement": "x"}],
            },
        }
    )
    probs = grid_problems(r, _grid(C1, 3), Unit.u2)
    assert len(probs) == 3 and all("not a unit" in p for p in probs)


def test_u3_valid_complete_and_counted() -> None:
    labels = {f"{C1}#s0001": "none", f"{C1}#s0002": "both", f"{C1}#s0003": "recommendation"}
    p = parse(_u2([{"comment_id": C1, "labels": labels}], unit="u3"), Unit.u3, SET)
    r = p.comments[C1]
    assert isinstance(r, LabelledComment) and r.labels[f"{C1}#s0002"] == Label.both
    assert grid_problems(r, _grid(C1, 3), Unit.u3) == []
    assert positives(r, Unit.u3) == {
        (f"{C1}#s0002", Kind.claim): 1,
        (f"{C1}#s0002", Kind.recommendation): 1,
        (f"{C1}#s0003", Kind.recommendation): 1,
    }


def test_u3_incomplete_and_bad_label() -> None:
    r = LabelledComment.model_validate({"comment_id": C1, "labels": {f"{C1}#s0001": "claim"}})
    assert grid_problems(r, _grid(C1, 3), Unit.u3) == [
        "2 units have no label (first: C-0001#s0002)"
    ]
    bad = {"comment_id": C1, "labels": {f"{C1}#s0001": "maybe"}}
    p = parse(_u2([bad], unit="u3"), Unit.u3, SET)
    assert "enum" in p.failed[C1][0]


def test_u4_uses_passage_ids() -> None:
    r = LabelledComment.model_validate({"comment_id": C1, "labels": {f"{C1}#p0001": "claim"}})
    assert grid_problems(r, _grid(C1, 3), Unit.u4) == []
    s = LabelledComment.model_validate({"comment_id": C1, "labels": {f"{C1}#s0001": "claim"}})
    probs = grid_problems(s, _grid(C1, 3), Unit.u4)
    assert "not a unit" in probs[0] and "have no label" in probs[1]


def test_u1_parses_as_labels_file_comments() -> None:
    body = json.dumps(
        {
            "set_id": SET,
            "comments": [
                {"comment_id": C1, "regions": [{"key": "o1", "label": "CLAIM", "quote": "x"}]},
                {"comment_id": C2, "regions": [{"key": "o1", "label": "NOPE", "quote": "x"}]},
            ],
        }
    )
    p = parse(body, Unit.u1, SET)
    assert isinstance(p.comments[C1], LabelComment) and C2 in p.failed


@pytest.mark.parametrize(
    "body, unit, why",
    [
        ("not json", Unit.u2, "not JSON"),
        ("[]", Unit.u2, "not a JSON object"),
        (_u2([], unit="u3"), Unit.u2, "unit is u3"),
        (_u2([]), Unit.u1, "unit is u2"),
        (_u2([], set_id="F.v1.other"), Unit.u2, "for set F.v1.other"),
        (json.dumps({"set_id": SET, "unit": "u2", "comments": [], "x": 1}), Unit.u2, "invalid"),
        (json.dumps({"set_id": SET, "unit": "u2"}), Unit.u2, "invalid"),
    ],
)
def test_envelope_refusals(body: str, unit: Unit, why: str) -> None:
    with pytest.raises(ReadError, match=why):
        parse(body, unit, SET)
