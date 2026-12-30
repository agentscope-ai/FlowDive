"""Inputs for private jobs. The host supplies the invocation grant."""

from typing import Literal

from pydantic import Field
from reme_app import Request


class ReadMaterial(Request):
    grant: str
    path: str = Field(description="history.md or the exact relative materials/ link")
    offset: int = Field(default=0, ge=0, description="Character offset for paged text")


class Manage(Request):
    grant: str
    action: Literal["list", "cancel", "update"]
    task_id: str = ""
    revision: int | None = Field(default=None, ge=1)
    subject: str = Field(default="", description="Unique task name fragment quoted verbatim from the user")
