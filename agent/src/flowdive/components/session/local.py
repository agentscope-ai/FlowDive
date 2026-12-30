"""Append before dispatch. A missing receipt is a reason to inspect, never to replay."""

import base64
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from reme_app import register

from ...diagnostics import log
from ...schema import Event, Receipt
from .base import BaseSession
from .snapshot import snapshot


class Journal:
    def __init__(self, directory: Path):
        self.directory = directory
        self.id = directory.name
        self.log = directory / "events.jsonl"
        self.images = directory / "images"
        self.events: list[Event] = []
        self._pending: dict[str, Event] = {}
        if self.log.is_file():
            with self.log.open("rb") as stream:
                for line in stream:
                    if not line.endswith(b"\n"):
                        # A partial tail was never committed. Preserve all complete records.
                        with self.log.open("r+b") as repair:
                            repair.truncate(stream.tell() - len(line))
                        log("session.repaired", level="info", session=self.id, removed_bytes=len(line))
                        break
                    event = Event.model_validate_json(line)
                    if event.seq != len(self.events) + 1:
                        raise ValueError("Invalid event sequence")
                    self._record(event)

    def _record(self, event: Event):
        self.events.append(event)
        if event.kind == "dispatched":
            self._pending[str(event.action)] = event
        elif event.kind == "receipt":
            self._pending.pop(str(event.action), None)

    def settle(self, receipt: Receipt) -> bool:
        action = self._pending.get(receipt.id)
        if not action or action.turn != receipt.turn:
            return False
        self.append(
            "receipt",
            receipt.text,
            action=action.action,
            turn=receipt.turn,
            outcome=receipt.outcome,
            reason=receipt.reason,
        )
        return True

    def append(self, kind: str, text: str, **metadata) -> Event:
        event = Event(seq=len(self.events) + 1, kind=kind, text=text, **metadata)
        self.directory.mkdir(parents=True, exist_ok=True)
        with self.log.open("ab") as stream:
            stream.write((event.model_dump_json(exclude_none=True) + "\n").encode())
            if kind in {"dispatched", "receipt", "summary"}:
                stream.flush()
                os.fsync(stream.fileno())
        self._record(event)
        log("session.append", session=self.id, kind=event.kind, seq=event.seq, task=event.task)
        return event

    def save_frame(self, frame_id: str, jpeg: bytes) -> UUID:
        image = UUID(frame_id)
        self.images.mkdir(parents=True, exist_ok=True)
        path = self.images / f"{image}.jpg"
        if path.exists():
            if path.read_bytes() != jpeg:
                raise ValueError("Frame ID conflict")
        else:
            path.write_bytes(jpeg)
        return image

    def visible(self, after: int = 0) -> list[Event]:
        latest = next((e for e in reversed(self.events) if e.kind == "summary"), None)
        start = latest.through if latest else 0
        visible = [latest] if latest else []
        for event in self.events[start:]:
            if event.kind == "summary":
                continue
            if event.seq <= after:
                event = event.without_image()
            visible.append(event)
        return visible

    @property
    def pending(self) -> Event | None:
        return next(reversed(self._pending.values()), None)

    @property
    def progress(self) -> str:
        if self.pending:
            return f"有操作结果未知 · {self.pending.text[:120]}"
        return next(
            (
                event.text[:240]
                for event in reversed(self.events)
                if event.kind in {"user", "assistant", "result", "interrupted", "summary"}
                and event.text != "done"
            ),
            "",
        )

    def messages(
        self, prompt: str, events: list[Event], *, prepared: tuple[UUID, str] | None = None
    ) -> list[dict]:
        messages = [{"role": "system", "content": prompt}]
        for event in events:
            if event.image:
                path = self.images / f"{event.image}.jpg"
                if path.is_file():
                    encoded = (
                        prepared[1]
                        if prepared and prepared[0] == event.image
                        else base64.b64encode(path.read_bytes()).decode()
                    )
                    url = "data:image/jpeg;base64," + encoded
                    image = {"type": "image_url", "image_url": {"url": url}}
                    messages.append({"role": "user", "content": [image]})
                else:
                    messages.append({"role": "user", "content": "[Screenshot unavailable]"})
            if event.kind == "assistant":
                messages.append({"role": "assistant", "content": event.text})
            else:
                messages.append({"role": "user", "content": f"[{event.label}] {event.detail}"})
            if event.screen:
                messages.append({"role": "user", "content": f"[screen] {event.screen}"})
        return messages

    def export(self, task: str, events: list[Event]) -> Path:
        if task == "compact":
            path = self.directory / "compactions" / f"through-T{events[-1].seq:04}-{uuid4().hex[:8]}"
        else:
            path = self.directory / "tasks" / task / "v1"
        snapshot(path, self.images, events)
        return path


@register("local_session")
class LocalSession(BaseSession):
    async def _start(self):
        self.root = self.paths.workspace / "sessions"
        self.root.mkdir(parents=True, exist_ok=True)

    def open(self, session: str | None = None) -> Journal:
        if not session:
            return Journal(self.root / str(uuid4()))
        path = self.root / str(UUID(session))
        if not (path / "events.jsonl").is_file():
            raise ValueError("Unknown session")
        return Journal(path)

    def history(self) -> list[dict]:
        items = []
        for journal in self.root.glob("*/events.jsonl"):
            try:
                with journal.open("rb") as stream:
                    first = next(
                        (
                            event
                            for line in stream
                            if line.endswith(b"\n")
                            and (event := Event.model_validate_json(line)).kind == "user"
                        ),
                        None,
                    )
                if first:
                    items.append(
                        {
                            "session": str(UUID(journal.parent.name)),
                            "title": first.text[:60],
                            "updated": datetime.fromtimestamp(journal.stat().st_mtime, UTC).isoformat(),
                        }
                    )
            except (ValueError, OSError):
                continue
        return sorted(items, key=lambda item: item["updated"], reverse=True)
