"""A review can guide Fast, but is never parsed as a desktop command."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    verdict: Literal["complete", "continue", "uncertain"]
    evidence: str = Field(min_length=1, max_length=2000)
    next_action_plan: str = Field(max_length=3000)

    @model_validator(mode="after")
    def check_plan(self) -> Self:
        if bool(self.next_action_plan) != (self.verdict == "continue"):
            raise ValueError("Only a continuation requires a plan")
        return self
