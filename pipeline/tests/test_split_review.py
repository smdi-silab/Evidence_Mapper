"""Tests for `split review` (spec 005: FR-5, FR-14)."""

import json
from pathlib import Path

from conftest import SplitEnv
from fake_docket import FakeComment
from fake_freeze import LETTER, TEXT_SENTINEL, build_freeze
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.split.cluster import GroupIndex, MinHashParams
from evidence_mapper.split.review import band_pairs, render_html, update_review
from evidence_mapper.split.text import clustering_texts, load_freeze

runner = CliRunner()


def _paths(data_dir: Path, freeze_id: str, tau: float) -> tuple[Path, Path]:
    return (
        data_dir / "manifests" / "splits" / f"{freeze_id}.review.json",
        data_dir / "work" / "splits" / freeze_id / f"review-{tau:.2f}.html",
    )


def test_review_lists_band_pairs_with_exact_scores(split_env: SplitEnv) -> None:
    data_dir, freeze_id, _ = split_env
    result = runner.invoke(app, ["split", "review", freeze_id, "--threshold", "0.9"])
    assert result.exit_code == 0, result.output
    review_file, page = _paths(data_dir, freeze_id, 0.9)
    review = json.loads(review_file.read_text())
    assert review["threshold"] == 0.9 and review["band"] == 0.1
    assert review["pairs"], "the edited campaign copies should fall in the band"
    for p in review["pairs"]:
        assert 0.8 <= p["estimate"] < 1.0
        assert p["exact"] is not None and p["decision"] is None
    # Committed file: IDs and scores only. Local page: the text.
    assert TEXT_SENTINEL not in review_file.read_text()
    assert TEXT_SENTINEL not in result.output
    assert TEXT_SENTINEL in page.read_text()


def test_review_rerun_keeps_decisions_even_outside_the_band(split_env: SplitEnv) -> None:
    data_dir, freeze_id, _ = split_env
    review_file, _ = _paths(data_dir, freeze_id, 0.9)
    assert runner.invoke(app, ["split", "review", freeze_id, "--threshold", "0.9"]).exit_code == 0
    review = json.loads(review_file.read_text())
    first = review["pairs"][0]
    first["decision"] = "different"
    review_file.write_text(json.dumps(review))

    # Same threshold: the decision is kept.
    assert runner.invoke(app, ["split", "review", freeze_id, "--threshold", "0.9"]).exit_code == 0
    again = {(p["a"], p["b"]): p for p in json.loads(review_file.read_text())["pairs"]}
    assert again[(first["a"], first["b"])]["decision"] == "different"

    # A much lower threshold moves the pair out of the band: the decision still survives.
    assert runner.invoke(app, ["split", "review", freeze_id, "--threshold", "0.3"]).exit_code == 0
    low = {(p["a"], p["b"]): p for p in json.loads(review_file.read_text())["pairs"]}
    kept = low[(first["a"], first["b"])]
    assert kept["decision"] == "different" and kept["in_band"] is False


def test_review_page_escapes_text_and_blocks_scripts(tmp_path: Path) -> None:
    hostile = "<script>alert(1)</script> <img src=x onerror=alert(2)> "
    cs = [
        FakeComment(300, body=hostile + LETTER),
        FakeComment(301, body=hostile + LETTER + " Signed, a neighbour."),
    ]
    data_dir, freeze_id = build_freeze(tmp_path, cs)
    index = GroupIndex(clustering_texts(load_freeze(data_dir, freeze_id)), MinHashParams())

    pairs = band_pairs(index, 0.9)
    assert pairs
    review = update_review(None, freeze_id, 0.9, 0.1, index.params, pairs)
    page = render_html(index, review)
    assert "<script" not in page and "<img" not in page
    assert "&lt;script&gt;" in page
    assert "Content-Security-Policy" in page and "default-src 'none'" in page


def test_review_rejects_file_for_another_freeze(split_env: SplitEnv) -> None:
    data_dir, freeze_id, _ = split_env
    review_file, _ = _paths(data_dir, freeze_id, 0.9)
    assert runner.invoke(app, ["split", "review", freeze_id, "--threshold", "0.9"]).exit_code == 0
    review = json.loads(review_file.read_text())
    review["freeze_id"] = "OTHER.v1"
    review_file.write_text(json.dumps(review))
    result = runner.invoke(app, ["split", "review", freeze_id, "--threshold", "0.9"])
    assert result.exit_code == 1
