"""Exercise the Swift microphone wire format over the authenticated desktop socket."""

import asyncio
from threading import Event
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from reme_app.services.http import HttpService
from starlette.websockets import WebSocketDisconnect

from flowdive import FlowDive

VOICE = b"\x01\x40" * 480
SILENCE = bytes(960)


@pytest.fixture
def microphone(monkeypatch, tmp_path):
    monkeypatch.setenv("FLOWDIVE_TOKEN", "local-test")
    monkeypatch.setenv("FLOWDIVE_LANGUAGE", "zh")
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    app = FlowDive(workspace={"root": str(tmp_path)})
    with (
        TestClient(HttpService(app).api) as client,
        client.websocket_connect("/api/session", headers={"Authorization": "Bearer local-test"}) as ws,
    ):
        assert ws.receive_json()["type"] == "ready"
        speech = app.loaded_component("speech")
        speech.prepare = AsyncMock(return_value=None)
        speech.recognize = AsyncMock(side_effect=recognize)
        yield ws, speech


async def recognize(audio, emit):
    async for pcm in audio:
        if pcm == VOICE:
            await emit("started", "")
            await emit("partial", "打开")
        elif pcm == SILENCE:
            await emit("final", "打开计算器")
        else:
            raise ValueError("Unexpected PCM")


def packet(stream, sequence=0, pcm=VOICE):
    start_ms = 1_800_000_000_000 + 30 * sequence
    return stream.bytes + sequence.to_bytes(4, "big") + start_ms.to_bytes(8, "big") + pcm


def asr(ws, stream, state):
    event = ws.receive_json()
    assert event["type"] == "asr" and event["stream"] == str(stream)
    assert event["state"] == state
    return event["text"]


def listen(ws):
    stream = uuid4()
    ws.send_json({"type": "listen", "stream": str(stream)})
    asr(ws, stream, "ready")
    return stream


def check_session(ws):
    # A history reply also confirms all earlier socket messages have been handled.
    ws.send_json({"type": "history"})
    assert ws.receive_json()["type"] == "history"


def test_pcm_and_transcripts_survive_stream_replacement(microphone):
    ws, speech = microphone
    old = listen(ws)
    stream = listen(ws)
    ws.send_json({"type": "mute", "stream": str(old)})
    ws.send_bytes(packet(old, 7))
    ws.send_bytes(packet(stream))
    assert asr(ws, stream, "started") == ""
    assert asr(ws, stream, "partial") == "打开"
    ws.send_bytes(packet(stream, 1, SILENCE))
    assert asr(ws, stream, "final") == "打开计算器"
    ws.send_json({"type": "mute", "stream": str(stream)})
    ws.send_bytes(packet(stream, 2))
    check_session(ws)
    assert speech.recognize.await_count == 2


@pytest.mark.parametrize("sequence", [0, 2])
def test_duplicate_or_skipped_packet_interrupts_only_current_stream(microphone, sequence):
    ws, _ = microphone
    stream = listen(ws)
    ws.send_bytes(packet(stream, 0, SILENCE))
    asr(ws, stream, "final")
    ws.send_bytes(packet(stream, sequence))
    assert "音频中断" in asr(ws, stream, "error")
    ws.send_bytes(packet(stream, 1))
    fresh = listen(ws)
    ws.send_bytes(packet(fresh, 0, SILENCE))
    asr(ws, fresh, "final")
    check_session(ws)


@pytest.mark.parametrize("size", [959, 961])
def test_invalid_packet_length_closes_socket(microphone, size):
    ws, _ = microphone
    stream = listen(ws)
    ws.send_bytes(packet(stream, 0, bytes(size)))
    with pytest.raises(WebSocketDisconnect) as exc:
        ws.receive_json()
    assert exc.value.code == 1008


def test_mute_while_loading_never_announces_ready(microphone):
    ws, speech = microphone
    loading, stopped = Event(), Event()

    async def prepare():
        loading.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    speech.prepare.side_effect = prepare
    stream = str(uuid4())
    ws.send_json({"type": "listen", "stream": stream})
    assert loading.wait(2)
    ws.send_json({"type": "mute", "stream": stream})
    assert stopped.wait(2)
    check_session(ws)
    speech.recognize.assert_not_awaited()


@pytest.mark.parametrize("control", ["mute", "new", "disconnect", "overflow"])
def test_stop_cancels_recognition_and_drops_late_results(microphone, control):
    ws, speech = microphone
    stopped = Event()

    async def blocked(audio, emit):
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()
            await emit("final", "stale")

    speech.recognize.side_effect = blocked
    stream = listen(ws)
    if control == "disconnect":
        ws.close()
    elif control == "overflow":
        for sequence in range(65):
            ws.send_bytes(packet(stream, sequence))
    elif control == "new":
        ws.send_json({"type": "new"})
    else:
        ws.send_json({"type": "mute", "stream": str(stream)})
    assert stopped.wait(2)
    if control == "overflow":
        assert "音频中断" in asr(ws, stream, "error")
    if control == "new":
        assert ws.receive_json()["type"] == "ready"
    if control != "disconnect":
        check_session(ws)


def test_missing_model_and_recognition_failure_keep_connection_usable(microphone):
    ws, speech = microphone
    speech.prepare.side_effect = FileNotFoundError("private path")
    stream = uuid4()
    ws.send_json({"type": "listen", "stream": str(stream)})
    error = asr(ws, stream, "error")
    assert "flowdive.components.speech.download" in error and "private" not in error
    speech.prepare.side_effect = None
    speech.recognize.side_effect = RuntimeError("private details")
    stream = listen(ws)
    error = asr(ws, stream, "error")
    assert "识别失败" in error and "private" not in error
    check_session(ws)
