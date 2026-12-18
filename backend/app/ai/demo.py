"""Output model for the demo_extract prompt (connection check and eval example)."""

from typing import Literal

from pydantic import BaseModel, Field


class DemoExtraction(BaseModel):
    activity: Literal["walk", "vet", "grooming"] | None
    duration_minutes: int | None = Field(ge=0, le=1440)
    summary: str = Field(max_length=40)
