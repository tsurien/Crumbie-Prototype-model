"""Conversations and messages (step 6). The conversation row holds the chat state machine.

D-06: a plain Python state machine. `state` + `pending_payload` live in the DB so restarts and
retries continue the same flow.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.models import (
    Base,
    OwnedByPetMixin,
    OwnedByUserMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)

TITLE_MAX = 60
CONTENT_MAX = 2000


class ConversationState(StrEnum):
    IDLE = "idle"
    AWAITING_CLARIFICATION = "awaiting_clarification"


class Role(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


def _in(values: type[StrEnum], column: str) -> str:
    return f"{column} IN ({', '.join(repr(m.value) for m in values)})"


class Conversation(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByPetMixin, Base):
    __tablename__ = "conversations"
    __table_args__ = (CheckConstraint(_in(ConversationState, "state"), name="state"),)

    title: Mapped[str] = mapped_column(String(TITLE_MAX), nullable=False, default="")
    state: Mapped[str] = mapped_column(
        String(40), nullable=False, default=ConversationState.IDLE, server_default="idle"
    )
    # Extraction draft while waiting for the user's answer (record handler, step 6).
    pending_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    photo_search: Mapped["PhotoSearchState | None"] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, uselist=False, lazy="selectin"
    )


class PhotoSearchState(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByUserMixin, Base):
    """Search conditions of one conversation, so follow-ups refine them (FR-062).

    `result_photo_ids` has no foreign key on purpose: deleted photos are dropped when read.
    """

    __tablename__ = "photo_search_states"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    conditions: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    result_photo_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list
    )


class Message(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByUserMixin, Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint(_in(Role, "role"), name="role"),
        CheckConstraint(
            "input_source IS NULL OR input_source IN ('text', 'voice')", name="input_source"
        ),
        Index("ix_messages_conversation_id_id", "conversation_id", "id"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(10), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    input_source: Mapped[str | None] = mapped_column(String(10))
    intent: Mapped[str | None] = mapped_column(String(200))
    # {"cards": [...]} for assistant messages (API_OUTLINE.md 2.6)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    attachments: Mapped[list["Attachment"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Attachment.created_at",
        lazy="selectin",
    )


class Attachment(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByUserMixin, Base):
    """A file sent with a message. Photos are album rows; documents arrive in step 9."""

    __tablename__ = "attachments"
    __table_args__ = (CheckConstraint("kind IN ('photo', 'document', 'audio')", name="kind"),)

    message_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    # Deleting a photo keeps the conversation: SET NULL ("삭제된 사진" in the UI).
    photo_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("photos.id", ondelete="SET NULL"), index=True
    )
    temp_document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # step 9
