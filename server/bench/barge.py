"""Test interruption of an in-memory PCM queue. No speaker or microphone access."""

import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter as clock

from bench.overlap import ms
from bench.speech_probe import Voice, fixture, listen, tts


class Buffer:
    def __init__(self):
        self.start = clock()
        self.first = None
        self.until = self.start
        self.started = asyncio.Event()
        self.stop = None
        self.packets = 0
        self.rejected = 0
        self.remaining = None

    def append(self, n):
        if self.stop is not None:
            self.rejected += 1
            return False
        current = clock()
        if self.first is None:
            self.first = current
            self.started.set()
        self.until = max(self.until, current) + n / 32000
        self.packets += 1
        return True

    def cut(self, current):
        if self.stop is None:
            self.remaining = max(0, ms(self.until, current))
            self.until = self.stop = current


async def trial(path, index):
    voice = Voice()
    queue = Buffer()
    count = 0

    async def synthesize():
        nonlocal count
        for blue in [True, False]:
            if queue.stop is not None:
                return
            count += 1
            await tts(blue, queue.append)

    def event(kind, text):
        if kind == "start":
            queue.cut(clock())

    async with asyncio.timeout(24), asyncio.TaskGroup() as group:
        group.create_task(synthesize())
        await queue.started.wait()
        await listen(fixture(path, 0), voice, event)
    if (
        queue.stop is None
        or queue.first is None
        or not voice.starts
        or queue.until != queue.stop
    ):
        raise ValueError("No observed interruption")
    return dict(
        trial=index,
        first_pcm_ms=ms(queue.first, queue.start),
        voice_to_cut_ms=ms(queue.stop, voice.starts[0]),
        queued_ms=queue.remaining,
        sentences_started=count,
        packets=queue.packets,
        rejected=queue.rejected,
    )


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wav", type=Path)
    args = parser.parse_args()
    for i in range(4):
        print(json.dumps(await trial(args.wav, i)), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
