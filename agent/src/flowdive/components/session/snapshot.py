"""Export only committed, visible events. Workers never receive the live journal."""

import shutil
from pathlib import Path

from ...schema import Event


def snapshot(directory: Path, images: Path, events: list[Event]) -> None:
    directory.mkdir(parents=True, exist_ok=False)
    materials = directory / "materials"
    materials.mkdir()
    parts = ["# FlowDive"]
    for event in events:
        parts.append(f"### T{event.seq:04} · {event.label}")
        if event.image:
            source = images / f"{event.image}.jpg"
            if source.is_file():
                shutil.copyfile(source, materials / source.name)
                parts.append(f"![Screen](materials/{source.name})")
            else:
                parts.append("[Screenshot unavailable]")
        parts.append(event.detail)
    (directory / "history.md").write_text("\n\n".join(parts) + "\n", encoding="utf-8")
