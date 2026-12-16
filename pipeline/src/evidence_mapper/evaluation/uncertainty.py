"""Dependence-adjusted intervals, cluster bootstrap and concentration (spec 009 FR-9, AC-5, AC-6;
design v1 §6.3, §8.2; AM-11).

An `Item` is one element of a metric's denominator: y (1 correct / hit, 0 error), a sampling
weight w (1 unless the rate is weighted, design §6.2), its **comment units** (the near-duplicate
clusters it comes from: one for an occurrence, two for a cross-comment pair) and any **extra
labels** (a predicted cluster or gold group, design §6.3 table). Two items are dependent when
their label sets (units and extras) share at least one label.

**Fixed by the design (§6.3), not tuned here:**

- Unweighted: e_i = y_i − p̂; V_dep = J/(J−1) · (1/n²) · Σ_i Σ_i′ 1[share] e_i e_i′ (i = i′
  included); V_bin = p̂(1−p̂)/n; DEFF = max(1, V_dep / V_bin); n_eff = n / DEFF.
- Weighted: e_i = w_i (y_i − R̂); V_dep,w = J/(J−1) · ΣΣ 1[share] e_i e_i′ ÷ (Σw)²;
  n_eff = R̂(1−R̂) / V_dep,w, capped at the raw n.
- Fallbacks: p̂ (R̂) at 0 or 1 → n_eff = J (weighted: min(J, n_Kish), n_Kish = (Σw)²/Σw²);
  J < 10 → n_eff = min(n_eff, J) and the metric is flagged **few units**.
- The adjusted Wilson interval uses p̂ unchanged and n_eff in place of n (§8.2).
- Bootstrap: B replicates; comment units resampled with replacement within their split
  stratum; an item's weight is w × the product of its distinct comment units' draw counts;
  percentile interval; **degenerate** when every item has the same y (no errors).
- Concentration: distinct units in numerator and denominator; the largest single unit's
  share of the errors and of the denominator (an item counts toward each of its units);
  the leave-one-unit-out range of p̂; **concentrated** when one unit holds > 25% of errors.

**Readings fixed here (plan 009 §3).** Shares and leave-one-out use the weights, so for an
unweighted rate they are plain counts. J counts comment units only, never extra labels. For a
weighted rate, the plain Wilson interval is taken at R̂ with the raw n.

The double sum is exact and linear in n: for each item i, the sum of e over the items that
share a label with i is found by inclusion–exclusion over the subsets of i's labels (items
carry at most a few labels).
"""

from __future__ import annotations

import itertools
import math
import random
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from pydantic import BaseModel

from evidence_mapper.evaluation.wilson import Z95

FEW_UNITS = 10
CONCENTRATED_SHARE = 0.25
BOOTSTRAP_B = 10_000
BOOTSTRAP_SEED = 20261213


@dataclass(frozen=True)
class Item:
    y: int  # 1 correct, 0 error
    units: frozenset[str]  # comment units
    w: float = 1.0
    extra: frozenset[str] = field(default_factory=frozenset)

    @property
    def labels(self) -> frozenset[str]:
        return self.units | self.extra


