"""g1r-qwen-review task 2.1: G0b's review page takes the review file's path as a parameter.
A review saved to a second path loads from it, and G0b's path is untouched."""

from __future__ import annotations

from pathlib import Path

import pytest

from evidence_mapper.annotate.models import Kind
from evidence_mapper.evaluation.g0 import reads as r
from evidence_mapper.evaluation.g0b import review as rv

SECOND = Path("work") / "g1r" / "review.json"


def _labels() -> rv.ReaderLabels:
    p = r.Proposition(kind=Kind.claim, statement="x")
    return rv.ReaderLabels({"c1": {"c1#s0001": [p]}}, {"c1": "f" * 64}, [])


def test_saved_to_and_loaded_from_a_second_path(tmp_path: Path) -> None:
    lab = _labels()
    rv_ = rv.load_review(tmp_path, "set", "g" * 64, lab, review_file=SECOND)
    rv_.comment("c1").marks["c1#s0001/0"] = rv.PropMark(mark=rv.Mark.agree, at="t")
    path = rv.save_review(tmp_path, rv_, review_file=SECOND)
    assert path == tmp_path / SECOND == rv.review_path(tmp_path, SECOND)
    assert not rv.review_path(tmp_path).exists()  # G0b's default path is untouched
    again = rv.load_review(tmp_path, "set", "g" * 64, lab, review_file=SECOND)
    assert again.comments["c1"].marks == rv_.comments["c1"].marks
    # The default (G0b's) path still starts fresh.
    assert rv.load_review(tmp_path, "set", "g" * 64, lab).comments == {}


def test_second_path_binding_still_checked(tmp_path: Path) -> None:
    lab = _labels()
    rv.save_review(
        tmp_path,
        rv.load_review(tmp_path, "set", "g" * 64, lab, review_file=SECOND),
        review_file=SECOND,
    )
    other = rv.ReaderLabels(lab.propositions, {"c1": "e" * 64}, [])
    with pytest.raises(rv.ReviewError, match="different reader A labels"):
        rv.load_review(tmp_path, "set", "g" * 64, other, review_file=SECOND)
