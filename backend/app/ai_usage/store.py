"""Database-backed usage store for the monthly budget (DECISIONS.md S5-02).

Uses its own short transaction: a usage row must persist even when the user's request
transaction rolls back, because the provider already charged for the call.
"""

from datetime import datetime

from sqlalchemy import func, select

from app.ai.budget import UsageEvent
from app.ai_usage.models import AIUsageEvent
from app.core.db import SessionFactory, get_engine


class DbUsageStore:
    def record(self, event: UsageEvent) -> None:
        with SessionFactory(bind=get_engine()) as session:
            session.add(
                AIUsageEvent(
                    prompt_ref=event.prompt_ref,
                    provider=event.provider,
                    model=event.model,
                    status=event.status,
                    input_tokens=event.usage.input_tokens,
                    output_tokens=event.usage.output_tokens,
                    latency_ms=event.latency_ms,
                    estimated_cost_usd=event.estimated_cost_usd,
                    request_id=event.request_id,
                )
            )
            session.commit()

    def tokens_used_since(self, since: datetime) -> int:
        with SessionFactory(bind=get_engine()) as session:
            total = session.scalar(
                select(
                    func.coalesce(
                        func.sum(AIUsageEvent.input_tokens + AIUsageEvent.output_tokens), 0
                    )
                ).where(AIUsageEvent.created_at >= since, AIUsageEvent.provider != "fake")
            )
            return int(total or 0)
