"""Spec 008 T6: the stratified holdout pool (FR-3, FR-4, AC-4, AC-5). Made-up group IDs."""

from types import SimpleNamespace

import pytest

from evidence_mapper.annotate import pool as pool_mod
from evidence_mapper.annotate.groups import Group
from evidence_mapper.annotate.models import Kind
from evidence_mapper.annotate.pool import Gold, Mapped, VariantInput, build_pool, split_even

# Groups g01..g12: claims g01-g08 (issue I1 for g01-g05, I2 for g06-g08), recommendations
# g09-g12 (issue I1). g01 and g02 come from one comment only (c1); the rest from their own.
CLAIMS = [f"g{n:02d}" for n in range(1, 9)]
RECS = [f"g{n:02d}" for n in range(9, 13)]


def _gold() -> Gold:
    groups = {}
    comments = {}
    for gid in CLAIMS + RECS:
        n = int(gid[1:])
        issue = "I2" if 6 <= n <= 8 else "I1"
        kind = Kind.recommendation if gid in RECS else Kind.claim
        groups[gid] = Group(group_id=gid, issue=issue, kind=kind, members=[f"o{gid}"])
        comments[gid] = frozenset({"c1"}) if gid in ("g01", "g02") else frozenset({f"c{gid}"})
    occ_group = {f"o{gid}": gid for gid in groups}
    return Gold(groups, occ_group, comments, [])


def _build(mapped: dict[str, Mapped], seed: int = 7, n: int = 20) -> pool_mod.PoolFile:
    return build_pool(
        _gold(),
        mapped,
        set_id="x.holdout",
        seed=seed,
        n_comments=n,
        groups_sha256="g",
        step7_sha256="s",
    )


def _mapped() -> dict[str, Mapped]:
    return {
        "C": Mapped("C", 10, 1, merges={("g03", "g04")}, conflicts={("g09", "g10")}),
        "C-run2": Mapped("C-run2", 10, 1, conflicts={("g01", "g02"), ("g05", "g06")}),
        "A": Mapped("A", 5, 5, merges={("g03", "g04"), ("g06", "g07")}, ranks={("g07", "g08"): 3}),
        "ablation-1": Mapped("ablation-1", 10, 1, conflicts={("g11", "g12")}),
    }


def test_ac4_strata_first_wins_no_same_comment() -> None:
    pf = _build(_mapped())
    by = {(p.a, p.b): p for p in pf.pairs}
    assert len(by) == len(pf.pairs)  # each pair once
    assert ("g01", "g02") not in by  # same comment: dropped
    assert pf.same_comment_dropped == 1
    assert by[("g03", "g04")].stratum == "S1"  # C's merge, also A's: S1 wins
    assert by[("g06", "g07")].stratum == "S2" and by[("g06", "g07")].sub == "A:merge"
    assert by[("g11", "g12")].sub == "ablations:conflict"
    for p in pf.pairs:  # same kind only
        assert (p.a in CLAIMS) == (p.b in CLAIMS)


def test_ac4_s1_holds_all_c_predictions() -> None:
    pf = _build(_mapped())
    s1 = {(p.a, p.b) for p in pf.pairs if p.stratum == "S1"}
    assert s1 == {("g03", "g04"), ("g09", "g10"), ("g05", "g06")}
    assert pf.strata["S1"].pool == pf.strata["S1"].drawn == 3


def test_ac4_caps_and_seed_reproducible() -> None:
    caps = pool_mod.caps_for(20)
    assert caps["S3_per_band"] == 10 and caps["S4"] == 50 and caps["S2"] == 100
    a, b = _build(_mapped(), seed=3), _build(_mapped(), seed=3)
    assert a == b
    for name, s in a.strata.items():
        assert s.drawn <= s.pool
        for sub in s.sub.values():
            assert sub.drawn <= sub.pool
    s4 = [p for p in a.pairs if p.stratum == "S4"]
    assert len(s4) == a.strata["S4"].drawn <= caps["S4"]
    s5 = [p for p in a.pairs if p.stratum == "S5"]
    assert all(_gold().groups[p.a].issue != _gold().groups[p.b].issue for p in s5)


def test_ac5_s1_over_limit_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pool_mod, "S1_MAX", 2)
    with pytest.raises(pool_mod.PoolRefusal, match="S1 holds 3 pairs"):
        _build(_mapped())


def test_split_even_redistributes() -> None:
    assert split_even({"a": 3, "b": 500}, 100) == {"a": 3, "b": 97}
    assert split_even({"a": 0, "b": 0}, 10) == {"a": 0, "b": 0}
    assert split_even({"a": 40, "b": 40, "c": 40}, 100) == {"a": 34, "b": 33, "c": 33}


def test_map_variant_expands_propositions(monkeypatch: pytest.MonkeyPatch) -> None:
    # Predicted p1 = {x1, x2} (x1 -> g03, x2 -> g04), p2 = {x3} (-> g05), x4 unmatched.
    matched = [("og03", "x1"), ("og04", "x2"), ("og05", "x3")]
    monkeypatch.setattr(
        pool_mod, "score_extraction", lambda *a, **k: [SimpleNamespace(matched=matched)]
    )
    v = VariantInput(
        variant="C",
        occurrences=[
            {"occurrence_id": f"x{i}", "comment_id": "c", "kind": "claim", "spans": []}
            for i in range(1, 5)
        ],
        propositions={"p1": ["x1", "x2"], "p2": ["x3"], "p3": ["x4"]},
        ranks={"issue_filtered": {"p1|p2": 2, "p2|p3": 30}},
        k=20,
        labels={"p1|p2": "DIRECT_CONFLICT", "p2|p3": "DIRECT_CONFLICT"},
    )
    m = pool_mod.map_variant(v, _gold(), {}, ["c"])
    assert (m.matched, m.unmatched) == (3, 1)
    assert m.merges == {("g03", "g04")}
    assert m.conflicts == {("g03", "g05"), ("g04", "g05")}
    assert m.ranks == {("g03", "g05"): 2, ("g04", "g05"): 2}
