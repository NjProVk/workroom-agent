"""Skill data model."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Skill:
    """A Cursor-compatible agent skill loaded from SKILL.md."""

    name: str
    description: str
    body: str
    path: Path
    source: str  # "project" | "user" | "extra" | "bundled"
    disable_model_invocation: bool = False
    when_to_use: str = ""

    @property
    def skill_md(self) -> Path:
        return self.path / "SKILL.md"
