"""A background invocation owns its execution, never the foreground session."""

import asyncio
from abc import ABC, abstractmethod
from pathlib import Path

from reme_app import BaseComponent

from ...schema import DEFAULT_MODEL, Manage, Model


class BaseBackground(BaseComponent, ABC):
    component_type = "background"

    @abstractmethod
    async def run(
        self,
        session: str,
        task: str,
        hint: str,
        directory: Path,
        *,
        model: Model = DEFAULT_MODEL,
        compact: bool = False,
        user_text: str = "",
        edits_closed: asyncio.Event | None = None,
    ) -> str: ...

    @abstractmethod
    def cancel(self, session: str, task: str) -> bool: ...

    @abstractmethod
    def manage(self, request: Manage) -> dict: ...

    @abstractmethod
    def materials(self, grant: str) -> Path: ...
