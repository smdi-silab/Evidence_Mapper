"""A scripted model adapter for tests (spec 007). It never touches the network.

Give it a list of responses (strings, `RawResponse`s or `ModelCallError`s, used in order) or a
function of the request and conversation. It counts calls so tests can assert that a refused
run made none (AC-1, AC-4).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from evidence_mapper.models.client import ModelCallError, ModelRequest, RawResponse, Turn

Scripted = str | RawResponse | ModelCallError
Responder = Callable[[ModelRequest, list[Turn]], Scripted]


def estimate_tokens(text: str) -> int:
    """A rough count (4 characters a token) so fake runs produce plausible token figures."""
    return max(1, len(text) // 4)


@dataclass
class FakeAdapter:
    responses: list[Scripted] | Responder
    name: str = "fake"
    seed_supported: bool = True
    calls: list[tuple[ModelRequest, list[Turn]]] = field(default_factory=list)

    def supports_seed(self, model_id: str) -> bool:
        return self.seed_supported

    def invoke(self, request: ModelRequest, turns: list[Turn]) -> RawResponse:
        self.calls.append((request, list(turns)))
        if callable(self.responses):
            item = self.responses(request, turns)
        else:
            if not self.responses:
                raise AssertionError("FakeAdapter ran out of scripted responses")
            item = self.responses.pop(0)
        if isinstance(item, ModelCallError):
            raise item
        if isinstance(item, RawResponse):
            return item
        prompt_text = request.system_prompt + "".join(t.text for t in turns)
        return RawResponse(
            text=item,
            input_tokens=estimate_tokens(prompt_text),
            output_tokens=estimate_tokens(item),
        )

    @property
    def call_count(self) -> int:
        return len(self.calls)
