from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from .action import ActionOutcome, ActionReason


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    seq: int = Field(gt=0)
    kind: Literal[
        "user",
        "observation",
        "assistant",
        "dispatched",
        "receipt",
        "interrupted",
        "task",
        "result",
        "summary",
    ]
    text: str
    time: datetime = Field(default_factory=lambda: datetime.now(UTC))
    image: UUID | None = None
    screen: str = ""
    action: UUID | None = None
    turn: str | None = None
    task: str | None = None
    outcome: Literal["completed", "cancelled", "failed"] | ActionOutcome | None = None
    reason: ActionReason | None = None
    through: int = 0

    def without_image(self) -> "Event":
        if self.image is None and not self.screen:
            return self
        return self.model_copy(update={"image": None, "screen": ""})

    @property
    def label(self) -> str:
        return f"{self.kind} {self.task} {self.outcome or 'registered'}" if self.task else self.kind

    @property
    def detail(self) -> str:
        if not self.action:
            return self.text
        result = f"{self.outcome}: " if self.outcome else ""
        reason = f"{self.reason}: " if self.reason else ""
        return f"{result}{reason}{self.text} · #{self.action.hex[:8]}"
