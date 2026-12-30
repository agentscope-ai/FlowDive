"""A bounded microphone stream on the authenticated desktop connection."""

import asyncio
from struct import Struct
from uuid import UUID

from .diagnostics import log

_HEADER = Struct("!16sIQ")
_CHUNK = 960  # 30 ms of 16 kHz mono PCM16


class Microphone:
    def __init__(self, speech, channel, language):
        self.speech = speech
        self.channel = channel
        self.language = language
        self.stream = None
        self.reader = None
        self.chunks = None

    async def listen(self, stream: UUID):
        await self.stop()
        self.stream = stream
        self.chunks = asyncio.Queue(maxsize=64)
        self.sequence = 0
        self.reader = asyncio.create_task(self._read(stream))

    async def stop(self, stream=None):
        if stream is not None and stream != self.stream:
            return
        self.stream = None
        if self.reader:
            self.reader.cancel()
            await asyncio.gather(self.reader, return_exceptions=True)
            self.reader = None
        self.chunks = None

    async def feed(self, packet: bytes):
        if len(packet) != _HEADER.size + _CHUNK:
            raise ValueError("Invalid microphone packet")
        stream, sequence, _timestamp = _HEADER.unpack_from(packet)
        if not self.stream or stream != self.stream.bytes:
            return
        if sequence != self.sequence or self.chunks.full():
            active = self.stream
            await self.stop()
            await self._error(
                active, "音频中断，请重新开启麦克风", "Audio interrupted. Restart the microphone."
            )
            return
        self.sequence += 1
        self.chunks.put_nowait(packet[_HEADER.size :])

    async def _audio(self):
        while True:
            yield await self.chunks.get()

    async def _error(self, stream, zh, en):
        await self.channel.send(
            "asr", stream=str(stream), state="error", text=zh if self.language == "zh" else en
        )

    async def _read(self, stream):
        async def emit(state, text):
            if stream == self.stream:
                await self.channel.send("asr", stream=str(stream), state=state, text=text)

        try:
            await self.speech.prepare()
            await emit("ready", "")
            await self.speech.recognize(self._audio(), emit)
        except FileNotFoundError:
            await self._error(
                stream,
                "请在 FlowDive 项目目录运行 make models 安装本地语音模型",
                "Run make models in the FlowDive project directory to install local speech models",
            )
        except Exception as exc:  # noqa: BLE001 — voice failures leave the desktop usable
            log("asr.failed", level="error", error=type(exc).__name__)
            await self._error(
                stream, "本地语音识别失败，请检查模型", "Local recognition failed. Check speech models."
            )
        finally:
            if self.stream == stream:
                self.stream = None
                self.chunks = None
