"""Tests for bottom-k MinHash (spec 005: FR-3)."""

import random

from evidence_mapper.split.minhash import (
    estimate,
    exact_jaccard,
    shingles,
    similar_pairs,
    sketch,
    upper_bound,
)

SEED = 20261202
WORDS = [
    "river",
    "oxygen",
    "criteria",
    "spawning",
    "sturgeon",
    "estuary",
    "monitoring",
    "utility",
    "cost",
    "schedule",
    "salinity",
    "temperature",
    "habitat",
    "discharge",
    "permit",
    "nitrogen",
    "ammonia",
    "season",
    "data",
    "model",
]


def _text(rng: random.Random, n: int) -> str:
    return " ".join(rng.choice(WORDS) + str(rng.randrange(50)) for _ in range(n))


def _edited(rng: random.Random, text: str, share: float) -> str:
    tokens = text.split()
    for i in range(len(tokens)):
        if rng.random() < share:
            tokens[i] = "edit" + str(rng.randrange(10_000))
    return " ".join(tokens)


def test_shingles_short_and_empty_texts() -> None:
    assert shingles("") == set()
    assert shingles("  ,. ") == set()
    assert shingles("See attached") == {"see attached"}
    assert shingles("a b c d e f") == {"a b c d e", "b c d e f"}


def test_sketch_is_deterministic_and_seeded() -> None:
    text = _text(random.Random(1), 400)
    assert sketch(text, seed=SEED) == sketch(text, seed=SEED)
    assert sketch(text, seed=SEED).hashes != sketch(text, seed=SEED + 1).hashes


def test_estimate_close_to_exact_jaccard() -> None:
    rng = random.Random(7)
    for length in (30, 300, 3000):
        for share in (0.0, 0.02, 0.1, 0.3):
            a = _text(rng, length)
            b = _edited(rng, a, share)
            exact = exact_jaccard(a, b)
            est = estimate(sketch(a, seed=SEED), sketch(b, seed=SEED))
            assert abs(est - exact) <= 0.1, (length, share, est, exact)


def test_estimate_exact_when_union_fits_in_sketch() -> None:
    rng = random.Random(3)
    a = _text(rng, 60)
    b = _edited(rng, a, 0.1)
    assert estimate(sketch(a, seed=SEED), sketch(b, seed=SEED)) == exact_jaccard(a, b)


def test_empty_text_never_similar() -> None:
    empty, full = sketch("", seed=SEED), sketch("some words here", seed=SEED)
    assert estimate(empty, full) == 0.0 and estimate(empty, empty) == 0.0


def test_pruning_never_drops_a_pair_at_or_above_threshold() -> None:
    rng = random.Random(11)
    base = _text(rng, 500)
    texts = {f"c{i:02d}": _edited(rng, base, rng.choice((0.0, 0.05, 0.2, 0.5))) for i in range(12)}
    texts["short"] = " ".join(base.split()[:120])  # a prefix: bound ~0.24
    texts["other"] = _text(random.Random(99), 500)
    sketches = {k: sketch(v, seed=SEED) for k, v in texts.items()}
    tau = 0.5
    found = {(a, b) for a, b, _ in similar_pairs(sketches, tau)}
    ids = sorted(texts)
    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            est = estimate(sketches[a], sketches[b])
            assert est <= upper_bound(sketches[a], sketches[b]) + 0.1
            if est >= tau and upper_bound(sketches[a], sketches[b]) >= tau:
                assert (a, b) in found


def test_similar_pairs_sorted_by_falling_score() -> None:
    rng = random.Random(5)
    base = _text(rng, 200)
    sketches = {
        "a": sketch(base, seed=SEED),
        "b": sketch(_edited(rng, base, 0.01), seed=SEED),
        "c": sketch(_edited(rng, base, 0.1), seed=SEED),
    }
    pairs = similar_pairs(sketches, 0.3)
    scores = [p[2] for p in pairs]
    assert scores == sorted(scores, reverse=True)
    assert all(a < b for a, b, _ in pairs)
