"""Spec 009 T2: dependence-adjusted intervals and the bootstrap (FR-9, AC-5, AC-6; design §6.3)."""

import itertools
import math

import pytest

from evidence_mapper.evaluation import uncertainty as u
from evidence_mapper.evaluation.uncertainty import Item


def _brute_v_dep(items: list[Item], e: list[float]) -> float:
    return sum(
        a_e * b_e
        for (a, a_e), (b, b_e) in itertools.product(
            zip(items, e, strict=True), zip(items, e, strict=True)
        )
        if a.labels & b.labels
    )


def _occ(y: int, c: str) -> Item:
    return Item(y=y, units=frozenset({c}))


def test_ac5_shared_sum_matches_brute_force() -> None:
    """AC-5: the inclusion–exclusion sum equals the §6.3 double sum, with pairs and extras."""
    items = [
        Item(1, frozenset({"c1", "c2"}), extra=frozenset({"cluster:k"})),
        Item(0, frozenset({"c2", "c3"})),
        Item(1, frozenset({"c4"}), extra=frozenset({"cluster:k"})),
        Item(0, frozenset({"c1"})),
        Item(1, frozenset({"c5", "c6"})),
    ]
    e = [0.3, -0.7, 0.3, -0.7, 0.3]
    assert u.shared_sum(items, e) == pytest.approx(_brute_v_dep(items, e))


def test_ac5_deff_matches_formula() -> None:
    """AC-5: DEFF and n_eff as §6.3, by hand, for clustered occurrences (J ≥ 10)."""
    items = []
    for i in range(12):
        c = f"c{i}"
        ys = [1, 1, 1, 0] if i < 6 else [1, 1, 1, 1]
        items += [_occ(y, c) for y in ys]
    n = len(items)
    p = sum(it.y for it in items) / n
    e = [it.y - p for it in items]
    J = 12
    v_dep = J / (J - 1) * _brute_v_dep(items, e) / n**2
    deff = max(1.0, v_dep / (p * (1 - p) / n))
    got_deff, n_eff, fallback, few = u.effective_size(items)
    assert got_deff == pytest.approx(deff)
    assert n_eff == pytest.approx(n / deff)
    assert fallback is None and not few
    res = u.assess(items, {}, b=200)
    lo, hi = u.wilson_p(p, n / deff)  # type: ignore[misc]
    assert res.adjusted is not None and res.adjusted.low == pytest.approx(lo)
    assert res.adjusted.high == pytest.approx(hi)


def test_ac5_deff_floored_at_one() -> None:
    """AC-5: errors spread evenly never give an interval narrower than the plain one."""
    items = [_occ(1 if (i + j) % 2 else 0, f"c{i}") for i in range(12) for j in range(2)]
    deff, n_eff, _, _ = u.effective_size(items)
    assert deff == 1.0 and n_eff == len(items)


def test_ac5_boundary_fallbacks() -> None:
    """AC-5: p̂ = 1 gives n_eff = J; weighted gives min(J, n_Kish)."""
    items = [_occ(1, f"c{i}") for i in range(12) for _ in range(5)]
    _, n_eff, fallback, _ = u.effective_size(items)
    assert (n_eff, fallback) == (12, "boundary")
    w = [Item(0, frozenset({f"c{i}"}), w=10.0 if i == 0 else 1.0) for i in range(12)]
    sw = sum(it.w for it in w)
    kish = sw * sw / sum(it.w**2 for it in w)
    _, n_eff, fallback, _ = u.effective_size(w)
    assert fallback == "boundary" and n_eff == pytest.approx(min(12, kish))


def test_ac5_few_units_cap() -> None:
    """AC-5: J < 10 caps n_eff at J and sets few units."""
    items = [_occ(i % 3 != 0, f"c{i % 4}") for i in range(40)]
    _, n_eff, _, few = u.effective_size(items)
    assert few and n_eff is not None and n_eff <= 4


def test_ac5_weighted_neff_capped_at_raw_n() -> None:
    """AC-5: weighting never adds information: n_eff ≤ the raw labeled n."""
    items = [Item(i % 2, frozenset({f"c{i}"}), w=50.0) for i in range(20)]
    _, n_eff, _, _ = u.effective_size(items)
    assert n_eff is not None and n_eff <= 20
    res = u.assess(items, {}, b=100)
    assert res.weighted and res.p == pytest.approx(0.5)


def test_ac6_bootstrap_degenerate_and_seeded() -> None:
    """AC-6: no errors → degenerate; the same seed → the same interval."""
    items = [_occ(1, f"c{i}") for i in range(12)]
    assert u.bootstrap(items, {}) == (None, True)
    mixed = [_occ(i % 3 != 0, f"c{i % 12}") for i in range(48)]
    strata = {f"c{i}": "s1" if i < 6 else "s2" for i in range(12)}
    a = u.bootstrap(mixed, strata, b=500, seed=7)
    b = u.bootstrap(mixed, strata, b=500, seed=7)
    assert a == b and a[0] is not None and not a[1]
    assert a[0].low <= 32 / 48 <= a[0].high


def test_concentration_flags_one_unit() -> None:
    items = [_occ(0, "big")] * 3 + [_occ(1, "big")] + [_occ(i % 5 != 0, f"c{i}") for i in range(20)]
    c = u.concentration(items)
    assert c.max_error_unit == "big" and c.concentrated
    assert c.max_error_share == pytest.approx(3 / 7)
    assert c.leave_one_out is not None and c.leave_one_out.low < c.leave_one_out.high
    assert not math.isnan(c.leave_one_out.low)
