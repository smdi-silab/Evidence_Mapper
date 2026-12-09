"""Spec 007 T11: no comment text or model output in committed files or logs (AC-6, SP-01).

A sentinel sits in the fixture's comment text (`ANN_SENTINEL`, in every body) and another in
the fake model's output. The flow below uses the spec 007 components in the order a run uses
them: guard, task rebuild, chunking, the model client (with a retry on invalid output that
quotes the sentinel), span verification, call records, the run manifest, a score report, a
selection record and the freeze. Model outputs go to the gitignored work dir, as a run writes
them. Then every committed output, the captured logs (DEBUG) and the CLI output are searched.
"""

import json
import logging
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fake_annotation import ANN_SENTINEL, AnnEnv
from test_models_cost import PROMPT, write_files
from typer.testing import CliRunner

from evidence_mapper.annotate.inputs import load_issue_list, rubric_info
from evidence_mapper.cli import app
from evidence_mapper.extraction.chunk import chunk_task
from evidence_mapper.extraction.schemas import E1Output
from evidence_mapper.extraction.spans import locate
from evidence_mapper.models import prompts as prompts_mod
from evidence_mapper.models.client import DataBlock, ModelClient, ModelRequest
from evidence_mapper.models.fake import FakeAdapter
from evidence_mapper.models.prices import PRICE_FILE, load_prices, runs_manifest_dir
from evidence_mapper.runs import select as S
from evidence_mapper.runs.design import DesignInfo
from evidence_mapper.runs.freeze import FreezeDraft, make_freeze
from evidence_mapper.runs.guard import check_dev_only
from evidence_mapper.runs.inputs import dev_tasks
from evidence_mapper.runs.manifest import (
    CodeInfo,
    CostInfo,
    Hashed,
    ModelInfo,
    RunManifest,
    Timings,
    call_stats,
    inputs_for,
    make_run_id,
    run_work_dir,
    write_call_records,
    write_manifest,
)
from evidence_mapper.runs.report import attach_reports, summary_lines, write_report
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import load_freeze, splits_dir

OUTPUT_SENTINEL = "SENTINEL-MODEL-OUTPUT-3f9a"
MODEL = "openai.gpt-oss-20b-1:0"
runner = CliRunner()


def e1_response(chunk_text: str) -> str:
    quote = chunk_text[: min(60, len(chunk_text))]
    return json.dumps(
        {
            "occurrences": [
                {
                    "quote": quote,
                    "kind": "claim",
                    "normalized_statement": f"{OUTPUT_SENTINEL} restated",
                    "issue_primary": "ISS-COST",
                    "evidence_status": "NO_EVIDENCE_IDENTIFIED",
                    "scope": {"condition": {"value": OUTPUT_SENTINEL, "status": "inferred"}},
                }
            ]
        }
    )


