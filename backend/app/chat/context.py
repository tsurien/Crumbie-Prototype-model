"""Per-request context passed to intent handlers."""

import uuid
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.activities.models import InputSource
from app.ai.llm import LLMClient
from app.chat.schemas import Card
from app.pets.models import Pet


@dataclass
class ChatContext:
    db: Session
    llm: LLMClient
    user_id: uuid.UUID
    pet: Pet
    now: datetime
    today: date
    timezone: str
    input_source: InputSource
    photo_ids: list[uuid.UUID] = field(default_factory=list)  # sent with this message


@dataclass
class HandlerResult:
    """What a handler wants to say. `pending` set = ask a question and wait (state machine)."""

    lines: list[str] = field(default_factory=list)
    cards: list[Card] = field(default_factory=list)
    pending: dict | None = None

    def extend(self, other: "HandlerResult") -> None:
        self.lines.extend(other.lines)
        self.cards.extend(other.cards)
        if other.pending is not None:
            self.pending = other.pending
