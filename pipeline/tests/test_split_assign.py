"""Tests for strata, the split and the order (spec 005: FR-7, FR-8, FR-9; AC-5)."""

import random
from collections import Counter, defaultdict

import pytest

from evidence_mapper.split.assign import HOLDOUT_SHARE, assign, holdout_counts, key
from evidence_mapper.split.strata import length_bucket, submitter_group
from evidence_mapper.split.text import SplitInputError

SEEDS = (20261202, 1, 2, 3, 99)


def _synthetic(rng: random.Random) -> dict[str, str]:
    """Strata of sizes 1 to 40, cluster IDs unique."""
    strata: dict[str, str] = {}
    for s in range(rng.randrange(8, 20)):
        for i in range(rng.randrange(1, 41)):
            strata[f"cl:{s:02d}-{i:03d}"] = f"stratum-{s}"
    return strata


@pytest.mark.parametrize("seed", SEEDS)
def test_ac5_partition_stratum_and_docket_holdout_shares(seed: int) -> None:
    """AC-5: every cluster on exactly one side; strata of >= 5 within one cluster of 60%;
    docket-wide holdout between 55% and 65%."""
    strata = _synthetic(random.Random(seed))
    placed = assign(strata, seed)
    assert set(placed) == set(strata)
    assert all(p.side in ("dev", "holdout") for p in placed.values())

    by_stratum: dict[str, list[str]] = defaultdict(list)
    for cid, s in strata.items():
        by_stratum[s].append(cid)
    for cids in by_stratum.values():
        held = sum(placed[c].side == "holdout" for c in cids)
        if len(cids) >= 5:
            assert abs(held - 0.6 * len(cids)) <= 1
    share = sum(p.side == "holdout" for p in placed.values()) / len(placed)
    assert 0.55 <= share <= 0.65


def test_docket_holdout_count_is_exactly_rounded_share() -> None:
    sizes = {"a": 1, "b": 1, "c": 1, "d": 7, "e": 433 - 10}
    counts = holdout_counts(sizes, 20261202, HOLDOUT_SHARE)
    assert sum(counts.values()) == round(0.6 * 433)  # 259.8 -> 260
    for s, n in sizes.items():
        assert counts[s] in (int(0.6 * n), int(0.6 * n) + 1)


def test_orders_are_permutations_and_targets_marked() -> None:
    strata = _synthetic(random.Random(5))
    placed = assign(strata, 20261202)
    for side, target in (("dev", 30), ("holdout", 100)):
        orders = sorted(p.order for p in placed.values() if p.side == side)
        assert orders == list(range(1, len(orders) + 1))
        marked = [p for p in placed.values() if p.side == side and p.annotate]
        assert len(marked) == min(target, len(orders))
        assert all(p.order <= target for p in marked)


def test_split_depends_only_on_seed_and_ids() -> None:
    strata = _synthetic(random.Random(8))
    first = assign(strata, 20261202)
    shuffled = dict(sorted(strata.items(), key=lambda kv: key(7, "x", kv[0])))
    assert assign(shuffled, 20261202) == first
    assert assign(strata, 20261203) != first


def test_length_buckets() -> None:
    assert [length_bucket(n) for n in (0, 199, 200, 999, 1000, 5000, 5001)] == [
        "<200",
        "<200",
        "200-1000",
        "200-1000",
        "1000-5000",
        "1000-5000",
        ">5000",
    ]


def test_submitter_groups_and_unknown_subtype() -> None:
    assert submitter_group("Public Comment", 1) == "individual"
    assert submitter_group("Government State", 1) == "government"
    assert submitter_group("Company/Organization Comment", None) == "organization"
    assert submitter_group("Mass Mail Campaign", 1) == "campaign"
    assert submitter_group("Public Comment", 57) == "campaign"
    with pytest.raises(SplitInputError, match="Tribal Comment"):
        submitter_group("Tribal Comment", 1)
    with pytest.raises(SplitInputError):
        submitter_group(None, 1)


def test_holdout_share_close_to_60_percent_on_real_like_sizes() -> None:
    sizes = Counter({"len=<200|att=no": 90, "len=200-1000|att=no": 180, "len=1000-5000|att=no": 90})
    sizes.update({"long": 9, "org": 13, "gov": 30, "campaign": 5})
    counts = holdout_counts(dict(sizes), 20261202, HOLDOUT_SHARE)
    assert sum(counts.values()) == round(0.6 * sum(sizes.values()) + 1e-9)
