"""Stage call planners for the FR-4 estimate (spec 007). Each returns the calls a run would
make, with token estimates, without calling anything.

Output token expectations are **assumptions** until the smoke test measures them (T15, R8);
they are printed with every estimate.
"""

from __future__ import annotations

from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.extraction.chunk import chunk_task
from evidence_mapper.models.client import DataBlock, render_user_message
from evidence_mapper.models.cost import PlannedCall, tokens_for
from evidence_mapper.models.prompts import Prompt

# E1 output per call: this share of the chunk's tokens, plus a reasoning allowance, capped at
# the max output tokens. Assumptions, replaced from the smoke test's measured lengths.
E1_OUTPUT_RATIO = 0.6
E1_REASONING_TOKENS = 600


def e1_assumptions() -> dict[str, str]:
    return {
        "e1_output_tokens": f"{E1_OUTPUT_RATIO} x chunk tokens + {E1_REASONING_TOKENS}, "
        "capped at max output tokens",
        "retries": "not included (reserve)",
    }


def plan_e1(tasks: list[BuiltTask], prompt: Prompt, max_output_tokens: int) -> list[PlannedCall]:
    calls = []
    for task in tasks:
        for chunk in chunk_task(task):
            text = task.text[chunk.task_start : chunk.task_end]
            user = render_user_message(
                prompt.instructions, [DataBlock(block_id=chunk.chunk_id, text=text)]
            )
            out = min(
                max_output_tokens,
                int(E1_OUTPUT_RATIO * tokens_for(len(text))) + E1_REASONING_TOKENS,
            )
            calls.append(
                PlannedCall(
                    stage="e1",
                    input_tokens=tokens_for(len(prompt.system) + len(user)),
                    output_tokens=out,
                )
            )
    return calls
