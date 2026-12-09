"""Bedrock Converse adapter (spec 007 FR-1; ADR 0003, ADR 0005).

Converse is Bedrock's common request format for chat models: one call shape for every model,
with token counts in each response. On-demand inference bills per token, with nothing to
provision or turn off.

Everything Bedrock-specific stays in this module (D-01): stage code sees only `ModelRequest`,
`RawResponse` and `ModelCallError`.

- Temperature and max output tokens go in `inferenceConfig`.
- Converse has no seed parameter, so `supports_seed` is False and the record says
  `seed: unsupported`.
- Reasoning effort (gpt-oss: `low`) goes in `additionalModelRequestFields` for models that
  take it. Reasoning tokens are billed as output and are already in `usage.outputTokens`.
- Only the final message's text blocks are returned. `reasoningContent` blocks, and a leading
  `<reasoning>...</reasoning>` section some models put inside the text, are dropped.
- The model is given no tools (SP-02): no `toolConfig` is ever sent.

Credentials come from the `AWS_PROFILE` profile through boto3's normal chain; nothing here
reads or stores keys (SP-04).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from evidence_mapper.models.client import (
    ErrorClass,
    ModelCallError,
    ModelRequest,
    RawResponse,
    Turn,
)

log = logging.getLogger(__name__)

# Model ID prefixes (after any cross-region prefix such as "us.") that take a reasoning effort.
REASONING_EFFORT_PREFIXES: tuple[str, ...] = ("openai.gpt-oss",)

_REASONING_TEXT = re.compile(r"^\s*<reasoning>.*?</reasoning>\s*", re.DOTALL)

# Bedrock error codes mapped to the client's error classes. Anything else is "transport".
_ERROR_CLASSES: dict[str, ErrorClass] = {
    "ThrottlingException": "throttled",
    "ServiceQuotaExceededException": "throttled",
}

# Stop reasons mapped to what the client understands. "max_tokens" is passed through so the
# client records a truncation and retries; a filtered or refused response raises.
_REFUSED_STOPS = frozenset({"guardrail_intervened", "content_filtered"})
_TRUNCATED_STOPS = frozenset({"max_tokens", "model_context_window_exceeded"})


def base_model_id(model_id: str) -> str:
    """The model ID without a cross-region inference prefix (`us.`, `eu.`, `apac.`...)."""
    head, _, rest = model_id.partition(".")
    return rest if rest and head in {"us", "eu", "apac", "us-gov", "global"} else model_id


def takes_reasoning_effort(model_id: str) -> bool:
    return base_model_id(model_id).startswith(REASONING_EFFORT_PREFIXES)


def final_text(message: dict[str, Any]) -> str:
    """The text of the final answer: text blocks only, reasoning left out."""
    texts = [block["text"] for block in message.get("content", []) if "text" in block]
    return _REASONING_TEXT.sub("", "".join(texts), count=1)


def build_converse_args(request: ModelRequest, turns: list[Turn]) -> dict[str, Any]:
    """The keyword arguments of one Converse call. No `toolConfig`, ever (SP-02)."""
    args: dict[str, Any] = {
        "modelId": request.model_id,
        "messages": [{"role": t.role, "content": [{"text": t.text}]} for t in turns],
        "inferenceConfig": {
            "maxTokens": request.max_output_tokens,
            "temperature": request.temperature,
        },
    }
    if request.system_prompt:
        args["system"] = [{"text": request.system_prompt}]
    if request.reasoning_effort is not None and takes_reasoning_effort(request.model_id):
        args["additionalModelRequestFields"] = {"reasoning_effort": request.reasoning_effort}
    return args


@dataclass
class BedrockAdapter:
    """Calls Bedrock's Converse API through a boto3 `bedrock-runtime` client."""

    runtime: Any  # a boto3 bedrock-runtime client; typed loosely to keep boto3 types out
    name: str = "bedrock"

    @classmethod
    def from_settings(cls, aws_profile: str | None, aws_region: str) -> BedrockAdapter:
        import boto3
        from botocore.config import Config

        session = boto3.Session(profile_name=aws_profile, region_name=aws_region)
        config = Config(
            retries={"max_attempts": 4, "mode": "standard"},
            read_timeout=300,
            connect_timeout=10,
        )
        return cls(runtime=session.client("bedrock-runtime", config=config))

    def supports_seed(self, model_id: str) -> bool:
        return False

    def invoke(self, request: ModelRequest, turns: list[Turn]) -> RawResponse:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            response = self.runtime.converse(**build_converse_args(request, turns))
        except ClientError as err:
            code = err.response.get("Error", {}).get("Code", "Unknown")
            error_class = _ERROR_CLASSES.get(code, "transport")
            # The code only: Bedrock's error messages can echo request content.
            log.warning("bedrock error model=%s code=%s", request.model_id, code)
            raise ModelCallError(error_class, code) from None
        except BotoCoreError as err:
            log.warning("bedrock error model=%s class=%s", request.model_id, type(err).__name__)
            raise ModelCallError("transport", type(err).__name__) from None

        stop = response.get("stopReason", "end_turn")
        if stop in _REFUSED_STOPS:
            raise ModelCallError("refused", stop)
        usage = response.get("usage", {})
        return RawResponse(
            text=final_text(response.get("output", {}).get("message", {})),
            input_tokens=int(usage.get("inputTokens", 0)),
            output_tokens=int(usage.get("outputTokens", 0)),
            stop_reason="max_tokens" if stop in _TRUNCATED_STOPS else stop,
        )


