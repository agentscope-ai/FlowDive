"""Silero segmentation and local SenseVoice decoding for one microphone stream."""

import asyncio
from collections import deque
from collections.abc import AsyncIterable
from threading import Lock

from pydantic import Field
from reme_app import Settings, register

from ...diagnostics import log
from .base import BaseSpeech, SpeechHandler

_RATE = 16_000


class SpeechSettings(Settings):
    silence_ms: int = Field(300, ge=100, le=2000)


@register("local_speech")
class LocalSpeech(BaseSpeech):
    settings_model = SpeechSettings

    def _init(self):
        self._stream = asyncio.Lock()
        self._model_lock = Lock()
        self._recognizer = None
        self._vad = None

    async def download(self) -> None:
        from .download import install

        await asyncio.to_thread(install, self.paths.workspace / "models")

    async def prepare(self) -> None:
        if self._recognizer is None:
            with log.span("asr.prepare", level="info", mode="local"):
                await asyncio.to_thread(self._load)

    def _load(self) -> None:
        import sherpa_onnx

        from .download import verify

        with self._model_lock:
            if self._recognizer is not None:
                return
            root = self.paths.workspace / "models"
            verify(root)
            silero = sherpa_onnx.SileroVadModelConfig(
                model=str(root / "silero_vad.onnx"),
                min_speech_duration=0.09,
                min_silence_duration=self.settings.silence_ms / 1000,
            )
            config = sherpa_onnx.VadModelConfig(silero_vad=silero, sample_rate=_RATE)
            self._vad = sherpa_onnx.VoiceActivityDetector(config)
            self._recognizer = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=str(root / "sensevoice/model.int8.onnx"),
                tokens=str(root / "sensevoice/tokens.txt"),
                num_threads=4,
                use_itn=True,
            )

    def _decode(self, samples: list[float]) -> str | None:
        """None discards non-speech. An empty transcript still needs confirmation."""
        # A cancelled stream may still have one native decode in flight.
        with self._model_lock:
            stream = self._recognizer.create_stream()
            stream.accept_waveform(_RATE, samples)
            self._recognizer.decode_stream(stream)
            result = stream.result

        text = result.text.strip()
        event = result.event.removeprefix("<|").removesuffix("|>")
        # BGM can accompany a clear spoken command. Singing is a separate event.
        discard = event == "Sing" or result.lang == "<|nospeech|>" or (event == "BGM" and not text)
        log("asr.classified", kind=event, discarded=discard, chars=len(text))
        return None if discard else text

    async def recognize(self, audio: AsyncIterable[bytes], emit: SpeechHandler) -> None:
        await self.prepare()
        async with self._stream:
            self._vad.reset()
            try:
                await self._listen(audio, emit)
            finally:
                self._vad.reset()

    async def _listen(self, audio, emit):
        import numpy as np

        vad = self._vad
        ready = asyncio.Event()
        events = deque()

        def push(kind, samples=None):
            # Keep at most one pending draft. A final replaces it immediately.
            if events and events[-1][0] == "partial":
                events.pop()
            events.append((kind, samples))
            ready.set()

        async def decode():
            while True:
                await ready.wait()
                kind, samples = events.popleft()
                if not events:
                    ready.clear()
                if kind == "end":
                    return
                if samples is None:
                    await emit(kind, "")
                    continue
                with log.span("asr.decode", kind=kind, samples=len(samples)):
                    text = await asyncio.to_thread(self._decode, samples)
                if kind == "partial" and (not text or events):
                    continue
                if text is None:
                    await emit("discarded", "")
                else:
                    await emit(kind if text else "unconfirmed", text)

        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(decode())
            speaking = False
            async for packet in audio:
                samples = np.frombuffer(packet, dtype="<i2").astype(np.float32) / 32768.0
                vad.accept_waveform(samples)
                if not vad.empty():
                    # The native segment is valid only until pop().
                    push("final", vad.front.samples)
                    vad.pop()
                    speaking = False
                if not vad.is_speech_detected():
                    continue
                if not speaking:
                    push("started")
                    speaking = True
                    until_partial = _RATE * 3 // 10
                until_partial -= len(samples)
                if until_partial <= 0:
                    push("partial", vad.current_segment.samples)
                    until_partial = _RATE // 4
            if speaking:
                push("unconfirmed")
            push("end")
