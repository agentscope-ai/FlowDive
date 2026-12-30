"""One foreground model per turn, with different decoding for actions and reviews."""

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable

from reme_app import BaseComponent

from ...schema import Model

DeltaHandler = Callable[[str], Awaitable[None]]


class InferenceError(RuntimeError):
    """A diagnostic code safe to report without exposing request content."""

    def __init__(self, code: str, status: int | None = None):
        super().__init__(code)
        self.code = code
        self.status = status


class BaseInference(BaseComponent, ABC):
    component_type = "inference"

    @abstractmethod
    async def generate(
        self,
        model: Model,
        messages: list[dict],
        *,
        review: bool = False,
        on_delta: DeltaHandler | None = None,
    ) -> tuple[str, int]:
        """Return visible output and total token count. Cancellation closes the stream."""
