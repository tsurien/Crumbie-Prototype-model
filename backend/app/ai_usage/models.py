"""AI call accounting (step 5). No user id, no user text: only what a call cost."""

from sqlalchemy import Index, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AIUsageEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ai_usage_events"
    # Monthly budget sums tokens by created_at.
    __table_args__ = (Index("ix_ai_usage_events_created_at", "created_at"),)

    prompt_ref: Mapped[str] = mapped_column(String(100), nullable=False)
    provider: Mapped[str] = mapped_column(String(30), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Numeric(12, 6))
    request_id: Mapped[str | None] = mapped_column(String(128))
