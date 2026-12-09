"""Stage call planners for the FR-4 estimate (spec 007). Each returns the calls a run would
make, with token estimates, without calling anything.

Output token expectations are **assumptions**, printed with every estimate. E1's comes from
the T15 smoke runs (plan 007 amendment 4): the mean output per call, retries included, was
2,798 tokens on a 1,364-character chunk (4 calls), about 2.05 tokens per chunk character. Part
of each output is fixed overhead, so scaling it linearly overestimates longer chunks.
"""

from __future__ import annotations

import math

from evidence_mapper.annotate.tasks import BuiltTask
from evidence_mapper.extraction.chunk import chunk_task
from evidence_mapper.models.client import DataBlock, render_user_message
from evidence_mapper.models.cost import PlannedCall, tokens_for
from evidence_mapper.models.prompts import Prompt

# E1 output per call: tokens per character of chunk text, capped at the stage's cap (R8a).
E1_OUTPUT_TOKENS_PER_CHAR = 2.05


def e1_assumptions() -> dict[str, str]:
    return {
        "e1_output_tokens": f"{E1_OUTPUT_TOKENS_PER_CHAR} x chunk chars (T15 smoke mean, "
        "retries included), capped at max output tokens",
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
                math.ceil(E1_OUTPUT_TOKENS_PER_CHAR * len(text)),
            )
            calls.append(
                PlannedCall(
                    stage="e1",
                    input_tokens=tokens_for(len(prompt.system) + len(user)),
                    output_tokens=out,
                )
            )
    return calls
