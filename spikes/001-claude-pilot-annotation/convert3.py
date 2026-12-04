"""Turn a Claude annotator's pass 3 answers into a Label Studio 1.23.2-shaped export.

Usage: python convert3.py <pass3-task-file> <answers-file> <export-file>
"""

import json
import sys
from pathlib import Path

CHOICES = ["label", "subtype", "dimension", "indeterminate_reason"]


def main() -> None:
    task_file, answers_file, export_file = map(Path, sys.argv[1:4])
    tasks = json.loads(task_file.read_text(encoding="utf-8"))
    answers = {a["pair_id"]: a for a in json.loads(answers_file.read_text(encoding="utf-8"))}
    missing = [t["data"]["pair_id"] for t in tasks if t["data"]["pair_id"] not in answers]
    if missing:
        sys.exit(f"No answer for {len(missing)} pairs: {', '.join(missing)}")
    export = []
    for i, task in enumerate(tasks, start=1):
        ans = answers[task["data"]["pair_id"]]
        result = []
        for name in CHOICES:
            if ans.get(name):
                result.append({"id": f"p{i}{name}", "from_name": name, "to_name": "a",
                               "type": "choices", "value": {"choices": [ans[name]]}})
        if ans.get("uncertain"):
            result.append({"id": f"p{i}u", "from_name": "uncertain", "to_name": "a",
                           "type": "choices", "value": {"choices": ["uncertain"]}})
        if ans.get("notes"):
            result.append({"id": f"p{i}n", "from_name": "notes", "to_name": "a",
                           "type": "textarea", "value": {"text": [ans["notes"]]}})
        export.append({"id": i, "data": task["data"], "annotations": [{
            "id": i, "result": result, "was_cancelled": False, "lead_time": None,
            "created_at": "2026-12-04T00:00:00Z", "updated_at": "2026-12-04T00:00:00Z"}]})
    export_file.parent.mkdir(parents=True, exist_ok=True)
    export_file.write_text(json.dumps(export, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Wrote {export_file}: {len(export)} tasks")


if __name__ == "__main__":
    main()
