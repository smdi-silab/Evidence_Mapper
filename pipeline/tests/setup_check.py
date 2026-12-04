"""The Label Studio setup check (spec 006, T1b): files generated from the test fixture.

`docs/annotation-setup/` holds a pass 1 config made from the fixture issue list, the fixture's
main task (made-up text, a page boundary and a non-BMP character) and the steps to label it.
A test keeps the committed files equal to what this module generates. To refresh them:

    uv --directory pipeline run python tests/setup_check.py
"""

import json
import tempfile
from pathlib import Path

from fake_annotation import build_ann_env

from evidence_mapper.annotate import config as config_mod
from evidence_mapper.annotate import tasks as tasks_mod
from evidence_mapper.annotate.inputs import load_issue_list, rubric_info
from evidence_mapper.config import REPO_ROOT
from evidence_mapper.split.lookup import SplitIndex
from evidence_mapper.split.manifest import split_path
from evidence_mapper.split.text import load_freeze, splits_dir

CHECK_DIR = REPO_ROOT / "docs" / "annotation-setup"
SET_NAME = "setupcheck"

STEPS = """# Setup check: what to label (spec 006, T1b)

Made-up text only. Start Label Studio with
`docs/annotation-setup/start-label-studio.sh setupcheck` (see `docs/annotation-setup.md` §2),
create a project with `check-pass1.xml`, import `check-task.json`, then:

1. **CLAIM** over `The proposed oxygen criteria are too strict 🐟 for small utilities.`
   (it contains a character outside the Basic Multilingual Plane). Fill in: statement (any
   text), primary issue `ISS-CRIT`, evidence status `EVIDENCE_INCLUDED`, scope `population`
   value `small utilities` with status `explicit`, every other scope status `unknown`.
2. **RECOMMENDATION** over `EPA should extend the compliance schedule by ten years`. Fill in:
   statement, primary issue `ISS-COST`, secondary issue `UNMAPPED`, evidence status
   `NO_EVIDENCE_IDENTIFIED`, action `extend` (`explicit`), target `compliance schedule`
   (`explicit`), actor `EPA` (`explicit`), every scope status `unknown`, tick `uncertain`,
   and a note.
3. **CUE** over `because`. Draw `justified_by` from the recommendation to the claim, and `cue`
   from the cue to the claim.
4. **EVIDENCE** across the page boundary: select from `covers only one summer season.` (end of
   attachment 1, page 1) through `Page three says` (start of page 3), crossing the header.
   Set source type `attachment_content`, `included`, link basis `inferred`. Draw
   `evidence_for` from the evidence to the claim.
5. **SCOPE_SPAN** over `spawning reach` with a `scope:geography` relation to the claim.
6. **RESTATEMENT** over `Its last page about costs.` with a `restates` relation to the
   recommendation.
7. Submit. Reopen the task, wait 30 seconds, add a short evidence note to the EVIDENCE region
   (Label Studio keeps **Update** disabled until something changes), and **Update**.
8. Export **JSON** and hand the file over, with what you saw: any request to a host other than
   127.0.0.1; whether each field block appeared only for the right region; the `lead_time`
   in the export.
"""


def generate() -> dict[str, str]:
    with tempfile.TemporaryDirectory() as tmp:
        env = build_ann_env(Path(tmp))
        index = SplitIndex.load(split_path(splits_dir(env.data_dir), env.split_id))
        freeze = load_freeze(env.data_dir, env.freeze_id)
        issues = load_issue_list(env.issues_path)
        rubric = rubric_info()
        _, built = tasks_mod.build_tasks(
            freeze,
            index,
            [env.main],
            set_id=f"{env.freeze_id}.{SET_NAME}",
            rubric=rubric,
            issues=issues,
        )
    task = [{"data": {"comment_id": b.record.comment_id, "text": b.text}} for b in built]
    return {
        "check-pass1.xml": config_mod.pass1_config(issues, rubric.version),
        "check-task.json": json.dumps(task, ensure_ascii=False, indent=1) + "\n",
        "check-steps.md": STEPS,
    }


def main() -> None:
    CHECK_DIR.mkdir(parents=True, exist_ok=True)
    for name, content in generate().items():
        (CHECK_DIR / name).write_text(content, encoding="utf-8")
        print(f"Wrote {CHECK_DIR / name}")


if __name__ == "__main__":
    main()
