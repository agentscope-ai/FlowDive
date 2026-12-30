"""Fixed synthetic input only. No microphone, speakers, desktop capture or user text."""

import asyncio
import base64
import hashlib
import json
import os
import wave
from array import array
from time import perf_counter as clock
from uuid import uuid4

from websockets.asyncio.client import connect

BASE = "wss://dashscope.aliyuncs.com/api-ws/v1/realtime?model="
CHUNK = 640
FIRST_END = 1900 * 32
DIGEST = "7d504bc32f66998c65c09c6a7c9bf0f21fd3e529f60999f72d9646360ff43fda"


def fixture(path, gap):
    with wave.open(str(path), "rb") as wav:
        pcm = wav.readframes(wav.getnframes())
    if hashlib.sha256(pcm).hexdigest() != DIGEST:
        raise ValueError("Expected fixed synthetic button and correction fixture")
    data = pcm[:FIRST_END]
    if gap:
        data += bytes(gap * 32) + pcm[3400 * 32 : 5080 * 32]
    return data + bytes(1260 * 32)


def socket(model):
    return connect(
        BASE + model,
        additional_headers={
            "Authorization": "Bearer " + os.environ["DASHSCOPE_API_KEY"]
        },
        open_timeout=10,
        close_timeout=2,
        ping_timeout=15,
    )


async def send(ws, kind, **data):
    await ws.send(json.dumps(dict(type=kind, event_id=uuid4().hex, **data)))


class Voice:
    def __init__(self):
        self.starts = []
        self.ends = []
        self.silence = 99

    def frame(self, chunk):
        if max(map(abs, array("h", chunk))) < 300:
            self.silence += 1
            return
        if self.silence >= 12:
            self.starts.append(clock())
            self.ends.append(None)
        self.silence = 0
        self.ends[-1] = clock()


async def listen(pcm, voice, event, *, next_segment=None):
    async def feed(ws):
        start = clock()
        offset = sent = 0
        while offset < len(pcm):
            await asyncio.sleep(max(0, start + (sent + CHUNK) / 32000 - clock()))
            if (
                offset == FIRST_END
                and next_segment is not None
                and not next_segment.is_set()
            ):
                # Maintain a single ASR stream until the first receipt reaches the sink.
                chunk = bytes(CHUNK)
            else:
                chunk = pcm[offset : offset + CHUNK]
                offset += len(chunk)
            sent += len(chunk)
            voice.frame(chunk)
            await send(
                ws, "input_audio_buffer.append", audio=base64.b64encode(chunk).decode()
            )
        await send(ws, "session.finish")

    async with (
        asyncio.timeout(22),
        socket("qwen3-asr-flash-realtime") as ws,
        asyncio.TaskGroup() as group,
    ):
        async for raw in ws:
            item = json.loads(raw)
            kind = item["type"]
            if kind == "session.created":
                await send(
                    ws,
                    "session.update",
                    session=dict(
                        modalities=["text"],
                        input_audio_format="pcm",
                        sample_rate=16000,
                        input_audio_transcription={"language": "zh"},
                        turn_detection=dict(
                            type="server_vad", threshold=0.2, silence_duration_ms=700
                        ),
                    ),
                )
            elif kind == "session.updated":
                group.create_task(feed(ws))
            elif kind == "input_audio_buffer.speech_started":
                event("start", "")
            elif kind == "input_audio_buffer.speech_stopped":
                event("stop", "")
            elif kind.endswith(".completed"):
                event("final", item.get("transcript", ""))
            elif kind.endswith(".text") or kind.endswith(".delta"):
                text = (item.get("text") or "") + (
                    item.get("stash") or item.get("delta") or ""
                )
                event("partial", text)
            elif kind == "error" or kind.endswith(".failed"):
                raise RuntimeError("ASR event failed")
            elif kind == "session.finished":
                return
    raise RuntimeError("ASR closed early")


async def tts(blue, accept):
    """Deliver a single verified receipt sentence to an in-memory PCM sink."""
    async with asyncio.timeout(15), socket("qwen3-tts-flash-realtime") as ws:
        finished = False
        async for raw in ws:
            item = json.loads(raw)
            kind = item["type"]
            if kind == "session.created":
                await send(
                    ws,
                    "session.update",
                    session=dict(
                        voice="Cherry",
                        mode="commit",
                        language_type="Chinese",
                        response_format="pcm",
                        sample_rate=16000,
                    ),
                )
            elif kind == "session.updated":
                if item["session"].get("sample_rate", 16000) != 16000:
                    raise ValueError("Unexpected TTS sample rate")
                await send(
                    ws,
                    "input_text_buffer.append",
                    text="已点击蓝色按钮。" if blue else "已点击绿色按钮。",
                )
                await send(ws, "input_text_buffer.commit")
            elif kind == "response.audio.delta":
                packet = base64.b64decode(item["delta"], validate=True)
                if packet and not accept(len(packet)):
                    return
            elif kind == "response.done":
                if item["response"].get("status") != "completed":
                    raise RuntimeError("TTS did not finish")
                finished = True
                await send(ws, "session.finish")
            elif kind == "session.finished" and finished:
                return
            elif kind == "error":
                raise RuntimeError("TTS event failed")
    raise RuntimeError("TTS closed early")
