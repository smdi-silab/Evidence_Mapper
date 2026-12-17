"""Registry and JSON Schema export of the model output schemas (spec 007 FR-2; ADR 0009).

The Pydantic models are the source of truth. Their JSON Schemas are exported to
`pipeline/schemas/<name>.v<n>.json` (committed), so prompts and reviewers can read them; a
test fails if an export is stale. Bump a schema's version when its JSON Schema changes.
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

from evidence_mapper.canonicalization.schemas import EquivalenceJudgment, WholeListGroups
from evidence_mapper.classification.schemas import PairLabelOutput
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.evaluation.g0.schemas import G0LabelsOutput, G0U2Output
from evidence_mapper.extraction.schemas import E1Output

SCHEMAS_DIR = REPO_ROOT / "pipeline" / "schemas"

# name -> (version, model)
OUTPUT_SCHEMAS: dict[str, tuple[str, type[BaseModel]]] = {
    "e1_output": ("v1", E1Output),
    "equivalence_judgment": ("v1", EquivalenceJudgment),
    "whole_list_groups": ("v1", WholeListGroups),
    "pair_label_output": ("v1", PairLabelOutput),
    "g0_u2_output": ("v1", G0U2Output),  # g0-unit, U2 validity runs
    "g0_labels_output": ("v1", G0LabelsOutput),  # g0-unit, U3 and U4 validity runs
}


def schema_json(model: type[BaseModel]) -> str:
    return json.dumps(model.model_json_schema(), indent=2, sort_keys=True) + "\n"


def schema_path(name: str, directory: Path = SCHEMAS_DIR) -> Path:
    version, _ = OUTPUT_SCHEMAS[name]
    return directory / f"{name}.{version}.json"


def export_schemas(directory: Path = SCHEMAS_DIR) -> list[Path]:
    """Write every output schema's JSON Schema; return the paths written."""
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, (_, model) in OUTPUT_SCHEMAS.items():
        path = schema_path(name, directory)
        path.write_text(schema_json(model), encoding="utf-8")
        written.append(path)
    return written
