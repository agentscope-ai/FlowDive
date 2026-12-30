"""Versioned delegate inputs and host-managed text deliverables."""

import shutil
from pathlib import Path


def revise(previous: Path, revision: int, instruction: str) -> Path:
    directory = previous.parent / f"v{revision}"
    directory.mkdir()
    if (previous / "materials").is_dir():
        shutil.copytree(previous / "materials", directory / "materials", symlinks=True)
    history = (previous / "history.md").read_text(encoding="utf-8")
    (directory / "history.md").write_text(
        f"{history}\n\n### User · v{revision}\n{instruction}\n", encoding="utf-8"
    )
    return directory


def deliver(directory: Path, attempt: int, text: str) -> str:
    """A short brief goes back to the foreground. The long document stays on disk."""
    brief, _, artifact = text.partition("\n---\n")
    if len(brief) > 4096 or len(artifact) > 256_000 or not brief.strip():
        raise ValueError("Invalid background deliverable size")
    out = directory / f"attempt-{attempt}" / "out"
    out.mkdir(parents=True, exist_ok=False)
    if artifact.strip():
        (out / "artifact.md").write_text(artifact.strip(), encoding="utf-8")
        brief = f"{brief.strip()}\n\n[artifact.md](artifact.md)"
    (out / "result.md").write_text(brief, encoding="utf-8")
    return brief
