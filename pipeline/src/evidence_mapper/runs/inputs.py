"""A run's dev inputs: task texts rebuilt from the freeze (spec 007 FR-8; spec 006 FR-1).

Task texts are rebuilt with spec 006's `build_task`, so E1 sees the same text and offsets the
annotators saw. A comment that a named set holds must rebuild to the hash in that set's
committed task manifest, or the run refuses. Comments must already have passed the dev guard.
"""

from __future__ import annotations

from pathlib import Path

from evidence_mapper.annotate.inputs import AnnotateError
from evidence_mapper.annotate.tasks import BuiltTask, _built, load_task_manifest
from evidence_mapper.runs.guard import DevSelection
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.text import Freeze


def dev_tasks(
    data_dir: Path, freeze: Freeze, index: SplitIndex, selection: DevSelection
) -> list[BuiltTask]:
    """Task texts for the selection's comments, in its order, checked against set hashes."""
    if index.manifest.freeze_id != freeze.freeze_id:
        raise AnnotateError(f"Split {index.split_id} is not over freeze {freeze.freeze_id}")
    expected: dict[str, str] = {}
    for sid in selection.set_ids:
        for t in load_task_manifest(data_dir, sid).tasks:
            expected[t.comment_id] = t.text_sha256
    built = _built(freeze, index, list(selection.comment_ids))
    for task in built:
        want = expected.get(task.record.comment_id)
        if want is not None and want != task.record.text_sha256:
            raise AnnotateError(
                f"{task.record.comment_id}: rebuilt task text doesn't match its set manifest"
            )
    return built
