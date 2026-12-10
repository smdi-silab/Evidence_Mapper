"""Spec 007 T12: `models list`, `models access-check` and the shortlist file (FR-6).

The catalog calls run against botocore's Stubber: no AWS call is made.
"""

import json
from collections.abc import Iterator
from pathlib import Path

import boto3
import pytest
from botocore.stub import Stubber
from typer.testing import CliRunner

from evidence_mapper.cli import app
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.models import cli as models_cli
from evidence_mapper.models.bedrock import BedrockCatalog
from evidence_mapper.models.prices import PRICE_FILE, load_prices, runs_manifest_dir
from evidence_mapper.models.shortlist import (
    SHORTLIST_FILE,
    AccessRecord,
    Shortlist,
    ShortlistError,
    load_shortlist,
)

runner = CliRunner()
GPT = "openai.gpt-oss-20b-1:0"
QWEN = "qwen.qwen3-32b-v1:0"
AVAILABLE = {
    "modelId": "x",
    "agreementAvailability": {"status": "AVAILABLE"},
    "authorizationStatus": "AUTHORIZED",
    "entitlementAvailability": "AVAILABLE",
    "regionAvailability": "AVAILABLE",
}


def summary(model_id: str, provider: str, inputs: list[str] | None = None) -> dict:
    return {
        "modelArn": f"arn:aws:bedrock:us-east-1::foundation-model/{model_id}",
        "modelId": model_id,
        "modelName": model_id,
        "providerName": provider,
        "inputModalities": inputs or ["TEXT"],
        "outputModalities": ["TEXT"],
        "inferenceTypesSupported": ["ON_DEMAND"],
        "modelLifecycle": {"status": "ACTIVE"},
    }


def details(model_id: str, types: list[str] | None = None) -> dict:
    return {
        "modelDetails": {
            "modelArn": f"arn:aws:bedrock:us-east-1::foundation-model/{model_id}",
            "modelId": model_id,
            "inferenceTypesSupported": types or ["ON_DEMAND"],
        }
    }


