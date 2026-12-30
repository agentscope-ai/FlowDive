"""Local speech events belong to one microphone stream."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterable, Awaitable, Callable
from typing import Literal

from reme_app import BaseComponent

SpeechState = Literal["started", "partial", "final", "discarded", "unconfirmed"]
SpeechHandler = Callable[[SpeechState, str], Awaitable[None]]


class BaseSpeech(BaseComponent, ABC):
    component_type = "speech"

    @abstractmethod
    async def prepare(self) -> None:
        """Load installed models without going online."""

    @abstractmethod
    async def download(self) -> None:
        """Install missing model files on explicit request."""

    @abstractmethod
    async def recognize(self, audio: AsyncIterable[bytes], emit: SpeechHandler) -> None:
        """Read mono 16 kHz PCM16 chunks. Cancellation discards unfinished speech."""
