"""Idempotency-Key handling for write requests (DECISIONS.md D-18, NFR-013, NFR-029).

Flow for one request:
1. `begin()` records the key as "in progress" in its own committed transaction, or returns the
   stored response if the same key and body were already processed.
2. The caller does its work and calls `complete()` in the SAME transaction that saves the
   records, so the stored response and the records are committed together or not at all.
3. If the work fails, `abandon()` removes the key so the client can retry with the same key.
"""

import hashlib
import json
import re
import uuid
from datetime import datetime, timedelta
from typing import Annotated, Any

from fastapi import Header
from sqlalchemy import DateTime, Integer, String, UniqueConstraint, delete, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.core.errors import AppError
from app.core.models import Base, OwnedByUserMixin, TimestampMixin, UUIDPrimaryKeyMixin

KEY_TTL = timedelta(hours=24)
# A request still "in progress" after this long is treated as dead (worker crashed) and retried.
STALE_AFTER = timedelta(minutes=5)
_KEY_PATTERN = re.compile(r"^[A-Za-z0-9_\-]{8,100}$")


class IdempotencyKey(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByUserMixin, Base):
    __tablename__ = "idempotency_keys"
    __table_args__ = (UniqueConstraint("user_id", "key"),)

    key: Mapped[str] = mapped_column(String(100), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status_code: Mapped[int | None] = mapped_column(Integer)  # None while processing
    response_body: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def idempotency_header(
    idempotency_key: Annotated[
        str | None,
        Header(
            alias="Idempotency-Key",
            description="재시도해도 한 번만 처리되게 하는 요청 고유값 (UUID 권장). "
            "재시도할 때는 같은 값을 다시 보낸다.",
        ),
    ] = None,
) -> str:
    if idempotency_key is None or not idempotency_key.strip():
        raise AppError(400, "idempotency_key_required", "요청 식별값(Idempotency-Key)이 필요해요.")
    key = idempotency_key.strip()
    if not _KEY_PATTERN.match(key):
        raise AppError(
            400,
            "idempotency_key_invalid",
            "요청 식별값은 영문·숫자·-·_ 8~100자로 보내 주세요.",
        )
    return key


def request_hash(*parts: Any) -> str:
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class Replay(Exception):
    """The request was already processed; `body` is the stored response."""

    def __init__(self, status_code: int, body: dict[str, Any]) -> None:
        super().__init__("replay")
        self.status_code = status_code
        self.body = body


def begin(
    db: Session, user_id: uuid.UUID, key: str, req_hash: str, now: datetime
) -> IdempotencyKey:
    """Claim the key, or raise Replay / 409. Commits the claim."""
    existing = db.scalar(
        select(IdempotencyKey)
        .where(IdempotencyKey.user_id == user_id, IdempotencyKey.key == key)
        .with_for_update()
    )
    if existing is not None:
        stale = existing.status_code is None and existing.created_at <= now - STALE_AFTER
        if existing.expires_at <= now or stale:
            db.delete(existing)
            db.flush()
        elif existing.request_hash != req_hash:
            db.rollback()
            raise AppError(
                409,
                "idempotency_key_reused",
                "같은 요청 식별값으로 다른 내용을 보냈어요. 새 요청에는 새 값을 써 주세요.",
            )
        elif existing.status_code is None:
            db.rollback()
            raise AppError(
                409, "request_in_progress", "같은 요청을 처리하고 있어요. 잠시 후 확인해 주세요."
            )
        else:
            status_code, body = existing.status_code, existing.response_body or {}
            db.rollback()
            raise Replay(status_code, body)

    row = IdempotencyKey(
        user_id=user_id, key=key, request_hash=req_hash, expires_at=now + KEY_TTL, created_at=now
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:  # a concurrent request claimed the same key first
        db.rollback()
        raise AppError(
            409, "request_in_progress", "같은 요청을 처리하고 있어요. 잠시 후 확인해 주세요."
        ) from exc
    db.commit()
    return row


def complete(db: Session, row: IdempotencyKey, status_code: int, body: dict[str, Any]) -> None:
    """Store the response. Call inside the transaction that saves the records, then commit."""
    claimed = db.merge(row)
    claimed.status_code = status_code
    claimed.response_body = body


def abandon(db: Session, row: IdempotencyKey) -> None:
    """Release the key after a failure so the client can retry with the same key."""
    db.rollback()
    db.execute(delete(IdempotencyKey).where(IdempotencyKey.id == row.id))
    db.commit()


def purge_expired(db: Session, now: datetime) -> int:
    result = db.execute(delete(IdempotencyKey).where(IdempotencyKey.expires_at <= now))
    return result.rowcount or 0
