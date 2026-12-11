"""Spec 008 T4: the holdout chain end to end with a fake model and embedder (FR-2).

The frozen configuration is the real committed one (prompts, caps, M, K, τ); the comments
are the holdout fixture's made-up text. No Bedrock call is made.
"""

import json
from decimal import Decimal

import pytest
from fake_annotation import HoldoutEnv
from holdout_flow import batch

from evidence_mapper.annotate.tasks import _built
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.models.client import ModelRequest
from evidence_mapper.models.fake import FakeAdapter
from evidence_mapper.retrieval.embed import HashEmbedder
from evidence_mapper.runs import chain
from evidence_mapper.runs import holdout as h
from evidence_mapper.runs.e1 import Spend
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import load_freeze, splits_dir

QUOTES = ("criteria are too strict", "should delay the rule")


def _claim(quote: str) -> dict:
    return {
        "quote": quote,
        "kind": "claim",
        "normalized_statement": quote,
        "issue_primary": "UNMAPPED",
        "evidence_status": "NO_EVIDENCE_IDENTIFIED",
    }


def responder(request: ModelRequest, turns: list) -> str:
    stage = request.prompt_id.split("@")[0]
    blocks = request.data_blocks
    if stage == "e1":
        return json.dumps({"occurrences": [_claim(q) for q in QUOTES if q in blocks[0].text]})
    if stage == "q":
        same = all("criteria" in b.text for b in blocks) or all("delay" in b.text for b in blocks)
        return json.dumps({"judgment": "equivalent" if same else "not_equivalent"})
    if stage == "w":
        return json.dumps({"groups": [[b.block_id] for b in blocks]})
    return json.dumps({"label": "RELATED_COMPATIBLE"})


@pytest.fixture
def ctx(holdout_env: HoldoutEnv, monkeypatch: pytest.MonkeyPatch) -> h.HoldoutContext:
    if not (REPO_ROOT / "data/annotations/dev/challenge/challenge.v1.jsonl").exists():
        pytest.skip("needs the gitignored challenge set (local only)")
    env = holdout_env
    assert batch(env, 10).exit_code == 0
    monkeypatch.setattr(h, "dirty_paths", lambda repo: [])
    checked = h.check_holdout_run(REPO_ROOT / "data", REPO_ROOT)
    index = SplitIndex.load(split_path(splits_dir(env.data_dir), env.split_id))
    freeze = load_freeze(env.data_dir, env.freeze_id)
    ids = tuple(env.reps[:3])
    selection = h.HoldoutSelection(env.split_id, env.set_id, ids)
    return h.HoldoutContext(
        env.data_dir, freeze, index, selection, _built(freeze, index, list(ids)), checked
    )


def _manifest(ctx: h.HoldoutContext, run_id: str) -> dict:
    path = ctx.data_dir / "manifests" / "runs" / f"{run_id}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def test_c_chain_end_to_end(ctx: h.HoldoutContext) -> None:
    adapter = FakeAdapter(responder)
    spend = Spend(budget_usd=Decimal("1"), prices=ctx.checked.prices)
    res = chain.run_c(
        ctx=ctx,
        adapter=adapter,
        embedder=HashEmbedder(),
        model_id=ctx.checked.model_id,
        variant="C",
        spend=spend,
    )
    out = res.output
    assert out.complete
    assert len(out.occurrences) == 6  # two claims in each of three comments
    sizes = sorted(len(ms) for ms in out.propositions.values())
    assert sizes == [3, 3]  # Q merged each quote across the comments
    assert list(out.labels) == ["p0001|p0002"]
    assert out.labels["p0001|p0002"] == "RELATED_COMPATIBLE"
    assert set(out.ranks) == {"issue_filtered", "embeddings"}
    for stage, run_id in out.run_ids.items():
        m = _manifest(ctx, run_id)
        assert m["phase"] == "holdout" and m["stage"] == stage
        assert m["versions"]["frozen_config"] == "step5"
        assert m["inputs"]["comment_ids"] == list(ctx.selection.comment_ids)
        text = json.dumps(m)
        assert all(q not in text for q in QUOTES)  # SP-01: no text in manifests
    assert chain.load_chain(ctx.data_dir, out.run_ids["p2"]) == out


def test_c_stage_over_budget_makes_no_call(ctx: h.HoldoutContext) -> None:
    adapter = FakeAdapter(responder)
    spend = Spend(budget_usd=Decimal("0.0000001"), prices=ctx.checked.prices)
    with pytest.raises(chain.ChainRefusal, match="e1"):
        chain.run_c(
            ctx=ctx,
            adapter=adapter,
            embedder=HashEmbedder(),
            model_id=ctx.checked.model_id,
            variant="C",
            spend=spend,
        )
    assert adapter.call_count == 0


def test_a_b_and_ablation_1(ctx: h.HoldoutContext) -> None:
    adapter = FakeAdapter(responder)
    spend = Spend(budget_usd=Decimal("1"), prices=ctx.checked.prices)
    c1 = chain.run_c(
        ctx=ctx,
        adapter=adapter,
        embedder=HashEmbedder(),
        model_id=ctx.checked.model_id,
        variant="C",
        spend=spend,
    ).output
    b = chain.run_b_w(ctx=ctx, adapter=adapter, c1=c1, spend=spend).output
    assert b.run_ids["e1"] == c1.run_ids["e1"]
    assert len(b.propositions) == 6  # the fake W keeps every item apart
    a1 = chain.run_ablation_1(ctx=ctx, adapter=adapter, c1=c1, spend=spend).output
    assert set(a1.labels) == set(c1.labels)
    assert _manifest(ctx, a1.run_ids["p1"])["stage"] == "p1"
    a = chain.run_a(ctx=ctx, embedder=HashEmbedder()).output
    assert a.model_id is None and a.occurrences
    assert all(r <= chain.K_MAX for r in a.ranks["embeddings"].values())


def test_projection_prints_assumption(ctx: h.HoldoutContext) -> None:
    est = chain.project_c(ctx, ctx.checked.model_id, k=20, m=10)
    assert est.total_usd > 0
    assert "projected" in est.assumptions["projection"]


def test_summary_records_once(ctx: h.HoldoutContext) -> None:
    import typer

    from evidence_mapper.runs import holdout_cli as hc

    res = chain.run_a(ctx=ctx, embedder=HashEmbedder())
    s = hc.load_summary(ctx.data_dir, ctx)
    hc.record(ctx.data_dir, s, res, None)
    again = hc.load_summary(ctx.data_dir, ctx)
    assert again.entries["A"].chain_sha256 == res.output_sha256
    assert again.entries["A"].calls == 0
    with pytest.raises(typer.Exit):
        hc._once(again, "A")
    text = hc.summary_path(ctx.data_dir).read_text(encoding="utf-8")
    assert all(q not in text for q in QUOTES)


def test_b_p1_on_pool_pairs(ctx: h.HoldoutContext) -> None:
    from evidence_mapper.models.items import StatementItem

    def item(i: str) -> StatementItem:
        return StatementItem(item_id=i, kind="claim", quotes=["q"], statement="s")

    pairs = [chain.pair_prompt.PairInput("pair_1", item("g1"), item("g2"))]
    adapter = FakeAdapter(responder)
    spend = Spend(budget_usd=Decimal("1"), prices=ctx.checked.prices)
    out = chain.run_b_p1(ctx=ctx, adapter=adapter, pairs=pairs, pool_sha256="x", spend=spend).output
    assert out.labels == {"pair_1": "RELATED_COMPATIBLE"}
    assert adapter.call_count == 1
