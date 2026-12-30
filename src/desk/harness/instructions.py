"""Project and skill instruction loading for the harness."""

from pathlib import Path


def load_project_instructions(path: Path = Path("AGENTS.md")) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")
