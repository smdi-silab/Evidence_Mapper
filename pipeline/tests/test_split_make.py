"""Tests for `split make` and the manifest (spec 005: FR-6 to FR-12, FR-14; AC-4, AC-6, AC-10)."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import SplitEnv
from fake_docket import FakeComment
from fake_freeze import build_freeze, long_pdf
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.split import manifest as split_manifest
from evidence_mapper.split.manifest import GitInfo, SplitExistsError, make_split
from evidence_mapper.split.text import SplitInputError

runner = CliRunner()
GIT = GitInfo(code_commit="c0de", worktree_clean=True, design_commit="d351", design_sha256="ab")
NOW = datetime(2099, 6, 1, tzinfo=UTC)
TAU = 0.6


@pytest.fixture(autouse=True)
def _fake_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(split_manifest, "git_info", lambda: GIT)


def review(data_dir: Path, freeze_id: str, tau: float = TAU, decision: str = "same") -> Path:
    """Run `split review` and decide every band pair."""
    result = runner.invoke(app, ["split", "review", freeze_id, "--threshold", str(tau)])
    assert result.exit_code == 0, result.output
    path = data_dir / "manifests" / "splits" / f"{freeze_id}.review.json"
    data = json.loads(path.read_text())
    for p in data["pairs"]:
        p["decision"] = decision
    path.write_text(json.dumps(data))
    return path


def make(freeze_id: str, *extra: str, tau: float = TAU) -> object:
    return runner.invoke(app, ["split", "make", freeze_id, "--threshold", str(tau), *extra])


def load(data_dir: Path, split_id: str) -> dict:
    return json.loads((data_dir / "manifests" / "splits" / f"{split_id}.json").read_text())


def test_ac4_two_runs_give_identical_clusters_sides_and_order(split_env: SplitEnv) -> None:
    """AC-4: same freeze, parameters, review file and seed -> identical clusters, sides, order."""
    data_dir, freeze_id, ids = split_env
    review(data_dir, freeze_id)
    for sid in ("run-a", "run-b"):
        result = make(freeze_id, "--split-id", sid)
        assert result.exit_code == 0, result.output
    a, b = load(data_dir, "run-a"), load(data_dir, "run-b")
    assert a["clusters"] == b["clusters"]
    assert a["params"] == b["params"] and a["counts"] == b["counts"]
    campaign = next(
        c
        for c in a["clusters"]
        if ids["campaign"][0]
        in c["representative"] + "".join(m["comment_id"] for m in c["members"])
    )
    assert sorted(m["comment_id"] for m in campaign["members"]) == sorted(ids["campaign"])
    assert campaign["stratum"]["submitter"] == "individual"


def test_ac6_existing_split_id_refused_and_unchanged(split_env: SplitEnv) -> None:
    """AC-6: writing an existing split ID is refused and changes nothing."""
    data_dir, freeze_id, _ = split_env
    review(data_dir, freeze_id)
    assert make(freeze_id, "--split-id", "locked").exit_code == 0
    path = data_dir / "manifests" / "splits" / "locked.json"
    before = path.read_bytes()
    result = make(freeze_id, "--split-id", "locked", "--notes", "try again")
    assert result.exit_code == 1 and "never overwritten" in result.output
    assert path.read_bytes() == before


def test_default_split_ids_count_up(split_env: SplitEnv) -> None:
    data_dir, freeze_id, _ = split_env
    review(data_dir, freeze_id)
    assert make(freeze_id).exit_code == 0
    assert make(freeze_id).exit_code == 0
    splits = data_dir / "manifests" / "splits"
    assert (splits / f"{freeze_id}.split1.json").is_file()
    assert (splits / f"{freeze_id}.split2.json").is_file()


def test_manifest_records_inputs_and_partition(split_env: SplitEnv) -> None:
    data_dir, freeze_id, ids = split_env
    review(data_dir, freeze_id)
    assert make(freeze_id, "--split-id", "s").exit_code == 0
    m = load(data_dir, "s")
    assert m["git"]["design_commit"] == "d351" and m["params"]["seed"] == 20261202
    assert m["params"]["threshold"] == TAU and m["params"]["holdout_share"] == "3/5"
    assert m["review_sha256"] and m["sections_sha256"] is None  # no long attachments here
    members = [mem["comment_id"] for c in m["clusters"] for mem in c["members"]]
    assert sorted(members) == sorted(ids["campaign"] + ids["unrelated"])
    assert len(members) == len(set(members))
    assert {c["side"] for c in m["clusters"]} <= {"dev", "holdout"}


def test_cannot_link_from_review_applies(split_env: SplitEnv) -> None:
    data_dir, freeze_id, _ = split_env
    # At 0.9 the edited campaign copies are in the band; "different" makes them cannot-link.
    review(data_dir, freeze_id, tau=0.9, decision="different")
    assert make(freeze_id, "--split-id", "apart", tau=0.9).exit_code == 0
    m = load(data_dir, "apart")
    decided = json.loads(
        (data_dir / "manifests" / "splits" / f"{freeze_id}.review.json").read_text()
    )
    cluster_of = {mem["comment_id"]: c["cluster_id"] for c in m["clusters"] for mem in c["members"]}
    assert decided["pairs"]
    for p in decided["pairs"]:
        assert cluster_of[p["a"]] != cluster_of[p["b"]]


@pytest.mark.parametrize("problem", ["no-review", "undecided", "other-threshold"])
def test_make_refuses_without_a_complete_review(split_env: SplitEnv, problem: str) -> None:
    data_dir, freeze_id, _ = split_env
    tau = 0.9  # the campaign's edited copies fall in this band
    if problem == "undecided":
        runner.invoke(app, ["split", "review", freeze_id, "--threshold", str(tau)])
    if problem == "other-threshold":
        review(data_dir, freeze_id, tau=0.7)
    result = make(freeze_id, tau=tau)
    assert result.exit_code == 1
    assert not list((data_dir / "manifests" / "splits").glob("*.split*.json"))


def test_make_refuses_when_design_has_uncommitted_changes(split_env: SplitEnv) -> None:
    data_dir, freeze_id, _ = split_env
    review(data_dir, freeze_id)
    with pytest.raises(SplitInputError, match="uncommitted"):
        make_split(
            data_dir,
            freeze_id,
            threshold=TAU,
            params=split_manifest.MinHashParams(),
            git=GIT.model_copy(update={"design_dirty": True}),
        )


def test_split_id_with_path_is_rejected(split_env: SplitEnv) -> None:
    data_dir, freeze_id, _ = split_env
    review(data_dir, freeze_id)
    assert make(freeze_id, "--split-id", "../escape").exit_code == 1
    assert not (data_dir / "manifests" / "escape.json").exists()


# AC-10: sections


@pytest.fixture
def long_split_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, str, str]:
    from evidence_mapper.config import Settings

    c = FakeComment(500, body="See attached.", attachments=["pdf"])
    other = FakeComment(501, body="A separate comment about monitoring costs in the river basin.")
    files = {c.file_name(1): long_pdf(20, {1: "Introduction", 4: "Oxygen"}, toc=True)}
    data_dir, freeze_id = build_freeze(tmp_path, [c, other], files)
    for name in Settings.env_names():
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("EVIDENCE_MAPPER_DATA_DIR", str(data_dir))
    return data_dir, freeze_id, f"{c.id}_attachment_1"


def test_ac10_selected_pages_recorded_and_others_excluded(
    long_split_env: tuple[Path, str, str],
) -> None:
    """AC-10: pages 3 to 7 selected -> recorded; every other page excluded."""
    data_dir, freeze_id, att = long_split_env
    review(data_dir, freeze_id)
    assert runner.invoke(app, ["split", "headings", freeze_id]).exit_code == 0

    # Not filled in yet: refused.
    assert make(freeze_id, "--split-id", "early").exit_code == 1

    path = data_dir / "manifests" / "splits" / f"{freeze_id}.sections.json"
    data = json.loads(path.read_text())
    data["attachments"][att]["pages"] = [[3, 7]]
    path.write_text(json.dumps(data))
    result = make(freeze_id, "--split-id", "with-sections")
    assert result.exit_code == 0, result.output
    m = load(data_dir, "with-sections")
    record = next(c for c in m["clusters"] if att in c["sections"])["sections"][att]
    assert record["pages"] == [[3, 7]]
    assert record["excluded_pages"] == [1, 2, *range(8, 21)]
    assert m["sections_sha256"]


def test_page_range_past_the_end_is_refused(long_split_env: tuple[Path, str, str]) -> None:
    data_dir, freeze_id, att = long_split_env
    review(data_dir, freeze_id)
    assert runner.invoke(app, ["split", "headings", freeze_id]).exit_code == 0
    path = data_dir / "manifests" / "splits" / f"{freeze_id}.sections.json"
    data = json.loads(path.read_text())
    data["attachments"][att]["pages"] = [[18, 25]]
    path.write_text(json.dumps(data))
    result = make(freeze_id)
    assert result.exit_code == 1 and "past the last page" in result.output


def test_split_exists_error_from_library(split_env: SplitEnv) -> None:
    data_dir, freeze_id, _ = split_env
    review(data_dir, freeze_id)
    kwargs = {"threshold": TAU, "params": split_manifest.MinHashParams(), "git": GIT, "now": NOW}
    make_split(data_dir, freeze_id, split_id="x", **kwargs)
    with pytest.raises(SplitExistsError):
        make_split(data_dir, freeze_id, split_id="x", **kwargs)
