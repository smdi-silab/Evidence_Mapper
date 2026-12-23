"""`evidence-mapper g1r ...`: G1r, the lead's review of the model's memoryless U2 extractions
(change `g1r-qwen-review`, design Decision 1).

No command calls a model. Terminal output holds IDs, counts and hashes only (SP-01).
"""

from __future__ import annotations

import typer

g1r_app = typer.Typer(
    help="G1r, the lead's review of Qwen3 32B's extractions: freeze, review and score "
    "(g1r-qwen-review).",
    no_args_is_help=True,
)
