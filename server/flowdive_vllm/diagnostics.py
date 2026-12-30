"""Private metadata-only traces shared by the API process and the GPU worker."""

import fcntl
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

LEVEL = os.getenv("FLOWDIVE_LOG_LEVEL", "debug").lower()
DIRECTORY = Path(os.getenv("FLOWDIVE_LOG_DIR") or "logs")
MAX_BYTES = 16 << 20
_warned = False


def milliseconds(started):
    return round((time.monotonic() - started) * 1000, 2)


def _write(line):
    # Lock a stable inode across rotation. The worker and API write independently.
    DIRECTORY.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = DIRECTORY / "server.jsonl"
    flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY | os.O_NOFOLLOW
    with os.fdopen(os.open(DIRECTORY / ".server.lock", flags, 0o600), "ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if path.exists() and path.stat().st_size + len(line) > MAX_BYTES:
            previous = path.with_suffix(".jsonl.1")
            if previous.exists():
                previous.replace(path.with_suffix(".jsonl.2"))
            path.replace(previous)
        with os.fdopen(os.open(path, flags, 0o600), "ab") as out:
            out.write(line)


def emit(
    event, *, level="info", job=None, owner=None, started=None, exc=None, **fields
):
    """Pass only validated IDs, enum values and counters. Never format an exception."""
    global _warned
    if LEVEL == "off" or (level == "debug" and LEVEL != "debug"):
        return
    try:
        if job:
            owner = job.scope
            fields.update(request=job.rid, engine_id=job.engine_id)
        if owner:
            if isinstance(owner, str):
                session, _, scope = owner.partition("/")
            else:
                session, scope = owner
            fields.update(session=session, scope=scope)
        if started is not None:
            fields["elapsed_ms"] = milliseconds(started)
        if exc is not None:
            fields["exception"] = type(exc).__name__
        record = dict(
            ts=datetime.now(UTC).isoformat(timespec="milliseconds"),
            component="server",
            event=event,
            level=level,
            pid=os.getpid(),
            **fields,
        )
        _write((json.dumps(record, separators=(",", ":")) + "\n").encode())
    except (OSError, TypeError, ValueError):
        if not _warned:
            _warned = True
            try:
                print("FlowDive server diagnostics unavailable", file=sys.stderr)
            except OSError:
                pass


class StreamStats:
    """Extract timing and token counters without retaining generated content."""

    def __init__(self, started):
        self.started = started
        self.metrics = {"chunks": 0, "done": False}

    def observe(self, chunk):
        metrics = self.metrics
        metrics["chunks"] += 1
        if metrics["chunks"] == 1:
            metrics["first_chunk_ms"] = milliseconds(self.started)
        if isinstance(chunk, bytes):
            chunk = chunk.decode("utf-8", errors="replace")
        if not isinstance(chunk, str) or not chunk.startswith("data:"):
            return
        data = chunk[5:].strip()
        if data == "[DONE]":
            metrics["done"] = True
            return
        if (
            "first_text_ms" in metrics
            and '"usage"' not in data
            and '"error"' not in data
        ):
            return
        try:
            payload = json.loads(data)
            if payload.get("error"):
                metrics["stream_error"] = True
            if "first_text_ms" not in metrics:
                for choice in payload.get("choices") or ():
                    if (choice.get("delta") or {}).get("content"):
                        metrics["first_text_ms"] = milliseconds(self.started)
                        break
            usage = payload.get("usage") or {}
            details = usage.get("prompt_tokens_details") or {}
            for key in ("prompt_tokens", "completion_tokens", "cached_tokens"):
                value = (details if key == "cached_tokens" else usage).get(key)
                if type(value) is int:
                    metrics[key] = value
        except (TypeError, ValueError, AttributeError, RecursionError):
            metrics["unparsed"] = True
