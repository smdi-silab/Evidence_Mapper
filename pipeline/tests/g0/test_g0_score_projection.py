"""g0-unit task 7.3: G (the projection of the lead's U2 labels onto U3 and U4, and the gap)
and R1 to R3 (crossing and majority assignment) on hand-made grids and spans."""

from fractions import Fraction

from evidence_mapper.annotate.models import (
    Kind,
    Locator,
    Occurrence,
    RecValue,
    ScopeField,
    ScopeValue,
)
from evidence_mapper.annotate.tasks import Segment, TaskRecord
from evidence_mapper.evaluation.g0.grid import CommentGrid, Passage, Sentence
from evidence_mapper.evaluation.g0.score import (
    anchor_gap,
    lead_counts,
    place,
    project,
    resolution,
    task_ranges,
)
from evidence_mapper.evaluation.g0.tasks import Unit

C, R = Kind.claim, Kind.recommendation
CID = "C-1"

# Task text: a 10-character header, then page 1 at task offsets [10, 110) and page 2 at
# [130, 200). Sentences s1 [10,40) s2 [41,70) s3 [71,110) on page 1, s4 [130,200) on page 2.
# Passages: p1 = s1..s2 [10,70), p2 = s3 [71,110), p3 = s4 [130,200).
RECORD = TaskRecord(
    comment_id=CID,
    cluster_id="K",
    text_sha256="0" * 64,
    text_length=200,
    page_chars=170,
    segments=[
        Segment(doc_id=CID, page=1, task_start=10, task_end=110),
        Segment(doc_id="ATT", page=2, task_start=130, task_end=200),
    ],
)


def _s(n: int, seg: int, a: int, b: int) -> Sentence:
    return Sentence(unit_id=f"{CID}#s{n:04d}", segment=seg, start=a, end=b)


GRID = CommentGrid(
    comment_id=CID,
    text_sha256="0" * 64,
    text_length=200,
    sentences=[_s(1, 0, 10, 40), _s(2, 0, 41, 70), _s(3, 0, 71, 110), _s(4, 1, 130, 200)],
    passages=[
        Passage(
            unit_id=f"{CID}#p0001", segment=0, start=10, end=70, first_sentence=0, last_sentence=1
        ),
        Passage(
            unit_id=f"{CID}#p0002", segment=0, start=71, end=110, first_sentence=2, last_sentence=2
        ),
        Passage(
            unit_id=f"{CID}#p0003", segment=1, start=130, end=200, first_sentence=3, last_sentence=3
        ),
    ],
)
S = [s.unit_id for s in GRID.sentences]
P = [p.unit_id for p in GRID.passages]


def test_projection_u2_to_u3_and_u4() -> None:
    """Lead: s1 two claims, s2 one recommendation, s4 one claim.
    U3: (s1,C) (s2,R) (s4,C), each 1. U4: s1 and s2 are both in p1, so (p1,C) (p1,R), and
    (p3,C)."""
    u2 = lead_counts([(S[0], C), (S[0], C), (S[1], R), (S[3], C)])
    assert u2 == {(S[0], C): 2, (S[1], R): 1, (S[3], C): 1}
    assert project(u2, GRID, Unit.u2) == u2
    assert project(u2, GRID, Unit.u3) == {(S[0], C): 1, (S[1], R): 1, (S[3], C): 1}
    assert project(u2, GRID, Unit.u4) == {(P[0], C): 1, (P[0], R): 1, (P[2], C): 1}


def test_projection_merges_sentences_of_one_passage() -> None:
    """Claims on s1 and s2 project onto one U4 positive (p1, claim)."""
    u2 = lead_counts([(S[0], C), (S[1], C)])
    assert project(u2, GRID, Unit.u4) == {(P[0], C): 1}


def test_anchor_gap() -> None:
    """On one comment. Lead {x:2, y:1}; A {x:1, y:1}; B {x:2, z:1}.
    lead–A: min(2,1)+min(1,1) = 2 matched, F1 = 4/5. lead–B: min(2,2) = 2, F1 = 4/6.
    mean = (4/5 + 4/6)/2 = 11/15. A–B: min(1,2) = 1, F1 = 2/5. Target 2/5 − 0.10 = 0.3:
    clears."""
    lead = {"c": {("x", C): 2, ("y", C): 1}}
    a = {"c": {("x", C): 1, ("y", C): 1}}
    b = {"c": {("x", C): 2, ("z", C): 1}}
    gap = anchor_gap(lead, a, b, ["c"])
    assert Fraction(gap.lead_a.x, gap.lead_a.n) == Fraction(4, 5)
    assert Fraction(gap.lead_b.x, gap.lead_b.n) == Fraction(4, 6)
    assert gap.lead_mean is not None and abs(gap.lead_mean - 11 / 15) < 1e-12
    assert Fraction(gap.a_b.x, gap.a_b.n) == Fraction(2, 5)
    assert gap.lead_positives == 3
    assert gap.clears is True


