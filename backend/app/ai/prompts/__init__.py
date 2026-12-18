"""Versioned prompt templates stored as files: `<name>@<version>.md` in this folder.

Changing a prompt means adding a new version file (e.g. `intent_classify@v2.md`), not editing
the old one, so logs and evaluation results stay tied to the exact text that produced them.
Templates use `{placeholder}` fields filled by `render()`. User text is never put into a
template; it is sent separately inside <user_input> tags (guardrails).
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

PROMPT_DIR = Path(__file__).resolve().parent
_FILE = re.compile(r"^(?P<name>[a-z0-9_]+)@(?P<version>v\d+)\.md$")


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    text: str

    @property
    def ref(self) -> str:
        return f"{self.name}@{self.version}"

    def render(self, **values: object) -> str:
        try:
            return self.text.format(**values)
        except KeyError as exc:
            raise ValueError(f"prompt {self.ref} needs value {exc}") from exc


class PromptNotFoundError(LookupError):
    pass


def _version_number(version: str) -> int:
    return int(version[1:])


@lru_cache
def available() -> dict[str, list[str]]:
    """{name: [versions, oldest first]}"""
    found: dict[str, list[str]] = {}
    for path in PROMPT_DIR.glob("*.md"):
        match = _FILE.match(path.name)
        if match:
            found.setdefault(match["name"], []).append(match["version"])
    return {name: sorted(vs, key=_version_number) for name, vs in found.items()}


@lru_cache
def load_prompt(name: str, version: str | None = None) -> Prompt:
    """Load a prompt by name. Without a version, the newest one is used."""
    versions = available().get(name)
    if not versions:
        raise PromptNotFoundError(name)
    version = version or versions[-1]
    if version not in versions:
        raise PromptNotFoundError(f"{name}@{version}")
    text = (PROMPT_DIR / f"{name}@{version}.md").read_text(encoding="utf-8").strip()
    return Prompt(name=name, version=version, text=text)
