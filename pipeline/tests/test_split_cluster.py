"""Tests for near-duplicate clusters (spec 005: FR-3, FR-6; AC-2, AC-3)."""

from pathlib import Path

import pytest
from fake_api import pdf_bytes
from fake_docket import FakeComment
from fake_freeze import build_freeze

from evidence_mapper.split.cluster import GroupIndex, MinHashParams, build_clusters
from evidence_mapper.split.text import Freeze, SplitInputError, clustering_texts, load_freeze

PARAMS = MinHashParams(seed=20261202)

LETTER = (
    "I am writing to support stronger dissolved oxygen criteria for the Delaware River. "
    "Atlantic sturgeon and shortnose sturgeon depend on the estuary for spawning and nursery "
    "habitat, and low oxygen in summer months threatens the survival of juvenile fish. "
    "The proposed criteria should apply year round in the urban reach, and the agency should "
    "require wastewater plants to cut ammonia discharges on a firm schedule. Please adopt the "
    "most protective option and fund the monitoring needed to show progress. Thank you for "
    "considering my comment on this important rule for the river and the people who live near it."
)
UNRELATED = [
    "The compliance costs for small municipal utilities are not justified by the record. EPA "
    "should extend the schedule by ten years and provide grant funding before any new permit "
    "limits take effect, since ratepayers in our township cannot absorb the increase.",
    "Temperature and salinity data from the upper estuary were not used in the model. The "
    "technical support document relies on a single year of monitoring, which is too short to "
    "characterize variability, and the agency should rerun the analysis with the full record.",
    "Our organization supports the rule but asks that the designated use for the zone between "
    "river miles 108 and 70 be clarified, because the preamble and the regulatory text appear "
    "to describe the boundary differently, which will cause confusion in permit writing.",
]


def _lines(text: str, width: int = 12) -> str:
    words = text.split()
    return "\n".join(" ".join(words[i : i + width]) for i in range(0, len(words), width))


def _variant(text: str, swap: tuple[str, str], extra: str) -> str:
    return text.replace(*swap) + " " + extra


def _campaign_docket(tmp_path: Path) -> tuple[GroupIndex, Freeze, dict[str, list[str]]]:
    copies = [
        LETTER,
        LETTER,  # an exact copy
        _variant(LETTER, ("Thank you", "Thanks"), "Sincerely, a resident of Camden."),
        _variant(LETTER, ("summer months", "the summer"), "Signed, a fisherman."),
        _variant(LETTER, ("firm schedule", "clear schedule"), ""),
    ]
    cs = [FakeComment(100 + i, body=t) for i, t in enumerate(copies)]
    # One copy arrives as a PDF attachment behind a short cover body.
    pdf_copy = FakeComment(110, body="See attached file(s)", attachments=["pdf"])
    cs.append(pdf_copy)
    cs += [FakeComment(120 + i, body=t) for i, t in enumerate(UNRELATED)]
    files = {
        pdf_copy.file_name(1): pdf_bytes(
            [_lines(_variant(LETTER, ("Please", "We ask you to"), ""))]
        )
    }
    data_dir, freeze_id = build_freeze(tmp_path, cs, files)
    freeze = load_freeze(data_dir, freeze_id)
    texts = clustering_texts(freeze)
    ids = {"campaign": [c.id for c in cs[:6]], "unrelated": [c.id for c in cs[6:]]}
    return GroupIndex(texts, PARAMS), freeze, ids


def test_ac2_edited_campaign_copies_form_one_cluster_without_unrelated(tmp_path: Path) -> None:
    """AC-2: a campaign with small edits is one cluster; no unrelated comment joins it."""
    index, freeze, ids = _campaign_docket(tmp_path)
    result = build_clusters(index, freeze, 0.6)
    by_member = {m: c for c in result.clusters for m in c.members}
    campaign = by_member[ids["campaign"][0]]
    assert sorted(campaign.members) == sorted(ids["campaign"])
    for cid in ids["unrelated"]:
        assert by_member[cid].members == [cid]
    assert len(result.clusters) == 1 + len(ids["unrelated"])


def test_ac3_cannot_link_pair_stays_apart_even_through_third_comment(tmp_path: Path) -> None:
    """AC-3: a cannot-link pair ends in different clusters despite high similarity."""
    index, freeze, ids = _campaign_docket(tmp_path)
    a, c = ids["campaign"][2], ids["campaign"][3]  # both join the campaign through the others
    result = build_clusters(index, freeze, 0.6, cannot_link=[(a, c)])
    by_member = {m: cl.cluster_id for cl in result.clusters for m in cl.members}
    assert by_member[a] != by_member[c]
    assert result.skipped  # the blocked merges are recorded
    members = sorted(m for cl in result.clusters for m in cl.members)
    assert members == sorted(index.group_of)  # every comment still in exactly one cluster


def test_cannot_link_inside_exact_group_is_an_error(tmp_path: Path) -> None:
    index, freeze, ids = _campaign_docket(tmp_path)
    with pytest.raises(SplitInputError, match="exact group"):
        build_clusters(index, freeze, 0.6, cannot_link=[(ids["campaign"][0], ids["campaign"][1])])


def test_cannot_link_unknown_comment_is_an_error(tmp_path: Path) -> None:
    index, freeze, ids = _campaign_docket(tmp_path)
    with pytest.raises(SplitInputError, match="unknown comment"):
        build_clusters(index, freeze, 0.6, cannot_link=[(ids["campaign"][0], "nope")])


def test_cluster_id_and_representative_rules(tmp_path: Path) -> None:
    index, freeze, ids = _campaign_docket(tmp_path)
    campaign = next(
        c for c in build_clusters(index, freeze, 0.6).clusters if ids["campaign"][0] in c.members
    )
    assert campaign.cluster_id == f"cl:{min(ids['campaign'])}"
    longest = max(len(index.texts[m].text) for m in campaign.members)
    assert len(index.texts[campaign.representative].text) == longest


def test_representative_ties_go_to_lowest_id(tmp_path: Path) -> None:
    cs = [FakeComment(n, body=LETTER) for n in (205, 201, 203)]  # same text, same posted date
    data_dir, freeze_id = build_freeze(tmp_path, cs)
    freeze = load_freeze(data_dir, freeze_id)
    result = build_clusters(GroupIndex(clustering_texts(freeze), PARAMS), freeze, 0.9)
    assert len(result.clusters) == 1
    assert result.clusters[0].representative == cs[1].id


def test_high_threshold_leaves_edited_copies_apart(tmp_path: Path) -> None:
    index, freeze, ids = _campaign_docket(tmp_path)
    result = build_clusters(index, freeze, 0.99)
    assert len(result.clusters) > 1 + len(ids["unrelated"])
