"""Spec 009 AC-9 (leak check) and AC-10 (the report's fixed limits and outcome block)."""

from __future__ import annotations

import pytest

from evidence_mapper.evaluation import gate_report as gr
from evidence_mapper.evaluation.gate_inputs import GateInputError

HOLDOUT = "The agency should extend the comment period for the proposed rule by ninety days."


def _card() -> dict:
    return {
        "comments": 20,
        "references": {
            "pass1": {
                "occurrences": 348,
                "review": {"agree": 348, "drafted": 348},
            },
            "pass2": {"groups": 300, "multi_member": 6},
            "pass3": {
                "pairs": 258,
                "positives": 4,
                "labels": {"DIRECT_CONFLICT": 2, "PARTIAL_OR_QUALIFIED_CONFLICT": 1},
                "review": {"agree": 2, "disagree": 1, "not_sure": 1},
                "second_reading_pairs": 50,
                "second_reading_same_label": 48,
            },
            "judgments": {
                "semantic_tasks": 50,
                "judgments": {"semantic_no": 13, "attribution_no": 20},
                "review": {"agree": 30, "disagree": 3, "not_sure": 0},
            },
        },
        "metrics": [
            {
                "name": "semantic_check",
                "variant": "C",
                "uncertainty": {"p": 0.8, "x": 40, "n": 50, "weighted": False},
            }
        ],
        "gate": {
            "outcome": {"outcome": "NO AUTOMATIC OUTCOME", "reasons": ["r1"]},
            "false_merges_review": {"misleading": False, "reason": "g-1, g-2 reviewed"},
        },
    }


def test_ac9_leak_found_after_whitespace_and_case_changes() -> None:
    sh = gr.shingles([HOLDOUT])
    text = "Intro. THE AGENCY should   extend the comment\nperiod for the proposed rule."
    assert gr.leaks(text, sh)


def test_ac9_counts_and_ids_do_not_leak() -> None:
    sh = gr.shingles([HOLDOUT])
    text = "| Extraction recall | 90.0% | 300/348 | j-0a1b2c3d | the agency |"
    assert gr.leaks(text, sh) == []


def test_ac9_short_overlap_below_window_passes() -> None:
    sh = gr.shingles([HOLDOUT])
    assert gr.leaks("extend the comment period", sh) == []  # 25 characters


def test_ac10_references_state_every_fixed_limit() -> None:
    out = gr.block_references(_card())
    for must in (
        "Claude-drafted, lead-reviewed",  # passes 1 and 2
        "Claude-labeled; the lead reviewed the 4 positive labels",  # pass 3
        "3 conflict labels against AM-05's 30",  # directional
        "Parity (ablation 5, MI-06):** not run",
        "stopped at 20 comments",
        "ADR 0025",
        "dev annotations are Claude's",
        "appendix",
        "blindness rested on instructions only",
        "33 negative judgments",
        "below 0.90",
    ):
        assert must in out, must


def test_ac10_outcome_block_states_rule_and_false_merge_review() -> None:
    out = gr.block_outcome(_card())
    assert "NO AUTOMATIC OUTCOME" in out
    assert "not misleading" in out and "g-1, g-2" in out


def test_render_blocks_keeps_prose_and_replaces_tables() -> None:
    report = "Prose before.\n<!-- gate:outcome -->\nold\n<!-- /gate:outcome -->\nProse after.\n"
    out = gr.render_blocks(report, _card())
    assert out.startswith("Prose before.\n<!-- gate:outcome -->\n**Rule outcome")
    assert "old" not in out and out.endswith("<!-- /gate:outcome -->\nProse after.\n")
    assert gr.render_blocks(out, _card()) == out  # stable: --check passes after a render


def test_render_blocks_refuses_unknown_block() -> None:
    with pytest.raises(GateInputError):
        gr.render_blocks("<!-- gate:nope -->\n<!-- /gate:nope -->", _card())