def test_anchor_gap_fails_when_lead_far_below() -> None:
    lead = {"c": {("q", C): 3}}
    a = {"c": {("x", C): 1}}
    b = {"c": {("x", C): 1}}
    gap = anchor_gap(lead, a, b, ["c"])
    assert gap.lead_mean == 0.0 and gap.a_b.value == 1.0
    assert gap.clears is False


def test_task_ranges_maps_page_offsets_and_refuses_off_task() -> None:
    assert task_ranges(RECORD, [Locator(doc_id="ATT", page=2, start=5, end=9)]) == [(135, 139)]
    assert task_ranges(RECORD, [Locator(doc_id="ATT", page=3, start=0, end=4)]) is None


def test_place_majority_and_crossing() -> None:
    """[35, 60) touches s1 (5 chars) and s2 (19 chars): crosses, assigned to s2. Over the
    passages it lies in p1 only: no crossing."""
    sents = [(s.unit_id, s.start, s.end) for s in GRID.sentences]
    pas = [(p.unit_id, p.start, p.end) for p in GRID.passages]
    pl = place([(35, 60)], sents)
    assert pl.touched == [S[0], S[1]]
    assert pl.assigned == S[1]
    assert place([(35, 60)], pas).touched == [P[0]]


def test_place_tie_goes_to_the_earlier_unit_and_gap_is_unplaced() -> None:
    sents = [(s.unit_id, s.start, s.end) for s in GRID.sentences]
    assert place([(35, 46)], sents).assigned == S[0]  # 5 chars each side of the gap at 40
    assert place([(40, 41)], sents).assigned is None  # only the space between s1 and s2


def _occ(oid: str, kind: Kind, doc: str, page: int, a: int, b: int) -> Occurrence:
    rec = RecValue() if kind == R else None
    return Occurrence(
        occurrence_id=oid,
        comment_id=CID,
        annotator="adj",
        kind=kind,
        spans=[Locator(doc_id=doc, page=page, start=a, end=b)],
        normalized_statement="S.",
        scope={f: ScopeValue() for f in ScopeField},
        action=rec,
        target=rec,
        actor=rec,
        issue_primary="ISS-1",
        evidence_status="NO_EVIDENCE_IDENTIFIED",
        rubric_version="v1.1",
    )


def test_resolution_r1_r2_r3() -> None:
    """Page offsets are task offsets − 10 on page 1, − 130 on page 2.
    o1 claim [12,30) in s1. o2 rec [15,25) in s1. o3 claim [35,60) crosses s1/s2, assigned
    s2. o4 claim on page 2 in s4. o5 on a page the task doesn't hold: unmapped.
    Sentences: s1 {C,R}, s2 {C}, s4 {C}: R1 = 1/3, R2 = 1/3, R3 = 1/5.
    Passages: o1, o2, o3 all in p1 {C,R,C}, o4 in p3: R1 = 1/2, R2 = 1/2, R3 = 0/5."""
    occs = [
        _occ("o1", C, CID, 1, 2, 20),
        _occ("o2", R, CID, 1, 5, 15),
        _occ("o3", C, CID, 1, 25, 50),
        _occ("o4", C, "ATT", 2, 10, 30),
        _occ("o5", C, "ATT", 9, 0, 5),
    ]
    rec, grid = {CID: RECORD}, {CID: GRID}
    s = resolution(occs, rec, grid, Unit.u3)
    assert (s.occurrences, s.unmapped, s.unplaced) == (5, 1, 0)
    assert (s.r1_crowded.x, s.r1_crowded.n) == (1, 3)
    assert (s.r2_mixed.x, s.r2_mixed.n) == (1, 3)
    assert (s.r3_crossing.x, s.r3_crossing.n) == (1, 5)
    assert resolution(occs, rec, grid, Unit.u2) == s.model_copy(update={"unit": Unit.u2})
    p = resolution(occs, rec, grid, Unit.u4)
    assert (p.r1_crowded.x, p.r1_crowded.n) == (1, 2)
    assert (p.r2_mixed.x, p.r2_mixed.n) == (1, 2)
    assert (p.r3_crossing.x, p.r3_crossing.n) == (0, 5)
