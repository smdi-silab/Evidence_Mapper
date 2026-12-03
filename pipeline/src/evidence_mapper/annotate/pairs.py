"""Pass 3 pairs (spec 006, FR-7) and pass 3 import. Implemented in T8."""

from pathlib import Path
from typing import Any

from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.tasks import TaskManifest


def import_pass3(
    data_dir: Path, export: Path, manifest: TaskManifest, annotator: str
) -> tuple[dict[str, str], dict[str, int], list[dict[str, Any]]]:
    raise AnnotateError("Pass 3 import isn't implemented yet (spec 006 T8)")
