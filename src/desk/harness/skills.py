"""Filesystem-backed skills. Only descriptions belong in model context."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    path: Path


def discover_skills(root: Path) -> list[Skill]:
    found = []
    for skill_file in sorted(root.glob("*/SKILL.md")):
        text = skill_file.read_text(encoding="utf-8")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        description = lines[0].lstrip("# ") if lines else skill_file.parent.name
        found.append(Skill(skill_file.parent.name, description, skill_file.parent))
    return found


def load_skill(skill: Skill) -> str:
    return (skill.path / "SKILL.md").read_text(encoding="utf-8")
