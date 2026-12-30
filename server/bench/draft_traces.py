"""Record only synthetic ASR events for paired candidate-action replays."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from time import perf_counter as clock

from dotenv import dotenv_values

from bench.overlap import ms
from bench.speech_probe import Voice, fixture, listen


async def collect(wav, gap, rep):
    events = []
    voice = Voice()
    start = clock()

    def event(kind, text):
        events.append(dict(kind=kind, ms=ms(clock(), start), text=text))

    await listen(fixture(wav, gap), voice, event)
    for onset, end in zip(voice.starts, voice.ends, strict=True):
        events.extend(
            [
                dict(kind="onset", ms=ms(onset, start)),
                dict(kind="end", ms=ms(end, start)),
            ]
        )
    events.sort(key=lambda e: e["ms"])
    return dict(gap=gap, rep=rep, events=events)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wav", required=True, type=Path)
    parser.add_argument("--env-file", type=Path)
    args = parser.parse_args()
    if args.env_file:
        os.environ["DASHSCOPE_API_KEY"] = dotenv_values(
            args.env_file, interpolate=False
        )["DASHSCOPE_API_KEY"]
    for rep in range(3):
        for gap in (0, 200, 500, 700):
            row = await collect(args.wav, gap, rep)
            print(json.dumps(row, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
