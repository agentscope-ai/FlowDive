"""Retry just the first vision request of a native quote trial. No action dispatch."""

import argparse
import asyncio
import json
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from flowdive import FlowDive
from flowdive.components.foreground.commands import CommandError, parse_output
from flowdive.schema import configured_model


async def probe(folder, count):
    if not folder.name.startswith("native.") or not (folder / "run.log").exists():
        raise ValueError("Select a native quote trial, never a personal session")
    (source,) = (folder / "home/sessions").glob("*/events.jsonl")
    with TemporaryDirectory() as root:
        shutil.copytree(source.parent, Path(root) / "sessions" / source.parent.name)
        async with FlowDive(workspace={"root": root}) as app:
            desktop = await app.component("foreground")
            session = desktop.session.open(source.parent.name)
            messages = session.messages(desktop.prompt, session.events[:1])
            for _ in range(count):
                raw, tokens = await desktop.inference.generate(configured_model(), messages)
                try:
                    outcome = parse_output(raw, 1000, 660)[1].verb
                except CommandError as exc:
                    outcome = exc.reason
                print(
                    json.dumps(
                        {
                            "outcome": outcome,
                            "tokens": tokens,
                            "chars": len(raw),
                            "nonempty_lines": sum(
                                bool(v.strip()) for v in raw.splitlines()
                            ),
                            "verbs": re.findall(
                                r"^(delegate|click|type|wait|done|say|ask|key|open)\b",
                                raw,
                                re.MULTILINE,
                            ),
                        }
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--count", type=int, choices=range(1, 6), default=1)
    args = parser.parse_args()
    asyncio.run(probe(args.directory, args.count))
