"""Probe diagnostics with private-looking fixtures, never real credentials or a microphone."""

import asyncio
import json
from uuid import uuid4

import httpx
import pytest

from flowdive import routes
from flowdive.components.inference import responses
from flowdive.diagnostics import Diagnostics


@pytest.fixture
def logs(tmp_path, monkeypatch):
    monkeypatch.setenv("FLOWDIVE_LOG_DIR", str(tmp_path))
    monkeypatch.setenv("FLOWDIVE_LOG_LEVEL", "debug")
    return tmp_path / "agent.jsonl"


async def test_link_ws_to_stream_without_content(logs, monkeypatch):
    log = Diagnostics()
    monkeypatch.setattr(routes, "log", log)
    monkeypatch.setattr(responses, "log", log)
    session, scope, turn = (str(uuid4()) for _ in range(3))
    requests = []

    def handle(request):
        requests.append(request.headers["X-Request-Id"])
        text = "say:secret-answer"
        done = {
            "type": "response.completed",
            "response": {
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": text}],
                    }
                ],
                "usage": {"total_tokens": 30, "input_tokens_details": {"cached_tokens": 12}},
            },
        }
        delta = {"type": "response.output_text.delta", "delta": text}
        return httpx.Response(200, text="".join(f"data: {json.dumps(item)}\n\n" for item in (delta, done)))

    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handle), **kw)
    )
    with log.span("turn", turn=turn, session=session, scope=scope):
        routes._record("ws.receive", "start", {"text": "secret-speech", "turn": turn})
        routes._record("ws.receive", "frame", {"jpeg": "secret-jpeg", "after_ms": 180})
        async with responses.Responses(settings={"api_key": "secret-key"}) as client:
            result = await client.generate("qwen4-max", [{"role": "user", "content": "secret-prompt"}])
            assert result == ("say:secret-answer", 30)
    log.flush()
    assert logs.stat().st_mode & 0o777 == 0o600
    raw = logs.read_text()
    assert "secret" not in raw
    records = [json.loads(line) for line in raw.splitlines()]
    assert all(
        row["component"] == "agent" and row["session"] == session and row["turn"] == turn for row in records
    )
    by_event = {row["event"]: row for row in records}
    assert by_event["ws.receive"]["after_ms"] == 180
    assert by_event["inference.first_token"]["elapsed_ms"] >= 0
    assert by_event["inference.usage"]["cached_tokens"] == 12
    assert by_event["http.responses.end"]["request"] == by_event["inference.usage"]["request"] == requests[0]


def test_levels_and_rotation(logs, monkeypatch):
    monkeypatch.setenv("FLOWDIVE_LOG_LEVEL", "off")
    log = Diagnostics()
    with log.span("disabled", level="info"):
        log("would.fail", level="error")
    assert not logs.exists() and not hasattr(log, "queue")

    monkeypatch.setenv("FLOWDIVE_LOG_LEVEL", "info")
    log = Diagnostics()
    log("hidden")
    log("visible", level="info")
    log.flush()
    assert json.loads(logs.read_text())["event"] == "visible"
    for _ in range(4):
        with logs.open("ab") as output:
            output.truncate(8 << 20)
        log("rotated", level="info")
        log.flush()
    assert json.loads(logs.read_text())["event"] == "rotated"
    assert len(list(logs.parent.glob("agent.jsonl.*"))) == 3


async def test_cancel_and_failures_are_propagated_without_messages(logs):
    log = Diagnostics()
    for error in (ValueError("secret-message"), asyncio.CancelledError()):
        with pytest.raises(type(error)), log.span("stream", session="sample"):
            raise error
    log("outside", payload={"text": "secret"}, path="/Users/secret", key="secret", url="secret")
    log.flush()
    raw = logs.read_text()
    assert "secret" not in raw
    failed, cancelled, outside = [json.loads(line) for line in raw.splitlines() if ".start" not in line]
    assert failed["event"] == "stream.failed" and failed["error"] == "ValueError"
    assert cancelled["event"] == "stream.cancelled"
    assert "session" not in outside


def test_log_path_failure_does_not_stop_processing(logs):
    logs.mkdir()
    log = Diagnostics()
    log("first")
    log.flush()
    logs.rmdir()
    log("second")
    log.flush()
    assert json.loads(logs.read_text())["event"] == "second"