# Catalog and access (spec 007 FR-6). Read-only control-plane calls on the `bedrock` client:
# ListFoundationModels, GetFoundationModel and GetFoundationModelAvailability. None of them
# invokes a model, costs money or changes the account.

# Providers whose Bedrock text models have no published weights. `models list` leaves them out
# unless `--all` is given. Every other provider's models are only *candidates* for open
# weights: the shortlist records the license and weight URL each model was checked against.
CLOSED_WEIGHT_PROVIDERS: frozenset[str] = frozenset(
    {"Amazon", "Anthropic", "AI21 Labs", "Cohere", "Writer", "TwelveLabs", "Luma AI"}
)

# What GetFoundationModelAvailability must report for a model to be invocable on demand.
_INVOCABLE: dict[str, str] = {
    "agreementAvailability": "AVAILABLE",
    "authorizationStatus": "AUTHORIZED",
    "entitlementAvailability": "AVAILABLE",
    "regionAvailability": "AVAILABLE",
}


@dataclass(frozen=True)
class CatalogModel:
    model_id: str
    provider: str
    name: str
    lifecycle: str
    input_modalities: tuple[str, ...]


@dataclass(frozen=True)
class AccessStatus:
    model_id: str
    found: bool
    on_demand: bool
    fields: dict[str, str]

    @property
    def blockers(self) -> list[str]:
        """What stops an on-demand invocation; empty when the model can be invoked."""
        if not self.found:
            return ["not offered in this region"]
        out = [] if self.on_demand else ["no ON_DEMAND inference type"]
        out += [f"{k}={v}" for k, v in self.fields.items() if v != _INVOCABLE[k]]
        return out

    @property
    def invocable(self) -> bool:
        return not self.blockers


@dataclass
class BedrockCatalog:
    """Read-only Bedrock catalog calls through a boto3 `bedrock` (control-plane) client."""

    control: Any

    @classmethod
    def from_settings(cls, aws_profile: str | None, aws_region: str) -> BedrockCatalog:
        import boto3

        session = boto3.Session(profile_name=aws_profile, region_name=aws_region)
        return cls(control=session.client("bedrock"))

    def text_models_on_demand(self) -> list[CatalogModel]:
        response = self.control.list_foundation_models(
            byOutputModality="TEXT", byInferenceType="ON_DEMAND"
        )
        models = [
            CatalogModel(
                model_id=m["modelId"],
                provider=m.get("providerName", ""),
                name=m.get("modelName", ""),
                lifecycle=m.get("modelLifecycle", {}).get("status", ""),
                input_modalities=tuple(m.get("inputModalities", [])),
            )
            for m in response.get("modelSummaries", [])
        ]
        return sorted((m for m in models if "TEXT" in m.input_modalities), key=lambda m: m.model_id)

    def access(self, model_id: str) -> AccessStatus:
        from botocore.exceptions import ClientError

        try:
            details = self.control.get_foundation_model(modelIdentifier=model_id)
        except ClientError as err:
            if err.response.get("Error", {}).get("Code") in {
                "ResourceNotFoundException",
                "ValidationException",
            }:
                return AccessStatus(model_id, found=False, on_demand=False, fields={})
            raise
        types = details.get("modelDetails", {}).get("inferenceTypesSupported", [])
        availability = self.control.get_foundation_model_availability(modelId=model_id)
        fields = {
            "agreementAvailability": availability.get("agreementAvailability", {}).get(
                "status", "MISSING"
            ),
            "authorizationStatus": availability.get("authorizationStatus", "MISSING"),
            "entitlementAvailability": availability.get("entitlementAvailability", "MISSING"),
            "regionAvailability": availability.get("regionAvailability", "MISSING"),
        }
        return AccessStatus(model_id, found=True, on_demand="ON_DEMAND" in types, fields=fields)