def wilson_p(p: float, n: float, z: float = Z95) -> tuple[float, float] | None:
    """The §8.2 Wilson interval at proportion p and (possibly effective) size n."""
    if n <= 0:
        return None
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(max(0.0, p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return max(0.0, center - half), min(1.0, center + half)


def shared_sum(items: Sequence[Item], e: Sequence[float]) -> float:
    """Σ_i Σ_i′ 1[labels(i) ∩ labels(i′) ≠ ∅] e_i e_i′, i = i′ included."""
    by_subset: dict[frozenset[str], float] = defaultdict(float)
    subsets: list[list[frozenset[str]]] = []
    for it, ei in zip(items, e, strict=True):
        labels = sorted(it.labels)
        subs = [
            frozenset(c)
            for r in range(1, len(labels) + 1)
            for c in itertools.combinations(labels, r)
        ]
        subsets.append(subs)
        for s in subs:
            by_subset[s] += ei
    total = 0.0
    for subs, ei in zip(subsets, e, strict=True):
        near = sum(((-1) ** (len(s) + 1)) * by_subset[s] for s in subs)
        total += ei * near
    return total


class Interval(BaseModel):
    low: float
    high: float


class Concentration(BaseModel):
    units_numerator: int
    units_denominator: int
    max_error_share: float | None
    max_error_unit: str | None
    max_denominator_share: float | None
    max_denominator_unit: str | None
    leave_one_out: Interval | None
    concentrated: bool


class Uncertainty(BaseModel):
    x: int  # raw labeled hits
    n: int  # raw labeled items
    J: int  # distinct comment units in the denominator
    p: float | None  # p̂, or R̂ when weighted
    weighted: bool
    weighted_x: float
    weighted_n: float
    n_kish: float | None
    plain: Interval | None
    deff: float | None
    n_eff: float | None
    fallback: str | None  # "boundary" | None
    few_units: bool
    adjusted: Interval | None
    bootstrap: Interval | None
    degenerate: bool
    bootstrap_b: int
    bootstrap_seed: int
    concentration: Concentration


def _iv(t: tuple[float, float] | None) -> Interval | None:
    return Interval(low=t[0], high=t[1]) if t else None


def effective_size(items: Sequence[Item]) -> tuple[float | None, float | None, str | None, bool]:
    """(DEFF, n_eff, fallback, few_units) under the §6.3 rules."""
    n = len(items)
    if n == 0:
        return None, None, None, False
    J = len(set().union(*(it.units for it in items)))
    weighted = any(it.w != 1.0 for it in items)
    sw = sum(it.w for it in items)
    p = sum(it.w * it.y for it in items) / sw
    few = J < FEW_UNITS
    if p in (0.0, 1.0):
        n_kish = sw * sw / sum(it.w * it.w for it in items)
        n_eff = min(J, n_kish) if weighted else float(J)
        return None, n_eff, "boundary", few
    if J < 2:
        return None, float(J), None, few
    if weighted:
        e = [it.w * (it.y - p) for it in items]
        v_dep = J / (J - 1) * shared_sum(items, e) / (sw * sw)
        n_eff = min(float(n), p * (1 - p) / v_dep) if v_dep > 0 else float(n)
        deff = n / n_eff
    else:
        e = [it.y - p for it in items]
        v_dep = J / (J - 1) * shared_sum(items, e) / (n * n)
        v_bin = p * (1 - p) / n
        deff = max(1.0, v_dep / v_bin)
        n_eff = n / deff
    if few:
        n_eff = min(n_eff, float(J))
    return deff, n_eff, None, few


def draws(
    units: Sequence[str], unit_strata: Mapping[str, str], b: int, seed: int
) -> list[dict[str, int]]:
    """B replicates of draw counts: each stratum's units resampled with replacement."""
    strata: dict[str, list[str]] = defaultdict(list)
    for u in sorted(set(units)):
        strata[unit_strata.get(u, f"own:{u}")].append(u)
    groups = [strata[s] for s in sorted(strata)]
    rng = random.Random(seed)
    out = []
    for _ in range(b):
        count: dict[str, int] = defaultdict(int)
        for members in groups:
            for _ in members:
                count[members[rng.randrange(len(members))]] += 1
        out.append(dict(count))
    return out


def bootstrap(
    items: Sequence[Item],
    unit_strata: Mapping[str, str],
    b: int = BOOTSTRAP_B,
    seed: int = BOOTSTRAP_SEED,
    shared: list[dict[str, int]] | None = None,
) -> tuple[Interval | None, bool]:
    """Percentile interval over cluster-bootstrap replicates; (None, True) when degenerate.
    `shared` draws (from `draws` over every unit of the holdout) make all metrics one
    bootstrap of the same resampled holdouts; without them, draws cover this metric's units."""
    if not items:
        return None, False
    if len({it.y for it in items}) == 1:
        return None, True
    # Collapse items by their comment units: (Σ w·y, Σ w) per key.
    agg: dict[tuple[str, ...], list[float]] = defaultdict(lambda: [0.0, 0.0])
    for it in items:
        key = tuple(sorted(it.units))
        agg[key][0] += it.w * it.y
        agg[key][1] += it.w
    keys = list(agg)
    reps: list[float] = []
    reps_draws = (
        shared if shared is not None else draws([u for k in keys for u in k], unit_strata, b, seed)
    )
    for count in reps_draws:
        num = den = 0.0
        for k in keys:
            m = 1
            for u in k:
                m *= count.get(u, 0)
                if m == 0:
                    break
            if m:
                num += m * agg[k][0]
                den += m * agg[k][1]
        if den > 0:
            reps.append(num / den)
    if not reps:
        return None, False
    reps.sort()
    lo = reps[int(math.floor(0.025 * (len(reps) - 1)))]
    hi = reps[int(math.ceil(0.975 * (len(reps) - 1)))]
    return Interval(low=lo, high=hi), False


def concentration(items: Sequence[Item]) -> Concentration:
    units = sorted(set().union(*(it.units for it in items))) if items else []
    num_units = set().union(*(it.units for it in items if it.y)) if items else set()
    err_w: dict[str, float] = defaultdict(float)
    den_w: dict[str, float] = defaultdict(float)
    total_err = sum(it.w for it in items if not it.y)
    total = sum(it.w for it in items)
    for it in items:
        for u in it.units:
            den_w[u] += it.w
            if not it.y:
                err_w[u] += it.w
    me_unit = max(err_w, key=lambda u: (err_w[u], u)) if err_w else None
    md_unit = max(den_w, key=lambda u: (den_w[u], u)) if den_w else None
    loo: list[float] = []
    for u in units:
        rest = [it for it in items if u not in it.units]
        sw = sum(it.w for it in rest)
        if sw > 0:
            loo.append(sum(it.w * it.y for it in rest) / sw)
    me_share = err_w[me_unit] / total_err if me_unit and total_err else None
    return Concentration(
        units_numerator=len(num_units),
        units_denominator=len(units),
        max_error_share=me_share,
        max_error_unit=me_unit,
        max_denominator_share=den_w[md_unit] / total if md_unit and total else None,
        max_denominator_unit=md_unit,
        leave_one_out=Interval(low=min(loo), high=max(loo)) if loo else None,
        concentrated=bool(me_share is not None and me_share > CONCENTRATED_SHARE),
    )


def assess(
    items: Sequence[Item],
    unit_strata: Mapping[str, str],
    *,
    b: int = BOOTSTRAP_B,
    seed: int = BOOTSTRAP_SEED,
    shared: list[dict[str, int]] | None = None,
) -> Uncertainty:
    """Every §6.3 figure for one metric."""
    n = len(items)
    x = sum(1 for it in items if it.y)
    sw = sum(it.w for it in items)
    swy = sum(it.w * it.y for it in items)
    weighted = any(it.w != 1.0 for it in items)
    J = len(set().union(*(it.units for it in items))) if items else 0
    p = swy / sw if sw > 0 else None
    deff, n_eff, fallback, few = effective_size(items)
    boot, degenerate = bootstrap(items, unit_strata, b, seed, shared)
    if shared is not None:
        b = len(shared)
    return Uncertainty(
        x=x,
        n=n,
        J=J,
        p=p,
        weighted=weighted,
        weighted_x=swy,
        weighted_n=sw,
        n_kish=(sw * sw / sum(it.w * it.w for it in items)) if items else None,
        plain=_iv(wilson_p(p, n)) if p is not None else None,
        deff=deff,
        n_eff=n_eff,
        fallback=fallback,
        few_units=few,
        adjusted=_iv(wilson_p(p, n_eff)) if p is not None and n_eff else None,
        bootstrap=boot,
        degenerate=degenerate,
        bootstrap_b=b,
        bootstrap_seed=seed,
        concentration=concentration(items),
    )