def test_ac6_sentinel_absent_from_committed_and_logs(
    ann_env: AnnEnv,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # The CLI's logging setup sets the root level from this setting: keep it at DEBUG so the
    # check sees every message.
    monkeypatch.setenv("EVIDENCE_MAPPER_LOG_LEVEL", "DEBUG")
    caplog.set_level(logging.DEBUG)
    env = ann_env
    data = env.data_dir
    cli_out: list[str] = []

    # Inputs: a dev set, price and budget files, a prompt.
    r = runner.invoke(
        app,
        [
            "annotate",
            "tasks",
            env.split_id,
            env.main,
            env.rep,
            "--set",
            "devset",
            "--issues",
            str(env.issues_path),
        ],
    )
    assert r.exit_code == 0, r.output
    write_files(data)
    prompts = tmp_path / "prompts"
    (prompts / "e1").mkdir(parents=True)
    (prompts / "e1" / "v1.md").write_text(PROMPT)
    monkeypatch.setattr(prompts_mod, "PROMPTS_DIR", prompts)
    r = runner.invoke(
        app,
        [
            "run",
            "estimate",
            "e1",
            env.split_id,
            "--set",
            "devset",
            "--model",
            MODEL,
            "--prompt",
            "e1@v1",
        ],
    )
    assert r.exit_code == 0, r.output
    cli_out.append(r.output)

    caplog.set_level(logging.DEBUG)
    assert logging.getLogger().getEffectiveLevel() == logging.DEBUG

    # Guard, tasks, chunks.
    index = SplitIndex.load(split_path(splits_dir(data), env.split_id))
    selection = check_dev_only(data, index, env.freeze_id, set_names=["devset"])
    freeze = load_freeze(data, env.freeze_id)
    tasks = dev_tasks(data, freeze, index, selection)
    assert any(ANN_SENTINEL in t.text for t in tasks)  # the sentinel is really in the input
    prompt = prompts_mod.load_prompt("e1@v1")
    issues = load_issue_list(env.issues_path)

    # Model calls: the first response for each chunk is invalid and quotes the sentinels.
    pending: dict[str, int] = {}

    def respond(request: ModelRequest, turns: list) -> str:
        block = request.data_blocks[0]
        pending[block.block_id] = pending.get(block.block_id, 0) + 1
        if pending[block.block_id] == 1:
            return f'{{"occurrences": [{{"quote": "{OUTPUT_SENTINEL} {ANN_SENTINEL}"}}]}}'
        return e1_response(block.text)

    client = ModelClient(FakeAdapter(respond))
    records, outputs, statuses = [], [], []
    for task in tasks:
        for chunk in chunk_task(task):
            text = task.text[chunk.task_start : chunk.task_end]
            request = ModelRequest(
                model_id=MODEL,
                prompt_id=prompt.prompt_id,
                system_prompt=prompt.system,
                instructions=prompt.instructions,
                data_blocks=[DataBlock(block_id=chunk.chunk_id, text=text)],
                max_output_tokens=4096,
                reasoning_effort="low",
            )
            result = client.call(
                request, E1Output, context={"issue_ids": [i.id for i in issues.issues]}
            )
            records.append(result.record)
            if result.output is not None:
                outputs.append(result.output.model_dump(mode="json"))
                for occ in result.output.occurrences:
                    statuses.append(locate(occ.quote, text, chunk.task_start).status)
    assert records and all(r.retries == 1 for r in records)
    assert any(OUTPUT_SENTINEL in json.dumps(o) for o in outputs)

    # Run manifest, call records, outputs, report, selection, freeze.
    now = datetime(2099, 1, 2, tzinfo=UTC)
    run_id = make_run_id("e1", "gpt-oss-20b", now)
    work = run_work_dir(data, run_id)
    work.mkdir(parents=True)
    (work / "e1-output.jsonl").write_text("".join(json.dumps(o) + "\n" for o in outputs))
    write_call_records(data, run_id, records)
    prices = load_prices(runs_manifest_dir(data) / PRICE_FILE)
    manifest = RunManifest(
        run_id=run_id,
        phase="r1",
        stage="e1",
        variant="C",
        inputs=inputs_for(data, freeze, index, selection, rubric_info(), issues),
        design=DesignInfo(version="v1", commit="c" * 40, sha256="d" * 64),
        code=CodeInfo(commit=None, worktree_clean=None, tool_version="0.1.0"),
        prompts=[Hashed(id=prompt.prompt_id, sha256=prompt.sha256)],
        model=ModelInfo(model_id=MODEL, adapter="fake", parameters=dict(records[0].parameters)),
        versions={"chunker": "v1", "span_verifier": "v1"},
        calls=call_stats(records),
        counts={s: statuses.count(s) for s in sorted(set(statuses))},
        cost=CostInfo(
            price_file_sha256=prices.sha256,
            budget_usd=Decimal("1"),
            estimated_usd=Decimal("0.01"),
            measured_usd=Decimal("0.001"),
        ),
        timings=Timings(started_at=now.isoformat(), finished_at=now.isoformat(), wall_ms=1),
    )
    write_manifest(data, manifest)
    hashes = write_report(data, run_id, "e1-score", {"examples": outputs[:1]})  # text: gitignored
    attach_reports(data, run_id, hashes)
    cli_out += summary_lines(data, run_id, hashes)
    option = S.OptionScores(name=MODEL, run_ids=[run_id], deciding=S.Metric(value=0.5, n=10))
    S.record(
        data,
        S.Decision(
            rule="R1",
            subject="model",
            options=[option],
            incumbent=MODEL,
            choice=MODEL,
            outcome="incumbent_kept",
            data_driven=False,
        ),
    )
    root = tmp_path / "root"
    (root / "pipeline/prompts/e1").mkdir(parents=True)
    (root / "pipeline/prompts/e1/v1.md").write_text(PROMPT)
    make_freeze(
        data,
        "t",
        FreezeDraft(
            model_id={"value": MODEL, "selection_id": "sel-001-r1"},
            parameters={"temperature": 0.0},
            prompts={"e1": {"value": "e1@v1"}},
            embedding={"model_id": "x", "revision": "y"},
            versions={},
            files={},
        ),
        manifest.design,
        root=root,
    )

    # The search. Committed outputs: everything under data/manifests/runs and the run
    # manifests' neighbours (annotation task manifests are spec 006's and hold no text).
    committed = [p for p in (data / "manifests").rglob("*") if p.is_file()]
    assert any(p.name.startswith("run-") for p in committed)
    assert any(p.name.startswith("frozen-") for p in committed)
    for path in committed:
        text = path.read_text(encoding="utf-8", errors="replace")
        for sentinel in (ANN_SENTINEL, OUTPUT_SENTINEL):
            assert sentinel not in text, f"{sentinel} in committed {path.relative_to(data)}"
    calls_text = (work / "calls.jsonl").read_text()
    assert ANN_SENTINEL not in calls_text and OUTPUT_SENTINEL not in calls_text
    logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert caplog.records, "nothing was logged; the check would be empty"
    for sentinel in (ANN_SENTINEL, OUTPUT_SENTINEL):
        assert sentinel not in logs
        assert all(sentinel not in out for out in cli_out)
    # The text did go where it belongs: the gitignored work dir.
    assert OUTPUT_SENTINEL in (work / "e1-output.jsonl").read_text()
