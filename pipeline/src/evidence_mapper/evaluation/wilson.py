"""Rates with numerators, denominators and Wilson 95% intervals (AM-05; design §8.2).

center = (p + z²/2n) / (1 + z²/n); half-width = z·√(p(1−p)/n + z²/4n²) / (1 + z²/n).
Weighted rates keep their raw counts beside the weighted ones; their interval uses the raw
denominator (design §6.3 adjustments belong to the gate report, not dev scoring).
"""

from __future__ import annotations

import math

from pydantic import BaseModel

Z95 = 1.96


def wilson(x: float, n: float, z: float = Z95) -> tuple[float, float] | None:
    if n <= 0:
        return None
    p = x / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, center - half), min(1.0, center + half)


class Rate(BaseModel):
    """x ÷ n, with its Wilson 95% interval. `p` is None when n is 0."""

    x: int
    n: int
    p: float | None
    low: float | None
    high: float | None

    @classmethod
    def of(cls, x: int, n: int) -> Rate:
        interval = wilson(x, n)
        return cls(
            x=x,
            n=n,
            p=x / n if n else None,
            low=interval[0] if interval else None,
            high=interval[1] if interval else None,
        )


class WeightedRate(BaseModel):
    """A rate weighted back by strata (pool ÷ drawn), stated as an estimate, with the raw
    counts it rests on."""

    raw: Rate
    weighted_x: float
    weighted_n: float
    p: float | None

    @classmethod
    def of(cls, items: list[tuple[bool, float]]) -> WeightedRate:
        """`items` are (hit, weight) pairs."""
        wx = sum(w for hit, w in items if hit)
        wn = sum(w for _, w in items)
        return cls(
            raw=Rate.of(sum(1 for hit, _ in items if hit), len(items)),
            weighted_x=wx,
            weighted_n=wn,
            p=wx / wn if wn else None,
        )


def f1(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None:
        return None
    return 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
