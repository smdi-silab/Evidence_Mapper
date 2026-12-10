"""Spec 007 T2: the Bedrock Converse adapter (FR-1), against botocore's Stubber. No AWS call:
the Stubber intercepts every request and checks its shape against the service model."""

from collections.abc import Iterator
from typing import Any

import boto3
import pytest
from botocore.stub import Stubber
from pydantic import BaseModel

from evidence_mapper.models.bedrock import (
    BedrockAdapter,
    base_model_id,
    build_converse_args,
    final_text,
    takes_reasoning_effort,
)
from evidence_mapper.models.client import (
    DataBlock,
    ModelCallError,
    ModelClient,
    ModelRequest,
    Turn,
)

GPT_OSS = "openai.gpt-oss-20b-1:0"
QWEN = "qwen.qwen3-32b-v1:0"


class Answer(BaseModel):
    label: str


def request(model_id: str = GPT_OSS, **overrides: Any) -> ModelRequest:
    fields: dict[str, Any] = {
        "model_id": model_id,
        "prompt_id": "test@v1",
        "system_prompt": "You label things.",
        "instructions": "Label the comment.",
        "data_blocks": [DataBlock(block_id="c1", text="Some comment.")],
        "max_output_tokens": 512,
        "seed": 7,
        "reasoning_effort": "low",
    }
    fields.update(overrides)
    return ModelRequest.model_validate(fields)


def response(text: str = '{"label": "ok"}', stop: str = "end_turn", **extra: Any) -> dict:
    content: list[dict[str, Any]] = extra.pop("content", None) or [{"text": text}]
    return {
        "output": {"message": {"role": "assistant", "content": content}},
        "stopReason": stop,
        "usage": {"inputTokens": 120, "outputTokens": 30, "totalTokens": 150},
        "metrics": {"latencyMs": 42},
    }


@pytest.fixture
def stubbed(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[BedrockAdapter, Stubber]]:
    monkeypatch.delenv("AWS_PROFILE", raising=False)
    runtime = boto3.Session().client(
        "bedrock-runtime",
        region_name="us-east-1",
        aws_access_key_id="testing",
        aws_secret_access_key="testing",
    )
    with Stubber(runtime) as stubber:
        yield BedrockAdapter(runtime=runtime), stubber
        stubber.assert_no_pending_responses()


def test_request_shape_gpt_oss_has_reasoning_effort_and_no_tools(
    stubbed: tuple[BedrockAdapter, Stubber],
) -> None:
    adapter, stubber = stubbed
    req = request()
    turns = [Turn("user", "hello")]
    stubber.add_response(
        "converse",
        response(),
        {
            "modelId": GPT_OSS,
            "messages": [{"role": "user", "content": [{"text": "hello"}]}],
            "system": [{"text": "You label things."}],
            "inferenceConfig": {"maxTokens": 512, "temperature": 0.0},
            "additionalModelRequestFields": {"reasoning_effort": "low"},
        },
    )
    raw = adapter.invoke(req, turns)
    assert raw.text == '{"label": "ok"}'
    assert (raw.input_tokens, raw.output_tokens, raw.stop_reason) == (120, 30, "end_turn")


def test_request_shape_qwen_has_no_reasoning_field() -> None:
    args = build_converse_args(request(QWEN), [Turn("user", "x")])
    assert "additionalModelRequestFields" not in args
    assert "toolConfig" not in args


def test_cross_region_prefix_still_gets_reasoning_effort() -> None:
    assert base_model_id("us.openai.gpt-oss-120b-1:0") == "openai.gpt-oss-120b-1:0"
    assert takes_reasoning_effort("us.openai.gpt-oss-120b-1:0")
    assert not takes_reasoning_effort(QWEN)


def test_final_text_drops_reasoning_blocks_and_inline_reasoning() -> None:
    message = {
        "content": [
            {"reasoningContent": {"reasoningText": {"text": "thinking..."}}},
            {"text": "<reasoning>more thinking</reasoning>\n"},
            {"text": '{"label": "ok"}'},
        ]
    }
    assert final_text(message) == '{"label": "ok"}'


def test_seed_is_unsupported_and_recorded(stubbed: tuple[BedrockAdapter, Stubber]) -> None:
    adapter, stubber = stubbed
    stubber.add_response("converse", response())
    result = ModelClient(adapter).call(request(), Answer)
    assert result.output == Answer(label="ok")
    assert result.record.parameters["seed"] == "unsupported"
    assert result.record.parameters["reasoning_effort"] == "low"
    assert result.record.adapter == "bedrock"
    assert (result.record.input_tokens, result.record.output_tokens) == (120, 30)


def test_retry_sends_the_conversation_back(stubbed: tuple[BedrockAdapter, Stubber]) -> None:
    adapter, stubber = stubbed
    stubber.add_response("converse", response("not json"))
    stubber.add_response("converse", response())
    result = ModelClient(adapter).call(request(), Answer)
    assert result.record.retries == 1
    assert result.record.input_tokens == 240


def test_max_tokens_is_recorded_as_truncated(stubbed: tuple[BedrockAdapter, Stubber]) -> None:
    adapter, stubber = stubbed
    for _ in range(3):
        stubber.add_response("converse", response('{"lab', stop="max_tokens"))
    result = ModelClient(adapter).call(request(), Answer)
    assert result.output is None
    assert result.record.error == "truncated"
    assert result.record.attempts == 3


def test_content_filtered_is_refused_without_retry(
    stubbed: tuple[BedrockAdapter, Stubber],
) -> None:
    adapter, stubber = stubbed
    stubber.add_response("converse", response("", stop="content_filtered"))
    result = ModelClient(adapter).call(request(), Answer)
    assert result.record.error == "refused"
    assert result.record.attempts == 1


@pytest.mark.parametrize(
    ("code", "error_class"),
    [
        ("ThrottlingException", "throttled"),
        ("AccessDeniedException", "transport"),
        ("ValidationException", "transport"),
    ],
)
def test_client_errors_map_to_error_classes(
    stubbed: tuple[BedrockAdapter, Stubber], code: str, error_class: str
) -> None:
    adapter, stubber = stubbed
    stubber.add_client_error("converse", service_error_code=code, service_message="SECRET-ECHO")
    with pytest.raises(ModelCallError) as info:
        adapter.invoke(request(), [Turn("user", "x")])
    assert info.value.error_class == error_class
    assert "SECRET-ECHO" not in str(info.value)


def test_client_error_is_recorded_and_run_continues(
    stubbed: tuple[BedrockAdapter, Stubber],
) -> None:
    adapter, stubber = stubbed
    stubber.add_client_error("converse", service_error_code="ModelErrorException")
    result = ModelClient(adapter).call(request(), Answer)
    assert result.output is None
    assert result.record.error == "transport"
