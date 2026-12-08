"""Spec 006 T8: groups, pairs and the pass 3 import (FR-6, FR-7; AC-9, AC-10)."""

import json
from itertools import combinations
from pathlib import Path

import pytest
from annotate_flow import adjudicated, cli, pass3_export
from fake_annotation import AnnEnv, write_export

from evidence_mapper.annotate import groups as groups_mod
from evidence_mapper.annotate import ls_import
from evidence_mapper.annotate import pairs as pairs_mod


@pytest.fixture
def grouped(ann_env: AnnEnv, tmp_path: Path) -> tuple[AnnEnv, str]:
    sid = adjudicated(ann_env, tmp_path)
    result = cli("groups", sid, "--proposer", "ann-a")
    assert result.exit_code == 0, result.output
    return ann_env, sid


def _edit(env: AnnEnv, sid: str, change: str) -> None:
    gf = groups_mod.load_groups(env.data_dir, sid)
    assert gf is not None
    groups = list(gf.groups)
    if change == "mix_kind":
        claim = next(g for g in groups if g.issue == "ISS-CRIT" and g.kind == "claim")
        rec = next(g for g in groups if g.issue == "ISS-CRIT" and g.kind == "recommendation")
        groups.remove(rec)
        groups[groups.index(claim)] = claim.model_copy(
            update={"members": claim.members + rec.members}
        )
    elif change == "mix_issue":
        crit = next(g for g in groups if g.issue == "ISS-CRIT" and g.kind == "claim")
        cost = next(g for g in groups if g.issue == "ISS-COST" and g.kind == "claim")
        groups.remove(cost)
        groups[groups.index(crit)] = crit.model_copy(
            update={"members": crit.members + cost.members}
        )
    elif change == "missing":
        groups.pop()
    groups_mod.write_groups(env.data_dir, gf.model_copy(update={"groups": groups}))


@pytest.mark.parametrize(
    ("change", "expect"),
    [
        ("mix_kind", "mixes kinds"),
        ("mix_issue", "mixes primary issues"),
        ("missing", "in no group"),
        ("unreviewed", "isn't reviewed"),
    ],
)
def test_ac9_groups_rejected(grouped: tuple[AnnEnv, str], change: str, expect: str) -> None:
    env, sid = grouped
    if change != "unreviewed":
        _edit(env, sid, change)
    result = cli("pairs", sid, "--seed", "5")
    assert result.exit_code == 1
    assert expect in result.output
    assert not pairs_mod.pairs_path(env.data_dir, sid).exists()


def test_signoff_needs_another_person_and_edits_void_it(grouped: tuple[AnnEnv, str]) -> None:
    env, sid = grouped
    assert cli("groups-signoff", sid, "--reviewer", "ann-a").exit_code == 1
    assert cli("groups-signoff", sid, "--reviewer", "ann-b").exit_code == 0
    gf = groups_mod.load_groups(env.data_dir, sid)
    assert gf is not None and groups_mod.is_reviewed(gf)
    # Merge the two ISS-CRIT claims: valid, but the sign-off no longer holds.
    crit = [g for g in gf.groups if g.issue == "ISS-CRIT" and g.kind == "claim"]
    merged = crit[0].model_copy(update={"members": crit[0].members + crit[1].members})
    groups = [g for g in gf.groups if g not in crit] + [merged]
    groups_mod.write_groups(env.data_dir, gf.model_copy(update={"groups": groups}))
    result = cli("groups", sid)
    assert result.exit_code == 0 and "cleared" in result.output
    assert cli("pairs", sid, "--seed", "5").exit_code == 1


def test_ac10_deterministic_same_kind_unique_complete(grouped: tuple[AnnEnv, str]) -> None:
    env, sid = grouped
    assert cli("groups-signoff", sid, "--reviewer", "ann-b").exit_code == 0
    result = cli("pairs", sid, "--seed", "5", "--cross-issue", "3")
    assert result.exit_code == 0, result.output
    path = pairs_mod.pairs_path(env.data_dir, sid)
    first = path.read_bytes()
    path.unlink()
    assert cli("pairs", sid, "--seed", "5", "--cross-issue", "3").exit_code == 0
    assert path.read_bytes() == first

    pf = pairs_mod.load_pairs(env.data_dir, sid)
    gf = groups_mod.load_groups(env.data_dir, sid)
    assert gf is not None
    kind = {g.group_id: g.kind for g in gf.groups}
    issue = {g.group_id: g.issue for g in gf.groups}
    assert all(kind[p.a] == kind[p.b] == p.kind for p in pf.pairs)
    unordered = [frozenset((p.a, p.b)) for p in pf.pairs]
    assert len(unordered) == len(set(unordered))
    assert all(p.a < p.b for p in pf.pairs)
    expected_within = {
        frozenset((x.group_id, y.group_id))
        for x, y in combinations(gf.groups, 2)
        if x.kind == y.kind and x.issue == y.issue
    }
    within = {frozenset((p.a, p.b)) for p in pf.pairs if p.pair_source == "within_issue"}
    assert within == expected_within and len(within) == 2
    cross = [p for p in pf.pairs if p.pair_source == "random_cross_issue"]
    # Pool: the four cross-issue claim pairs (the recommendation pair is always included).
    assert len(cross) == 3 and pf.cross_issue_available == 4
    assert all(issue[p.a] != issue[p.b] for p in cross)
    assert sorted(p.order for p in pf.pairs) == list(range(len(pf.pairs)))
    # Another seed gives another order or sample.
    path.unlink()
    assert cli("pairs", sid, "--seed", "6", "--cross-issue", "3").exit_code == 0
    assert path.read_bytes() != first


