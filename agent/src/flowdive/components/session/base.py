from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from reme_app import BaseComponent

if TYPE_CHECKING:
    from .local import Journal


class BaseSession(BaseComponent, ABC):
    component_type = "session"

    @abstractmethod
    def open(self, session: str | None = None) -> "Journal":
        """Open an existing journal or create a new empty session."""

    @abstractmethod
    def history(self) -> list[dict]:
        """Most recently updated sessions first."""
