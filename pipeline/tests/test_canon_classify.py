"""T22: B whole-list, C pairwise and merge, P1/P2 and C's scope check (FR-9, FR-11). Offline."""

import json

import pytest

from evidence_mapper.annotate.models import Kind, PairLabel
from evidence_mapper.canonicalization import pairwise, whole_list
from evidence_mapper.canonicalization.merge import Judged, merge, scope_veto
from evidence_mapper.classification import pair_prompt, scope_check
from evidence_mapper.classification.schemas import PairLabelOutput
from evidence_mapper.models.client import ModelCallError, ModelClient, ModelRequest, Turn
from evidence_mapper.models.fake import FakeAdapter
from evidence_mapper.models.items import FieldValue, StatementItem, normalize_value
from evidence_mapper.models.prompts import load_prompt

M = "qwen.qwen3-32b-v1:0"


def fv(value: str | None, status: str = "explicit") -> FieldValue:
    return FieldValue(value=value, status=status)  # type: ignore[arg-type]


def item(iid: str, kind: Kind = Kind.claim, **scope: FieldValue) -> StatementItem:
    return StatementItem(
        item_id=iid, kind=kind, quotes=[f"quote {iid}"], statement=f"s {iid}", scope=scope
    )


# Scope veto and value normalization


def test_t22_normalized_values_ignore_case_space_and_edge_punctuation() -> None:
    assert normalize_value("  Zone 4. ") == normalize_value("zone   4")
    assert normalize_value("Zone 4") != normalize_value("Zone 5")


def test_t22_scope_veto_needs_explicit_on_both_sides_and_includes_modality() -> None:
    assert scope_veto({"geography": fv("Zone 4")}, {"geography": fv("Zone 5")}) == ["geography"]
    assert scope_veto({"geography": fv("Zone 4")}, {"geography": fv("zone 4.")}) == []
    assert scope_veto({"geography": fv("Zone 4")}, {"geography": fv("Zone 5", "inferred")}) == []
    assert scope_veto({"geography": fv("Zone 4")}, {}) == []
    assert scope_veto({"modality": fv("must")}, {"modality": fv("should")}) == ["modality"]


# Merge


def test_t22_merge_respects_cannot_link_across_groups() -> None:
    judged = [
        Judged(a="a", b="b", cosine=0.9, equivalent=True),
        Judged(a="b", b="c", cosine=0.8, equivalent=True),
        Judged(a="a", b="c", cosine=0.7, equivalent=False),
    ]
    r = merge(["a", "b", "c", "d"], judged, {})
    assert r.groups == [["a", "b"], ["c"], ["d"]]
    assert r.unions == 1 and r.skipped_cannot_link == 1


def test_t22_merge_order_is_descending_cosine() -> None:
    # c-b is stronger than a-b; a and c are vetoed, so whichever joins b first wins.
    scopes = {"a": {"geography": fv("Zone 4")}, "c": {"geography": fv("Zone 5")}}
    judged = [
        Judged(a="a", b="b", cosine=0.80, equivalent=True),
        Judged(a="b", b="c", cosine=0.95, equivalent=True),
    ]
    assert merge(["a", "b", "c"], judged, scopes).groups == [["a"], ["b", "c"]]


# B: whole list


def _w_answer(groups: list[list[str]]) -> str:
    return json.dumps({"groups": groups})


def test_t22_whole_list_buckets_by_kind_and_primary_issue() -> None:
    items = [item("o3"), item("o1"), item("o2"), item("r1", Kind.recommendation)]
    issues = {"o1": "ISS-COST", "o2": "ISS-COST", "o3": "ISS-COST", "r1": "ISS-COST"}
    adapter = FakeAdapter([_w_answer([["i001", "i003"], ["i002"]])])
    r = whole_list.cluster(ModelClient(adapter), items, issues, M, load_prompt("w@v1"), 2048)
    # One call (the three claims); the lone recommendation is a group of one, without a call.
    assert adapter.call_count == 1
    request, _ = adapter.calls[0]
    assert [b.block_id for b in request.data_blocks] == ["i001", "i002", "i003"]
    assert "quote o1" in request.data_blocks[0].text  # sorted by item ID
    assert r.groups == [["o1", "o3"], ["o2"], ["r1"]]
    assert r.singleton_buckets == 1 and r.failed == 0