def test_ac10_all_cross_issue_recommendation_pairs(grouped: tuple[AnnEnv, str]) -> None:
    """FR-7 amendment (2026-12-04): every cross-issue pair of recommendation groups is
    present, and the random sample is drawn only from the remaining cross-issue pairs."""
    env, sid = grouped
    assert cli("groups-signoff", sid, "--reviewer", "ann-b").exit_code == 0
    result = cli("pairs", sid, "--seed", "5", "--cross-issue", "10")
    assert result.exit_code == 0, result.output
    pf = pairs_mod.load_pairs(env.data_dir, sid)
    gf = groups_mod.load_groups(env.data_dir, sid)
    assert gf is not None
    recs = [g for g in gf.groups if g.kind == "recommendation"]
    expected = {
        frozenset((x.group_id, y.group_id)) for x, y in combinations(recs, 2) if x.issue != y.issue
    }
    got = {frozenset((p.a, p.b)) for p in pf.pairs if p.pair_source == "cross_issue_recommendation"}
    assert got == expected and len(got) == 1
    sampled = [p for p in pf.pairs if p.pair_source == "random_cross_issue"]
    assert all(p.kind == "claim" for p in sampled)
    assert len(sampled) == pf.cross_issue_available == 4
    unordered = [frozenset((p.a, p.b)) for p in pf.pairs]
    assert len(unordered) == len(set(unordered)) == 2 + 1 + 4


def test_ac10_cross_issue_recommendations_can_be_left_out(grouped: tuple[AnnEnv, str]) -> None:
    """`--no-cross-issue-recommendations` rebuilds the original pairing."""
    env, sid = grouped
    assert cli("groups-signoff", sid, "--reviewer", "ann-b").exit_code == 0
    args = ("pairs", sid, "--seed", "5", "--cross-issue", "3", "--no-cross-issue-recommendations")
    result = cli(*args)
    assert result.exit_code == 0, result.output
    pf = pairs_mod.load_pairs(env.data_dir, sid)
    assert not [p for p in pf.pairs if p.pair_source == "cross_issue_recommendation"]
    assert pf.cross_issue_available == 5
    assert sum(p.pair_source == "random_cross_issue" for p in pf.pairs) == 3


def test_pass3_import(grouped: tuple[AnnEnv, str], tmp_path: Path) -> None:
    env, sid = grouped
    assert cli("groups-signoff", sid, "--reviewer", "ann-b").exit_code == 0
    assert cli("pairs", sid, "--seed", "5", "--cross-issue", "3").exit_code == 0
    labels = {
        0: {"label": ["DIRECT_CONFLICT"], "dimension": ["value"], "notes": "A note."},
        1: {
            "label": ["INDETERMINATE"],
            "indeterminate_reason": ["ambiguous_term"],
            "uncertain": ["uncertain"],
        },
    }
    path = write_export(tmp_path / "p3.json", pass3_export(env, sid, labels, 30.0))
    result = cli("import", str(path), "--set", sid, "--pass", "3", "--annotator", "ann-a")
    assert result.exit_code == 0, result.output
    recs = [
        json.loads(line)
        for line in ls_import.raw_path(env.data_dir, sid, "ann-a", 3, "pair_labels")
        .read_text()
        .splitlines()
    ]
    assert len(recs) == 6  # 2 within issue, 1 recommendation across issues, 3 sampled
    assert {r["label"] for r in recs} >= {"DIRECT_CONFLICT", "INDETERMINATE", "UNRELATED"}
    entry = ls_import.load_import_manifest(env.data_dir, sid).imports["ann-a.pass3"]
    assert entry.counts["pairs"] == 6 and entry.timing[0]["lead_time"] == 30.0
    assert entry.counts["cross_issue_recommendation"] == 1

    bad = write_export(
        tmp_path / "bad.json", pass3_export(env, sid, {0: {"label": ["INDETERMINATE"]}}, 30.0)
    )
    result = cli("import", str(bad), "--set", sid, "--pass", "3", "--annotator", "ann-b")
    assert result.exit_code == 1 and "invalid label" in result.output