@pytest.fixture
def stubbed(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[BedrockCatalog, Stubber]]:
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    control = boto3.Session().client(
        "bedrock",
        region_name="us-east-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    catalog = BedrockCatalog(control=control)
    monkeypatch.setattr(models_cli, "_catalog", lambda settings: catalog)
    with Stubber(control) as stubber:
        yield catalog, stubber
        stubber.assert_no_pending_responses()


def stub_access(stubber: Stubber, model_id: str, **override: object) -> None:
    stubber.add_response("get_foundation_model", details(model_id), {"modelIdentifier": model_id})
    stubber.add_response(
        "get_foundation_model_availability", {**AVAILABLE, **override}, {"modelId": model_id}
    )


def test_list_filters_closed_providers_and_non_text_inputs(
    stubbed: tuple[BedrockCatalog, Stubber],
) -> None:
    catalog, stubber = stubbed
    response = {
        "modelSummaries": [
            summary(QWEN, "Qwen"),
            summary("amazon.nova-micro-v1:0", "Amazon"),
            summary("x.speech-only", "X", inputs=["SPEECH"]),
            summary(GPT, "OpenAI"),
        ]
    }
    stubber.add_response(
        "list_foundation_models",
        response,
        {"byOutputModality": "TEXT", "byInferenceType": "ON_DEMAND"},
    )
    result = runner.invoke(app, ["models", "list"])
    assert result.exit_code == 0, result.output
    assert GPT in result.output and QWEN in result.output
    assert "amazon.nova-micro" not in result.output
    assert "x.speech-only" not in result.output
    assert result.output.index(GPT) < result.output.index(QWEN)
    assert "$" not in result.output  # IDs only, no prices


def test_list_all_includes_closed_providers(stubbed: tuple[BedrockCatalog, Stubber]) -> None:
    _, stubber = stubbed
    stubber.add_response(
        "list_foundation_models", {"modelSummaries": [summary("amazon.nova-micro-v1:0", "Amazon")]}
    )
    result = runner.invoke(app, ["models", "list", "--all"])
    assert result.exit_code == 0 and "amazon.nova-micro-v1:0" in result.output


def test_access_check_invocable_writes_record(
    stubbed: tuple[BedrockCatalog, Stubber], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, stubber = stubbed
    monkeypatch.setenv("EVIDENCE_MAPPER_DATA_DIR", str(tmp_path))
    stub_access(stubber, GPT)
    stub_access(stubber, QWEN)
    result = runner.invoke(app, ["models", "access-check", GPT, QWEN, "--write"])
    assert result.exit_code == 0, result.output
    assert result.output.count(" invocable\n") == 2
    [path] = runs_manifest_dir(tmp_path).glob("access-check.*.json")
    record = AccessRecord.model_validate_json(path.read_text())
    assert [r.model_id for r in record.results] == [GPT, QWEN]
    assert all(r.invocable for r in record.results)


def test_access_check_names_blockers_and_exits_3(
    stubbed: tuple[BedrockCatalog, Stubber],
) -> None:
    _, stubber = stubbed
    stub_access(stubber, GPT, authorizationStatus="NOT_AUTHORIZED")
    result = runner.invoke(app, ["models", "access-check", GPT])
    assert result.exit_code == 3
    assert "needs enabling: authorizationStatus=NOT_AUTHORIZED" in result.output


def test_access_check_unknown_model_is_not_offered(
    stubbed: tuple[BedrockCatalog, Stubber],
) -> None:
    _, stubber = stubbed
    stubber.add_client_error("get_foundation_model", "ResourceNotFoundException")
    result = runner.invoke(app, ["models", "access-check", "nobody.model-v1:0"])
    assert result.exit_code == 3
    assert "not offered in this region" in result.output


def test_access_check_aws_error_prints_code_only(
    stubbed: tuple[BedrockCatalog, Stubber],
) -> None:
    _, stubber = stubbed
    stubber.add_client_error(
        "get_foundation_model", "AccessDeniedException", "arn:aws:iam::123456789012:user/x"
    )
    result = runner.invoke(app, ["models", "access-check", GPT])
    assert result.exit_code == 1
    assert "AccessDeniedException" in result.output
    assert "123456789012" not in result.output


def candidate(model_id: str) -> dict:
    return {
        "model_id": model_id,
        "name": model_id,
        "provider": "p",
        "parameters": "1B",
        "license": "Apache-2.0",
        "context_tokens": 1000,
        "max_output_tokens": 100,
        "weights_published": True,
        "weights_url": "https://example.org",
        "sources": [],
    }


def shortlist(*ids: str) -> dict:
    return {
        "version": "v1",
        "region": "us-east-1",
        "checked_on": "2099-01-01",
        "price_file": PRICE_FILE,
        "candidates": [candidate(i) for i in ids],
    }


def test_shortlist_needs_two_or_three_distinct_candidates() -> None:
    with pytest.raises(ValueError):
        Shortlist.model_validate(shortlist(GPT))
    with pytest.raises(ValueError):
        Shortlist.model_validate(shortlist(GPT, GPT))
    with pytest.raises(ValueError):
        Shortlist.model_validate(shortlist("a", "b", "c", "d"))
    bad = shortlist(GPT, QWEN)
    bad["candidates"][0]["weights_url"] = None
    with pytest.raises(ValueError):
        Shortlist.model_validate(bad)


def test_shortlist_candidate_must_be_priced(tmp_path: Path) -> None:
    runs = runs_manifest_dir(tmp_path)
    runs.mkdir(parents=True)
    (runs / SHORTLIST_FILE).write_text(json.dumps(shortlist(GPT, "unpriced.model-v1:0")))
    committed = runs_manifest_dir(REPO_ROOT / "data") / PRICE_FILE
    (runs / PRICE_FILE).write_text(committed.read_text())
    with pytest.raises(ShortlistError, match="unpriced"):
        load_shortlist(runs / SHORTLIST_FILE).check_priced(load_prices(runs / PRICE_FILE))


def test_committed_shortlist_and_prices_agree() -> None:
    """FR-6: the committed shortlist is approved and every candidate is priced."""
    runs = runs_manifest_dir(REPO_ROOT / "data")
    sl = load_shortlist(runs / SHORTLIST_FILE)
    prices = load_prices(runs / sl.price_file)
    sl.check_priced(prices)
    assert sl.approved_by and sl.approved_on
    assert all(c.weights_published for c in sl.candidates)
    assert all(prices.price(i).checked_on for i in sl.model_ids)