def test_t22_whole_list_failed_call_leaves_singletons() -> None:
    items = [item("o1"), item("o2")]
    issues = {"o1": "ISS-COST", "o2": "ISS-COST"}
    adapter = FakeAdapter(lambda req, turns: _w_answer([["i001", "i009"]]))  # unknown ID
    r = whole_list.cluster(ModelClient(adapter), items, issues, M, load_prompt("w@v1"), 2048)
    assert adapter.call_count == 3  # first try and two retries
    assert r.failed == 1 and r.groups == [["o1"], ["o2"]]


# C: pairwise


def _vectors() -> dict[str, list[float]]:
    return {"a": [1.0, 0.0], "b": [0.96, 0.28], "c": [0.8, 0.6], "d": [0.0, 1.0]}


def test_t22_candidates_share_kind_and_issue_and_carry_vetoes() -> None:
    items = [
        item("a", geography=fv("Zone 4")),
        item("b"),
        item("c", geography=fv("Zone 5")),
        item("d", Kind.recommendation),
    ]
    issues = {k: frozenset({"ISS-ATTAIN"}) for k in "abcd"}
    cands = pairwise.candidates(items, issues, _vectors(), m=5)
    assert [(c.a, c.b) for c in cands] == [("a", "b"), ("a", "c"), ("b", "c")]
    assert {(c.a, c.b): c.vetoed_by for c in cands}[("a", "c")] == ("geography",)


def test_t22_vetoed_pairs_are_not_called_and_failures_give_no_judgment() -> None:
    items = [
        item("a", geography=fv("Zone 4")),
        item("b"),
        item("c", geography=fv("Zone 5")),
    ]
    issues = {k: frozenset({"ISS-ATTAIN"}) for k in "abc"}
    cands = pairwise.candidates(items, issues, _vectors(), m=5)

    def answer(request: ModelRequest, turns: list[Turn]) -> str:
        a, b = (blk.text for blk in request.data_blocks)
        if "quote b" in a and "quote c" in b:
            raise ModelCallError("transport", "x")
        return json.dumps({"judgment": "equivalent"})

    adapter = FakeAdapter(answer)
    r = pairwise.judge_and_merge(ModelClient(adapter), items, cands, M, load_prompt("q@v1"), 1024)
    assert r.vetoed == 1 and r.failed == 1 and adapter.call_count == 2
    assert r.judgments[("b", "c")] is None
    assert r.merged.groups == [["a", "b"], ["c"]]


# Scope check and P1/P2


def test_t22_scope_check_downgrades_conflicts_only_on_non_modality_fields() -> None:
    conflict = PairLabelOutput(label=PairLabel.DIRECT_CONFLICT)
    a = {"geography": fv("Zone 4"), "modality": fv("must")}
    b = {"geography": fv("Zone 5"), "modality": fv("should")}
    out, fields = scope_check.check(conflict, a, b)
    assert out.label == PairLabel.INDETERMINATE
    assert (
        out.indeterminate_reason is not None and out.indeterminate_reason.value == "ambiguous_scope"
    )
    assert fields == ["geography"]
    # Modality alone doesn't downgrade; non-conflicts pass unchanged.
    assert (
        scope_check.check(conflict, {"modality": fv("must")}, {"modality": fv("is")})[0] == conflict
    )
    compatible = PairLabelOutput(label=PairLabel.RELATED_COMPATIBLE)
    assert scope_check.check(compatible, a, b) == (compatible, [])


@pytest.mark.parametrize("prompt_id, shows_scope", [("p1@v1", False), ("p2@v1", True)])
def test_t22_pair_prompt_view_follows_the_prompt(prompt_id: str, shows_scope: bool) -> None:
    a = item("a", geography=fv("Zone 4"))
    b = item("b", geography=fv("Zone 5"))
    adapter = FakeAdapter(lambda req, turns: json.dumps({"label": "DIRECT_CONFLICT"}))
    r = pair_prompt.classify(
        ModelClient(adapter),
        [pair_prompt.PairInput("p-1", a, b)],
        M,
        load_prompt(prompt_id),
        1024,
        apply_scope_check=True,
    )
    request, _ = adapter.calls[0]
    assert ("scope:" in request.data_blocks[0].text) is shows_scope
    (res,) = r.results
    assert res.raw is not None and res.raw.label == PairLabel.DIRECT_CONFLICT
    assert res.checked is not None and res.checked.label == PairLabel.INDETERMINATE
    assert r.downgraded == 1


def test_t22_pair_prompt_refuses_other_prompts() -> None:
    with pytest.raises(ValueError):
        pair_prompt.view_of(load_prompt("q@v1"))
