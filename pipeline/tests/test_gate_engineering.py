"""Spec 009 T5: stability κ and call attribution by data hash (FR-7)."""

import pytest

from evidence_mapper.evaluation import gate_engineering as ge
from evidence_mapper.models.client import DataBlock, ModelClient, ModelRequest
from evidence_mapper.models.fake import FakeAdapter


def test_kappa() -> None:
    assert ge.kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == pytest.approx(1.0)
    assert ge.kappa(["a", "a", "b", "b"], ["a", "b", "a", "b"]) == pytest.approx(0.0)
    assert ge.kappa([], []) is None
    assert ge.kappa(["a", "a"], ["a", "a"]) is None


def test_data_sha_matches_call_record() -> None:
    """A rebuilt request's hash equals the one the client records, so calls are attributed
    to their items exactly."""
    req = ModelRequest(
        model_id="m",
        prompt_id="q@v2",
        system_prompt="s",
        instructions="i",
        data_blocks=[DataBlock(block_id="A", text="x"), DataBlock(block_id="B", text="y")],
        max_output_tokens=10,
    )
    from evidence_mapper.canonicalization.schemas import EquivalenceJudgment

    client = ModelClient(FakeAdapter(['{"judgment": "equivalent"}']))
    rec = client.call(req, EquivalenceJudgment).record
    assert rec.data_sha256 == ge.data_sha(req)
