"""Variant A pair labels by rule (spec 007 FR-7; design §5.1; plan R4, R5). No model.

For a same-kind pair with cosine c (fixed rules, R5 "conflict rule, fixed"):

1. c ≥ τ_r and a negation mismatch or a number mismatch → `DIRECT_CONFLICT`;
2. c ≥ τ_eq → `EQUIVALENT`;
3. c ≥ τ_r → `RELATED_COMPATIBLE`;
4. otherwise → `UNRELATED`.

**Order.** Plan R5 states the conflict condition as "cosine ≥ τ_r plus a mismatch", with no
upper bound, so the conflict check comes before `EQUIVALENT`; with `EQUIVALENT` first, no pair
above τ_eq could be a conflict. Rubric §3.1 rules 3 and 5 agree: a polarity or quantity
difference rules out equivalence. Read this way before any dev run (2026-12-09).

- **Negation mismatch:** exactly one side contains a negator from the fixed list (word
  tokens, case-insensitive; `n't` contractions included).
- **Number mismatch:** both sides contain numbers and their sets differ, after dropping
  thousands commas and trailing decimal zeros (`5.0` = `5`, `1,000` = `1000`). Units aren't
  converted (variant A is a basic baseline).

Variant A never predicts `PARTIAL_OR_QUALIFIED_CONFLICT` or `INDETERMINATE`.
"""

from __future__ import annotations

import re

from evidence_mapper.annotate.models import PairLabel

RULES_VERSION = "v1"
NEGATORS = frozenset(
    [
        "not",
        "no",
        "never",
        "none",
        "nor",
        "neither",
        "nobody",
        "nothing",
        "cannot",
        "without",
        "can't",
        "won't",
        "don't",
        "doesn't",
        "didn't",
        "isn't",
        "aren't",
        "wasn't",
        "weren't",
        "shouldn't",
        "mustn't",
        "wouldn't",
        "couldn't",
        "hasn't",
        "haven't",
        "hadn't",
    ]
)
_WORD = re.compile(r"[a-z]+(?:[’'][a-z]+)?")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _negated(text: str) -> bool:
    words = [w.replace("’", "'") for w in _WORD.findall(text.lower())]
    return any(w in NEGATORS or w.endswith("n't") for w in words)


def _numbers(text: str) -> frozenset[str]:
    out = set()
    for m in _NUMBER.findall(text):
        n = m.replace(",", "")
        if "." in n:
            n = n.rstrip("0").rstrip(".")
        out.add(n)
    return frozenset(out)


def negation_mismatch(a: str, b: str) -> bool:
    return _negated(a) != _negated(b)


def number_mismatch(a: str, b: str) -> bool:
    na, nb = _numbers(a), _numbers(b)
    return bool(na) and bool(nb) and na != nb


def label(cos: float, text_a: str, text_b: str, tau_eq: float, tau_r: float) -> PairLabel:
    if cos >= tau_r and (negation_mismatch(text_a, text_b) or number_mismatch(text_a, text_b)):
        return PairLabel.DIRECT_CONFLICT
    if cos >= tau_eq:
        return PairLabel.EQUIVALENT
    if cos >= tau_r:
        return PairLabel.RELATED_COMPATIBLE
    return PairLabel.UNRELATED
