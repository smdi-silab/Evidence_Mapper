"""AC-6: raw and extracted data are gitignored; manifests are tracked."""

import shutil
import subprocess

import pytest

from evidence_mapper.config import REPO_ROOT

IGNORED = [
    "data/raw/EPA-HQ-OAR-2021-0317.v1/api/comment.json",
    "data/raw/EPA-HQ-OAR-2021-0317.v1/files/attachment.pdf",
    "data/extracted/EPA-HQ-OAR-2021-0317.v1/pages.jsonl",
    "data/annotations/holdout/labels.jsonl",
    "data/runs/run-001/claims.jsonl",
    "data/anything-new/file.txt",
    "data/cache/regulations_gov/ab/abcdef.json",
    "data/cache/attachments/results.json",
    "data/cache/attachments/EPA-HQ-OAR-2099-0001/abc.pdf",
    "data/manual_pdfs/EPA-HQ-OAR-2099-0001/attachment_1.pdf",
    "data/sources/EPA-HQ-OW-2099-0010/export.csv",
    "data/sources/EPA-HQ-OW-2099-0010/attachments/EPA-HQ-OW-2099-0010-0003_attachment_1.pdf",
    "data/raw/EPA-HQ-OW-2099-0010.v1/source/export.csv",
    "data/extracted/EPA-HQ-OW-2099-0010.v1/pages.jsonl",
    "data/work/splits/EPA-HQ-OW-2099-0010.v1/review-0.80.html",
    "data/work/splits/EPA-HQ-OW-2099-0010.v1/headings.md",
]
TRACKED = [
    "data/README.md",
    "data/manifests/freezes/EPA-HQ-OAR-2021-0317.v1.jsonl",
    "data/manifests/splits/split-v1.json",
    "data/manifests/runs/run-001.json",
    "data/manifests/shortlist/shortlist-20990101T000000Z/shortlist.jsonl",
    "data/manifests/shortlist/shortlist-20990101T000000Z/summary.md",
    "data/manifests/shortlist/shortlist-20990101T000000Z/run.json",
    "data/manifests/shortlist/shortlist-20990101T000000Z/pdf_urls.md",
    "data/manifests/shortlist/shortlist-20990101T000000Z/manual_text_layer.json",
    "data/manifests/freezes/EPA-HQ-OW-2099-0010.v1.completeness.md",
    "data/manifests/splits/EPA-HQ-OW-2099-0010.v1.sweep.md",
    "data/manifests/splits/EPA-HQ-OW-2099-0010.v1.review.json",
    "data/manifests/splits/EPA-HQ-OW-2099-0010.v1.sections.json",
    "data/manifests/splits/EPA-HQ-OW-2099-0010.v1.split1.json",
]


def _is_ignored(path: str) -> bool:
    git = shutil.which("git")
    assert git is not None
    result = subprocess.run(
        [git, "check-ignore", "--no-index", "-q", path], cwd=REPO_ROOT, check=False
    )
    assert result.returncode in (0, 1), f"git check-ignore failed for {path}"
    return result.returncode == 0


@pytest.mark.parametrize("path", IGNORED)
def test_ac6_data_paths_ignored(path: str) -> None:
    assert _is_ignored(path)


@pytest.mark.parametrize("path", TRACKED)
def test_ac6_manifest_paths_not_ignored(path: str) -> None:
    assert not _is_ignored(path)
