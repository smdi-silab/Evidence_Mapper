"""`evidence-mapper models …` (spec 007). Model access, shortlist and output schemas.

Terminal output holds IDs, counts, prices, costs and paths only (SP-01; ADR 0022 item 9).
"""

from __future__ import annotations

import typer

from evidence_mapper.models import output_schemas

models_app = typer.Typer(
    help="Model output schemas, shortlist, access checks and smoke test (spec 007).",
    no_args_is_help=True,
)


@models_app.command("schemas")
def schemas_command() -> None:
    """Export the model output JSON Schemas to pipeline/schemas/ (ADR 0009)."""
    for path in output_schemas.export_schemas():
        typer.echo(f"wrote {path.relative_to(output_schemas.REPO_ROOT)}")