def test_ac10_cap_cli(grouped: tuple[AnnEnv, str]) -> None:
    """FR-7 amendment (2026-12-08), through the CLI: a cap at or above the full pairing
    changes nothing; below it, same-comment pairs are dropped (here every group comes from
    the one fake comment) and the cap is recorded."""
    env, sid = grouped
    assert cli("groups-signoff", sid, "--reviewer", "ann-b").exit_code == 0
    path = pairs_mod.pairs_path(env.data_dir, sid)
    # A cap at or above the full pairing changes nothing, byte for byte.
    assert cli("pairs", sid, "--seed", "5").exit_code == 0
    full = path.read_bytes()
    n_full = len(pairs_mod.load_pairs(env.data_dir, sid).pairs)
    path.unlink()
    assert cli("pairs", sid, "--seed", "5", "--max-pairs", str(n_full)).exit_code == 0
    assert path.read_bytes() == full
    assert "max_pairs" not in json.loads(full)
    path.unlink()
    result = cli("pairs", sid, "--seed", "5", "--max-pairs", "3")
    assert result.exit_code == 0, result.output
    assert "Capped at 3" in result.output
    pf = pairs_mod.load_pairs(env.data_dir, sid)
    assert pf.max_pairs == 3 and pf.pairs == [] and pf.same_comment_dropped > 0


def _many_groups() -> tuple[groups_mod.GroupsFile, dict[str, frozenset[str]]]:
    """Groups over four comments: each comment has two claims and two recommendations in
    each of two issues."""
    groups, comments = [], {}
    for c in range(4):
        for issue in ("ISS-A", "ISS-B"):
            for kind in ("claim", "recommendation"):
                for k in range(2):
                    gid = f"grp_{c}{issue[-1]}{kind[0]}{k}"
                    groups.append(
                        groups_mod.Group(group_id=gid, issue=issue, kind=kind, members=[gid])
                    )
                    comments[gid] = frozenset({f"c{c}"})
    gf = groups_mod.GroupsFile(set_id="s", occurrences_sha256="0" * 64, proposer="p", groups=groups)
    gf = gf.model_copy(
        update={"reviewer": "r", "reviewed_groups_sha256": groups_mod.groups_hash(groups)}
    )
    return gf, comments


def test_ac10_cap_stratified_sample() -> None:
    gf, comments = _many_groups()
    full = pairs_mod.build_pairs(gf, seed=5, cross_issue=10)
    pf = pairs_mod.build_pairs(gf, seed=5, cross_issue=4, max_pairs=30, comments=comments)
    assert len(full.pairs) > 30 and pf.max_pairs == 30 and len(pf.pairs) == 30
    assert all(len(comments[p.a] | comments[p.b]) == 2 for p in pf.pairs)
    assert pf.same_comment_dropped > 0
    s = pf.strata
    assert s["claim_cross_issue"].drawn == 4
    assert s["recommendation"].drawn == 13 and s["claim_within_issue"].drawn == 13
    assert sum(x.drawn for x in s.values()) == 30
    kinds = {g.group_id: g.kind for g in gf.groups}
    issues = {g.group_id: g.issue for g in gf.groups}
    recs = [p for p in pf.pairs if kinds[p.a] == "recommendation"]
    assert len(recs) == 13
    assert {p.pair_source for p in recs} <= {"within_issue", "cross_issue_recommendation"}
    claims = [p for p in pf.pairs if kinds[p.a] == "claim"]
    assert sum(issues[p.a] == issues[p.b] for p in claims) == 13
    unordered = [frozenset((p.a, p.b)) for p in pf.pairs]
    assert len(set(unordered)) == 30
    again = pairs_mod.build_pairs(gf, seed=5, cross_issue=4, max_pairs=30, comments=comments)
    assert again == pf
    other = pairs_mod.build_pairs(gf, seed=6, cross_issue=4, max_pairs=30, comments=comments)
    assert {p.pair_id for p in other.pairs} != {p.pair_id for p in pf.pairs}
    # A stratum too small for its share passes the rest to the other.
    small = pairs_mod.build_pairs(gf, seed=5, cross_issue=0, max_pairs=100, comments=comments)
    assert small.strata["claim_within_issue"].drawn == small.strata["claim_within_issue"].pool == 48
    assert small.strata["recommendation"].drawn == 52 and len(small.pairs) == 100
