"""Select the Fast context and prepare its prefix locally on the Mac."""

import asyncio
from collections.abc import Awaitable
from dataclasses import dataclass

from ...diagnostics import log
from ...schema import Event, Frame


def fast_context(events: list[Event], start: int) -> list[Event]:
    """Keep this turn's first and latest views, plus the view before the last open."""
    frames = []
    source = None
    for event in events:
        if event.seq < start:
            continue
        if event.image:
            frames.append(event.seq)
        elif frames and event.kind == "assistant" and event.text.startswith("open:"):
            source = frames[-1]

    keep = set(frames[:1] + frames[-1:])
    if source is not None:
        keep.add(source)
    if len(keep) < 3:
        keep.update(frames[-2:])
    return [event if event.seq in keep else event.without_image() for event in events]


@dataclass(frozen=True)
class Preview:
    frame: Frame
    jpeg: bytes
    events: list[Event]
    messages: list[dict]


class Preparation:
    def __init__(self):
        self.task: asyncio.Task | None = None
        self.latest: Preview | None = None

    def start(self, work: Awaitable[Preview]):
        self.cancel()
        self.task = asyncio.create_task(work)
        self.task.add_done_callback(self._finished)

    def _finished(self, task):
        if task.cancelled():
            return
        if error := task.exception():
            log("prefill.failed", level="error", error=type(error).__name__)
        elif task is self.task:
            self.latest = task.result()

    def cancel(self):
        if self.task:
            self.task.cancel()
        self.latest = self.task = None
