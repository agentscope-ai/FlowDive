"""Deterministic local ASR tests without model downloads, devices or cloud calls."""

import asyncio
import hashlib
import threading
from types import SimpleNamespace

import pytest

from flowdive.components.speech import LocalSpeech, download

VOICE = b"\x00\x40" * 480
SILENCE = bytes(960)


class Detector:
    """Close a synthetic utterance at the first silent packet."""

    def reset(self):
        self.frames = 0
        self.front = None

    def accept_waveform(self, samples):
        assert len(samples) == 480
        if samples[0]:
            assert samples[0] == 0.5
            self.frames += 1
        elif self.frames:
            self.front = self.current_segment
            self.frames = 0

    @property
    def current_segment(self):
        return SimpleNamespace(samples=[self.frames])

    def empty(self):
        return self.front is None

    def pop(self):
        self.front.samples = []
        self.front = None

    def is_speech_detected(self):
        return self.frames > 0


@pytest.fixture
def speech():
    component = LocalSpeech()
    component._vad = Detector()
    component._recognizer = object()
    component._decode = lambda samples: str(samples[0])
    return component


@pytest.mark.parametrize(
    "lang,event,text,expected",
    [
        ("zh", "Sing", "歌词", None),
        ("nospeech", "BGM", "Yeah", None),
        ("zh", "BGM", "", None),
        ("zh", "BGM", " 暂停音乐。 ", "暂停音乐。"),
        ("en", "Speech_Noise", "Stop!", "Stop!"),
        ("zh", "Speech", "", ""),
    ],
)
def test_sensevoice_events_preserve_spoken_commands(lang, event, text, expected):
    speech = LocalSpeech()
    result = SimpleNamespace(text=text, event=f"<|{event}|>", lang=f"<|{lang}|>")
    stream = SimpleNamespace(result=result, accept_waveform=lambda rate, samples: None)
    speech._recognizer = SimpleNamespace(create_stream=lambda: stream, decode_stream=lambda s: None)
    assert speech._decode([0.5]) == expected


async def test_music_closes_preview_and_next_command_survives(speech):
    events = []
    responses = iter([None, "暂停音乐"])
    speech._decode = lambda _: next(responses)

    async def packets():
        for packet in (VOICE, SILENCE, VOICE, SILENCE):
            yield packet

    async def emit(state, text):
        events.append((state, text))

    await speech.recognize(packets(), emit)
    assert events == [
        ("started", ""),
        ("discarded", ""),
        ("started", ""),
        ("final", "暂停音乐"),
    ]


async def test_ordered_utterances_and_unconfirmed_end(speech):
    events = []

    async def emit(state, text):
        events.append((state, text))

    async def packets():
        for packet in (SILENCE, VOICE, SILENCE, SILENCE, VOICE, VOICE, SILENCE, VOICE):
            yield packet

    await speech.recognize(packets(), emit)
    assert events == [
        ("started", ""),
        ("final", "1"),
        ("started", ""),
        ("final", "2"),
        ("started", ""),
        ("unconfirmed", ""),
    ]


async def test_final_supersedes_running_and_pending_drafts(speech):
    decoding = threading.Event()
    release = threading.Event()
    calls, events = [], []

    def decode(samples):
        calls.append(samples[0])
        decoding.set()
        assert release.wait(2)
        return "打开计算器"

    async def packets():
        for _ in range(10):
            yield VOICE
        assert await asyncio.to_thread(decoding.wait, 2)
        for _ in range(30):
            yield VOICE
        yield SILENCE
        release.set()

    async def emit(state, text):
        events.append((state, text))

    speech._decode = decode
    await speech.recognize(packets(), emit)
    assert calls == [10, 40]
    assert events == [("started", ""), ("final", "打开计算器")]


async def test_draft_followed_by_empty_result_is_unconfirmed(speech):
    events = []
    draft = asyncio.Event()

    async def packets():
        for _ in range(10):
            yield VOICE
        await asyncio.wait_for(draft.wait(), 2)
        yield SILENCE

    async def emit(state, text):
        events.append((state, text))
        if state == "partial":
            draft.set()

    responses = iter(["打开", ""])
    speech._decode = lambda _: next(responses)
    await speech.recognize(packets(), emit)
    assert events == [("started", ""), ("partial", "打开"), ("unconfirmed", "")]


async def test_cancel_does_not_wait_for_decode_or_emit_stale_result(speech):
    decoding = threading.Event()
    release = threading.Event()
    events = []

    def decode(_):
        decoding.set()
        assert release.wait(2)
        return "stale"

    async def packets():
        yield VOICE
        yield SILENCE

    async def emit(state, text):
        events.append((state, text))

    speech._decode = decode
    task = asyncio.create_task(speech.recognize(packets(), emit))
    try:
        assert await asyncio.to_thread(decoding.wait, 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 0.5)
    finally:
        release.set()
    assert events == [("started", "")]


async def test_missing_models_do_not_trigger_download(tmp_path, monkeypatch):
    monkeypatch.setattr(download, "install", lambda _: pytest.fail("unexpected download"))
    speech = LocalSpeech()
    speech.app = SimpleNamespace(paths=SimpleNamespace(workspace=tmp_path))
    with pytest.raises(FileNotFoundError):
        await speech.prepare()
    assert not (tmp_path / "models").exists()


def test_local_install_never_replaces_or_publishes_corrupt_weights(tmp_path, monkeypatch):
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    digest = hashlib.sha256(b"model").hexdigest()
    monkeypatch.delenv("FLOWDIVE_MODEL_SOURCE", raising=False)
    assert not list(download._sources())
    monkeypatch.setenv("FLOWDIVE_MODEL_SOURCE", str(source))
    monkeypatch.setattr(download, "_FILES", {"model": ("unused", digest)})
    with pytest.raises(FileNotFoundError):
        download.install(target, local_only=True)
    (source / "model").write_bytes(b"partial")
    with pytest.raises(ValueError):
        download.install(target, local_only=True)
    assert not (target / "model").exists()
    (source / "model").write_bytes(b"model")
    download.install(target, local_only=True)
    download.verify(target)
    (target / "model").write_bytes(b"existing")
    with pytest.raises(ValueError):
        download.install(target, local_only=True)
    assert (target / "model").read_bytes() == b"existing"
