"""T18: embedding top-K retrieval (spec 007 FR-10). Uses the hash embedder; no torch."""

import pytest

from evidence_mapper.annotate.models import Kind
from evidence_mapper.retrieval import embed as embed_mod
from evidence_mapper.retrieval.embed import HashEmbedder, cosine
from evidence_mapper.retrieval.topk import (
    RetrievalItem,
    candidate_pairs,
    candidates_by_k,
    neighbours,
)


def _item(item_id: str, kind: Kind, issues: set[str], vector: list[float]) -> RetrievalItem:
    return RetrievalItem(item_id=item_id, kind=kind, issues=frozenset(issues), vector=vector)


C, R = Kind.claim, Kind.recommendation
ITEMS = [
    _item("a", C, {"ISS-1"}, [1.0, 0.0]),
    _item("b", C, {"ISS-2"}, [0.8, 0.6]),  # closest to a, other issue
    _item("c", C, {"ISS-1", "ISS-2"}, [0.6, 0.8]),
    _item("d", R, {"ISS-1"}, [1.0, 0.0]),  # same vector as a, other kind
    _item("e", C, {"ISS-1"}, [0.6, 0.8]),  # ties with c from a's side
]


def test_fr10_same_kind_only_and_ties_by_id() -> None:
    nbrs = neighbours(ITEMS, "embeddings", 10)
    assert [n for n, _ in nbrs["a"]] == ["b", "c", "e"]
    assert nbrs["d"] == []


def test_fr10_issue_filter_needs_a_shared_issue() -> None:
    nbrs = neighbours(ITEMS, "issue_filtered", 10)
    assert [n for n, _ in nbrs["a"]] == ["c", "e"]
    assert [n for n, _ in nbrs["b"]] == ["c"]


def test_fr10_candidate_pairs_union_unordered() -> None:
    nbrs = neighbours(ITEMS, "embeddings", 10)
    assert candidate_pairs(nbrs, 1) == {("a", "b"), ("b", "c"), ("c", "e")}
    by_k = candidates_by_k(ITEMS, "embeddings", ks=(1, 2))
    assert by_k[1] == candidate_pairs(nbrs, 1)
    assert by_k[1] <= by_k[2]


def test_hash_embedder_is_deterministic_and_normalized() -> None:
    e = HashEmbedder()
    v1, v2, v3 = e.embed(["EPA should finalize", "EPA should finalize.", "sturgeon spawn"])
    assert v1 == v2
    assert cosine(v1, v1) == pytest.approx(1.0)
    assert cosine(v1, v3) < 1.0


def test_bge_refuses_without_the_local_snapshot(tmp_path: object) -> None:
    pytest.importorskip("huggingface_hub")
    with pytest.raises(embed_mod.EmbedError, match="embed-download"):
        embed_mod.local_path(tmp_path)  # type: ignore[arg-type]
