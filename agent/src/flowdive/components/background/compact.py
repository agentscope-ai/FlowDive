"""The foreground decides whether a candidate can replace an active history prefix."""

from pathlib import Path


def candidate(directory: Path, text: str) -> str:
    if len(text) > 16_384:
        raise ValueError("Candidate summary too long")
    path = directory / "summary.md"
    path.write_text(text, encoding="utf-8")
    return text
