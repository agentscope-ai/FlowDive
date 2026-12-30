"""Only these messages may cross the authenticated loopback connection."""

import base64
import os
from io import BytesIO
from typing import Annotated, Literal, Self
from uuid import UUID

from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator

from .action import ActionOutcome, ActionReason

Model = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
Identifier = Annotated[str, StringConstraints(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9-]+$")]
TaskID = Annotated[str, StringConstraints(pattern=r"^D[1-9][0-9]{0,9}$")]


def configured_model() -> str:
    return os.getenv("FLOWDIVE_MODEL", "").strip() or "deepseek-v4.1-flash-1214"


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Control(Message):
    type: Literal["new", "history", "stop", "revoke"]


class AudioControl(Message):
    type: Literal["listen", "mute"]
    stream: UUID


class Open(Message):
    type: Literal["open"]
    session: Identifier


class Cancel(Message):
    type: Literal["cancel"]
    task: TaskID


class Turn(Message):
    turn: Identifier


class Start(Turn):
    type: Literal["start"]
    text: str = Field(min_length=1, max_length=32000)
    background: bool = False
    model: Model = Field(default_factory=configured_model, validate_default=True)
    slow: bool = False


class Prefill(Turn):
    type: Literal["prefill"]


class Resume(Turn):
    type: Literal["resume"]
    task: TaskID


class Discard(Turn):
    type: Literal["discard"]


class Cursor(Message):
    x: int = Field(ge=0)
    y: int = Field(ge=0)


class Frame(Turn):
    type: Literal["frame"]
    request: Identifier
    frame: Identifier
    jpeg: str = Field(max_length=5_592_408)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    after_ms: int | None = Field(default=None, ge=0)
    cursor: Cursor | None = None

    @model_validator(mode="after")
    def check_cursor(self) -> Self:
        if self.cursor and (self.cursor.x >= self.width or self.cursor.y >= self.height):
            raise ValueError("Cursor outside frame")
        return self

    def decode(self) -> bytes:
        UUID(self.frame)
        data = base64.b64decode(self.jpeg, validate=True)
        if len(data) > 4 << 20 or self.width * self.height > 8_388_608:
            raise ValueError("Invalid frame size")
        with Image.open(BytesIO(data), formats=["JPEG"]) as image:
            if image.size != (self.width, self.height):
                raise ValueError("Invalid frame dimensions")
            image.verify()
        return data


class Receipt(Turn):
    type: Literal["receipt"]
    id: Identifier
    outcome: ActionOutcome
    reason: ActionReason | None = None
    text: str = Field(max_length=2048)


class Failure(Turn):
    type: Literal["error"]
    request: Identifier
    text: str = Field(max_length=2048)


incoming = TypeAdapter(
    Annotated[
        Control
        | AudioControl
        | Open
        | Cancel
        | Start
        | Resume
        | Prefill
        | Discard
        | Frame
        | Receipt
        | Failure,
        Field(discriminator="type"),
    ]
)
