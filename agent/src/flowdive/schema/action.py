"""The only action payload shared with the native client."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

ActionOutcome = Literal["not_run", "sent", "unknown"]
ActionReason = Literal["app_not_found", "app_ambiguous", "target_changed"]


class Action(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    verb: Literal[
        "open",
        "show",
        "click",
        "hover",
        "drag",
        "scroll",
        "key",
        "type",
        "say",
        "ask",
        "delegate",
        "wait",
        "hold",
        "stop",
        "done",
    ]
    text: str | None = None
    x: int | None = None
    y: int | None = None
    x2: int | None = None
    y2: int | None = None
    button: Literal["left", "right", "double"] | None = None
    direction: Literal["up", "down"] | None = None
