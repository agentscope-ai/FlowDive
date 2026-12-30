from abc import ABC, abstractmethod

from reme_app import BaseComponent


class BaseForeground(BaseComponent, ABC):
    component_type = "foreground"

    @abstractmethod
    async def connect(self, socket) -> None:
        """Run one native desktop connection until it closes."""
