"""Prompt files (spec 007 FR-1, R2; SP-02).

A prompt lives at `pipeline/prompts/<name>/v<n>.md`, committed before its first scored run,
and holds no comment text. Its ID is `<name>@v<n>`. The file has two sections, each starting
with a line of its own:

    # System
    ...
    # Instructions
    ...

Comment text never goes in the file: the client appends it in delimited data blocks after the
instructions. The prompt's SHA-256 is the file's.
"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from evidence_mapper.config import REPO_ROOT
from evidence_mapper.split.text import sha256_file

PROMPTS_DIR = REPO_ROOT / "pipeline" / "prompts"

_ID = re.compile(r"^(?P<name>[a-z0-9][a-z0-9-]*)@v(?P<version>[1-9][0-9]*)$")
_SECTION = re.compile(r"^# (System|Instructions)\s*$", re.MULTILINE)


class PromptError(Exception):
    pass


class Prompt(BaseModel):
    model_config = ConfigDict(frozen=True)

    prompt_id: str
    name: str
    version: int
    path: Path
    sha256: str
    system: str
    instructions: str

    @property
    def chars(self) -> int:
        return len(self.system) + len(self.instructions)


def prompt_path(prompt_id: str, prompts_dir: Path | None = None) -> Path:
    prompts_dir = prompts_dir or PROMPTS_DIR
    m = _ID.match(prompt_id)
    if not m:
        raise PromptError(f"Prompt ID {prompt_id!r} must look like e1@v1")
    return prompts_dir / m["name"] / f"v{m['version']}.md"


def load_prompt(prompt_id: str, prompts_dir: Path | None = None) -> Prompt:
    path = prompt_path(prompt_id, prompts_dir)
    if not path.is_file():
        raise PromptError(f"No prompt file at {path}")
    text = path.read_text(encoding="utf-8")
    parts = _SECTION.split(text)
    # ['', 'System', body, 'Instructions', body]
    if len(parts) != 5 or parts[1] != "System" or parts[3] != "Instructions" or parts[0].strip():
        raise PromptError(f"{path} must have a '# System' then an '# Instructions' section")
    m = _ID.match(prompt_id)
    assert m
    return Prompt(
        prompt_id=prompt_id,
        name=m["name"],
        version=int(m["version"]),
        path=path,
        sha256=sha256_file(path),
        system=parts[2].strip(),
        instructions=parts[4].strip(),
    )
