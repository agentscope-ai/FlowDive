"""Metadata from both server processes stays private and cannot alter the wire."""

import json
import os
import subprocess
import sys
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

from flowdive_vllm import diagnostics as trace
from flowdive_vllm.plugin import FlowDivePlugin
from flowdive_vllm.service import Service
from flowdive_vllm.state import MODEL


@pytest.fixture
def path(tmp_path, monkeypatch):
    directory = tmp_path / "private"
    monkeypatch.setattr(trace, "DIRECTORY", directory)
    monkeypatch.setattr(trace, "LEVEL", "debug")
    return directory / "server.jsonl"


def records(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


async def test_native_stream_is_unchanged_and_ids_survive(path):
    secret = "not-in-traces"
    engine = AsyncMock()
    api = FastAPI()
    api.state.flowdive = Service(engine, secret)
    FlowDivePlugin().attach_router(api)
    session, scope, request, failed_request = (str(uuid4()) for _ in range(4))
    headers = {
        "X-FD-Session": session,
        "X-FD-Scope": scope,
        "X-Request-Id": request,
        "Authorization": f"Bearer {secret}",
    }
    chunks = [
        'data: {"choices":[{"delta":{"content":"not-in-traces"}}]}\n\n',
        (
            'data: {"usage":{"prompt_tokens":256,"completion_tokens":4,'
            '"prompt_tokens_details":{"cached_tokens":128,"other":"not-in-traces"}}}\n\n'
        ),
        "data: [DONE]\n\n",
    ]

    async def stream():
        for chunk in chunks:
            yield chunk

    engine.generate.return_value = stream()
    body = {
        "model": MODEL,
        "messages": [{"role": "user", "content": secret}],
        "reasoning_effort": "none",
        "stream": True,
        "stream_options": {"include_usage": True},
        "max_tokens": 10,
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=api), base_url="http://test"
    ) as client:
        result = await client.post("/v1/chat/completions", headers=headers, json=body)
        assert result.text == "".join(chunks)
        headers["X-Request-Id"] = failed_request
        engine.generate.side_effect = TimeoutError(secret)
        result = await client.post("/v1/chat/completions", headers=headers, json=body)
        assert "engine_error" in result.text
        headers["X-Request-Id"] = secret
        assert (await client.post("/observe", headers=headers)).status_code == 400
        assert (await client.delete(f"/requests/{request}", headers=headers)).is_success
        assert (await client.delete(f"/scopes/{scope}", headers=headers)).is_success
    assert secret not in path.read_text()
    events = {row["event"]: row for row in records(path)}
    chat = events["chat.finished"]
    assert (chat["session"], chat["scope"], chat["request"]) == (
        session,
        scope,
        request,
    )
    assert chat["prompt_tokens"] == 256 and chat["cached_tokens"] == 128
    assert chat["done"] and chat["chunks"] == 3 and chat["completion_tokens"] == 4
    assert chat["elapsed_ms"] >= chat["first_text_ms"] >= chat["first_chunk_ms"]
    assert events["chat.failed"]["exception"] == "TimeoutError"
    assert events["observe.rejected"]["request"] is None
    assert events["abort.completed"]["status"] == 200
    assert events["release.completed"]["status"] == 204


def test_off_skips_files_and_info_skips_debug(path, monkeypatch):
    monkeypatch.setattr(trace, "LEVEL", "off")
    trace.emit("service.started")
    trace.emit("chat.failed", level="error")
    assert not path.parent.exists()
    monkeypatch.setattr(trace, "LEVEL", "info")
    trace.emit("chat.received", level="debug")
    assert not path.parent.exists()
    trace.emit("service.started")
    assert records(path)[0]["component"] == "server"
    assert path.stat().st_mode & 0o077 == path.parent.stat().st_mode & 0o077 == 0


def test_processes_share_atomic_rotation(path):
    code = """
from flowdive_vllm import diagnostics
diagnostics.MAX_BYTES = 4300
for i in range(25):
    diagnostics.emit("vision.reused", sample=i)
"""
    env = dict(
        os.environ, FLOWDIVE_LOG_DIR=str(path.parent), FLOWDIVE_LOG_LEVEL="debug"
    )
    writers = [
        subprocess.Popen([sys.executable, "-c", code], env=env) for _ in range(3)
    ]
    assert all(p.wait(timeout=10) == 0 for p in writers)
    files = list(path.parent.glob("server.jsonl*"))
    assert len(files) == 3
    rows = [row for file in files for row in records(file)]
    assert len({(r["pid"], r["sample"]) for r in rows}) == len(rows) == 75


def test_log_write_failure_is_nonfatal(path, monkeypatch, capsys):
    monkeypatch.setattr(trace, "_warned", False)
    path.parent.touch()
    trace.emit("service.started")
    trace.emit("service.stopping")
    assert capsys.readouterr().err.count("unavailable") == 1
