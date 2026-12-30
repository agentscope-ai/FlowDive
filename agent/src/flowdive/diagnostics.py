"""Content-free diagnostics for the Mac child. Never pass text, payloads or exception messages."""

import asyncio
import atexit
import json
import os
import re
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from queue import Full, Queue
from time import perf_counter

_context = ContextVar("diagnostics", default=None)
_IDENTIFIERS = {"session", "scope", "turn", "request", "frame", "task", "step"}
_LABELS = _IDENTIFIERS | {
    "kind",
    "verb",
    "outcome",
    "state",
    "status",
    "mode",
    "model",
    "error",
    "reason",
    "code",
    "source",
}
_LABEL = re.compile(r"[A-Za-z0-9_.-]{1,80}")


class Diagnostics:
    """A bounded writer keeps file I/O off the event loop. Dropped events never block an action."""

    def __init__(self):
        self.level = os.getenv("FLOWDIVE_LOG_LEVEL", "debug").strip().lower()
        self.enabled = self.level in ("debug", "info")
        self.debug = self.level == "debug"
        if self.enabled:
            try:
                root = Path(os.getenv("FLOWDIVE_LOG_DIR") or "~/Library/Logs/FlowDive").expanduser()
            except RuntimeError:
                self.enabled = self.debug = False
                return
            self.path = root / "agent.jsonl"
            self.queue = Queue(maxsize=2048)
            self.dropped = 0
            self.thread = None
            self.lock = threading.Lock()

    def __call__(self, event, *, level="debug", **fields):
        if not self.enabled or (level == "debug" and not self.debug):
            return
        data = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "component": "agent",
            "event": event,
            "level": level,
            "pid": os.getpid(),
        }
        for key, value in (
            (_context.get() or {}) | {k: v for k, v in fields.items() if v is not None}
        ).items():
            if type(value) in (int, bool, float) or (
                key in _LABELS and isinstance(value, str) and _LABEL.fullmatch(value)
            ):
                data[key] = value
        if not self.thread:
            with self.lock:
                if not self.thread:
                    self.thread = threading.Thread(target=self._write, name="agent-log", daemon=True)
                    try:
                        self.thread.start()
                    except RuntimeError:
                        self.enabled = self.debug = False
                        return
                    atexit.register(self.flush)
        try:
            if self.dropped:
                data["dropped"] = self.dropped
            self.queue.put_nowait(data)
            self.dropped = 0
        except Full:
            self.dropped += 1

    def flush(self):
        if self.enabled:
            self.queue.join()

    def _write(self):
        while True:
            data = self.queue.get()
            try:
                self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                if self.path.exists() and self.path.stat().st_size >= 8 << 20:
                    for index in (2, 1, 0):
                        old = self.path.with_suffix(f".jsonl.{index}") if index else self.path
                        if old.exists():
                            old.replace(self.path.with_suffix(f".jsonl.{index + 1}"))
                flags = os.O_CREAT | os.O_APPEND | os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK
                with os.fdopen(os.open(self.path, flags, 0o600), "a", encoding="utf-8") as stream:
                    if os.fstat(stream.fileno()).st_mode & 0o077:
                        os.fchmod(stream.fileno(), 0o600)
                    stream.write(json.dumps(data, separators=(",", ":"), allow_nan=False) + "\n")
            except (OSError, ValueError, TypeError):
                pass
            finally:
                self.queue.task_done()

    @contextmanager
    def span(self, event, *, level="debug", **fields):
        if not self.enabled:
            yield
            return
        token = _context.set((_context.get() or {}) | {k: v for k, v in fields.items() if k in _IDENTIFIERS})
        start = perf_counter()
        try:
            self(event + ".start", level=level, **fields)
            yield
        except asyncio.CancelledError:
            self(event + ".cancelled", level="info", elapsed_ms=elapsed(start))
            raise
        except BaseException as exc:
            self(
                event + ".failed",
                level="error",
                error=type(exc).__name__,
                elapsed_ms=elapsed(start),
                **_failure(exc),
            )
            raise
        else:
            self(event + ".end", level=level, elapsed_ms=elapsed(start))
        finally:
            _context.reset(token)


def _failure(exc: BaseException) -> dict:
    # Identify the last application frame without formatting traceback lines or file paths.
    details = {}
    current = exc.__traceback__
    while current:
        module = current.tb_frame.f_globals.get("__name__", "")
        if isinstance(module, str) and module.startswith("flowdive.") and module != __name__:
            details.update(source=module, line=current.tb_lineno)
        current = current.tb_next
    return details


def elapsed(start: float) -> float:
    return round((perf_counter() - start) * 1000, 2)


log = Diagnostics()
