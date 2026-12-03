"""Tests for `split review` (spec 005: FR-5 as amended, FR-14; AC-11)."""

import json
from pathlib import Path

import pytest
from conftest import SplitEnv
from fake_docket import FakeComment
from fake_freeze import LETTER, TEXT_SENTINEL, build_freeze
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.split.cluster import GroupIndex, MinHashParams, build_clusters
from evidence_mapper.split.review import render_html, review_items, update_review
from evidence_mapper.split.text import SplitInputError, clustering_texts, load_freeze

runner = CliRunner()
# Campaign fixture at 0.9: one merge (0100/0104, 0.904) and three near-misses from that
# cluster to 0103 (0.861), 0102 (0.853) and 0110 (0.847).


def _paths(data_dir: Path, freeze_id: str, tau: float) -> tuple[Path, Path]:
    return (
        data_dir / "manifests" / "splits" / f"{freeze_id}.review.json",
        data_dir / "work" / "splits" / freeze_id / f"review-{tau:.2f}.html",
    )


def _short(cid: str) -> str:
    return cid[-4:]


def _items(review_file: Path) -> dict[tuple[str, str], dict]:
    pairs = json.loads(review_file.read_text())["pairs"]
    return {(_short(p["a"]), _short(p["b"])): p for p in pairs}


def _decide(review_file: Path, decisions: dict[tuple[str, str], str]) -> None:
    data = json.loads(review_file.read_text())
    for p in data["pairs"]:
        key = (_short(p["a"]), _short(p["b"]))
        if key in decisions:
            p["decision"] = decisions[key]
    review_file.write_text(json.dumps(data))


def _review(freeze_id: str, tau: float) -> None:
    result = runner.invoke(app, ["split", "review", freeze_id, "--threshold", str(tau)])
    assert result.exit_code == 0, result.output


def test_review_lists_joining_merges_and_closest_near_misses(split_env: SplitEnv) -> None:
    data_dir, freeze_id, _ = split_env
    result = runner.invoke(app, ["split", "review", freeze_id, "--threshold", "0.9"])
    assert result.exit_code == 0, result.output
    review_file, page = _paths(data_dir, freeze_id, 0.9)
    items = _items(review_file)
    assert set(items) == {("0100", "0104"), ("0100", "0103"), ("0100", "0102"), ("0100", "0110")}
    merge = items[("0100", "0104")]
    assert merge["kind"] == "merge" and (merge["size_a"], merge["size_b"]) == (2, 1)
    near = items[("0100", "0103")]
    assert near["kind"] == "near_miss" and (near["size_a"], near["size_b"]) == (3, 1)
    for p in items.values():
        assert p["exact"] is not None and p["decision"] is None and p["in_band"]
    # Redundant pairs inside one cluster (e.g. 0104/0110 at 0.814) are not listed.
    assert ("0104", "0110") not in items
    assert "1 merges, 3 near-misses" in result.output
    # Committed file: IDs, sizes and scores only. Local page: the text.
    assert TEXT_SENTINEL not in review_file.read_text()
    assert TEXT_SENTINEL not in result.output
    assert TEXT_SENTINEL in page.read_text()


def test_ac11_same_merges_below_threshold_and_item_is_resolved(split_env: SplitEnv) -> None:
    """AC-11: a `same` pair below the threshold ends in one cluster."""
    data_dir, freeze_id, ids = split_env
    review_file, _ = _paths(data_dir, freeze_id, 0.9)
    _review(freeze_id, 0.9)
    _decide(review_file, {("0100", "0103"): "same"})
    _review(freeze_id, 0.9)
    items = _items(review_file)
    assert items[("0100", "0103")]["decision"] == "same"
    assert items[("0100", "0103")]["in_band"] is False  # resolved: no longer an open item

    freeze = load_freeze(data_dir, freeze_id)
    index = GroupIndex(clustering_texts(freeze), MinHashParams())
    a = next(c for c in ids["campaign"] if c.endswith("0100"))
    b = next(c for c in ids["campaign"] if c.endswith("0103"))
    result = build_clusters(index, freeze, 0.9, must_link=[(a, b)])
    cluster_of = {m: c.cluster_id for c in result.clusters for m in c.members}
    assert cluster_of[a] == cluster_of[b]
    assert [(m.a, m.b) for m in result.forced] == [(a, b)]


def test_ac11_must_link_joining_a_cannot_link_pair_is_an_error(split_env: SplitEnv) -> None:
    """AC-11: a `same` pair that would join a `different` pair stops with an error."""
    data_dir, freeze_id, ids = split_env
    freeze = load_freeze(data_dir, freeze_id)
    index = GroupIndex(clustering_texts(freeze), MinHashParams())
    c = {cid[-4:]: cid for cid in ids["campaign"]}
    with pytest.raises(SplitInputError, match="would join cannot-link pair"):
        build_clusters(
            index,
            freeze,
            0.9,
            must_link=[(c["0100"], c["0103"]), (c["0103"], c["0102"])],
            cannot_link=[(c["0100"], c["0102"])],
        )


def test_different_keeps_clusters_apart_and_decisions_survive_threshold_changes(
    split_env: SplitEnv,
) -> None:
    data_dir, freeze_id, _ = split_env
    review_file, _ = _paths(data_dir, freeze_id, 0.9)
    _review(freeze_id, 0.9)
    _decide(review_file, {("0100", "0104"): "different"})
    _review(freeze_id, 0.9)
    items = _items(review_file)
    assert items[("0100", "0104")]["decision"] == "different"
    # With 0104 kept apart, 0104 and 0110 (0.814) are now a near-miss of their own.
    assert items[("0104", "0110")]["kind"] == "near_miss"

    # A much lower threshold: the decision is still there and still applies.
    _review(freeze_id, 0.3)
    low = _items(review_file)
    assert low[("0100", "0104")]["decision"] == "different"
    assert low[("0100", "0104")]["in_band"] is False


def test_review_page_escapes_text_and_blocks_scripts(tmp_path: Path) -> None:
    hostile = "<script>alert(1)</script> <img src=x onerror=alert(2)> "
    cs = [
        FakeComment(300, body=hostile + LETTER),
        FakeComment(301, body=hostile + LETTER + " Signed, a neighbour."),
    ]
    data_dir, freeze_id = build_freeze(tmp_path, cs)
    freeze = load_freeze(data_dir, freeze_id)
    index = GroupIndex(clustering_texts(freeze), MinHashParams())
    items = review_items(index, freeze, 0.9)
    assert items
    review = update_review(None, freeze_id, 0.9, 0.1, index.params, items)
    page = render_html(index, review)
    assert "<script" not in page and "<img" not in page
    assert "&lt;script&gt;" in page
    assert "Content-Security-Policy" in page and "default-src 'none'" in page


def test_review_rejects_file_for_another_freeze(split_env: SplitEnv) -> None:
    data_dir, freeze_id, _ = split_env
    review_file, _ = _paths(data_dir, freeze_id, 0.9)
    _review(freeze_id, 0.9)
    review = json.loads(review_file.read_text())
    review["freeze_id"] = "OTHER.v1"
    review_file.write_text(json.dumps(review))
    result = runner.invoke(app, ["split", "review", freeze_id, "--threshold", "0.9"])
    assert result.exit_code == 1
