"""Inbox operations and the durable schedule/email worker."""

import hashlib
import uuid
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.auth.models import User, UserStatus
from app.core.errors import AppError
from app.core.mail import EmailMessage, MailDeliveryError, Mailer
from app.core.models import utcnow
from app.core.pagination import decode_cursor, encode_cursor
from app.core.security import get_owned_or_404
from app.notifications.models import Notification, NotificationSetting, OutboundEmail
from app.notifications.schemas import NotificationOut, NotificationPage, SettingsOut, Target
from app.schedules import service as schedules
from app.schedules.models import OccurrenceStatus, Schedule, ScheduleOccurrence

TZ = ZoneInfo("Asia/Seoul")
DEFAULT_REMINDER = "06:00"
RETRY_MINUTES = (1, 5, 30)


def _fingerprint(email: str) -> str:
    return hashlib.sha256(email.strip().lower().encode()).hexdigest()


def _settings(db: Session, user_id: uuid.UUID) -> NotificationSetting | None:
    return db.scalar(select(NotificationSetting).where(NotificationSetting.user_id == user_id))


def get_settings(db: Session, user_id: uuid.UUID) -> SettingsOut:
    row = _settings(db, user_id)
    if row is None:
        return SettingsOut(default_reminder=DEFAULT_REMINDER, email_enabled=True)
    return SettingsOut(default_reminder=DEFAULT_REMINDER, email_enabled=row.email_enabled)


def save_settings(db: Session, user_id: uuid.UUID, body: SettingsOut) -> SettingsOut:
    # Serialize preference changes with mail delivery for this account.
    db.execute(select(User.id).where(User.id == user_id).with_for_update()).one()
    row = _settings(db, user_id)
    if row is None:
        row = NotificationSetting(user_id=user_id)
        db.add(row)
    row.default_reminder = DEFAULT_REMINDER
    row.email_enabled = body.email_enabled
    db.commit()
    return body


def _out(row: Notification, email_status: str | None) -> NotificationOut:
    return NotificationOut(
        id=row.id,
        title=row.title,
        body=row.body,
        notify_at=row.notify_at,
        read_at=row.read_at,
        email_status=email_status or "none",  # type: ignore[arg-type]
        target=Target(type=row.target_type, id=row.target_id, date=row.target_date),  # type: ignore[arg-type]
    )


def list_notifications(
    db: Session, user_id: uuid.UUID, limit: int, cursor: str | None
) -> NotificationPage:
    stmt = (
        select(Notification, OutboundEmail.status)
        .outerjoin(OutboundEmail, OutboundEmail.notification_id == Notification.id)
        .where(Notification.user_id == user_id)
    )
    if cursor:
        parts = decode_cursor(cursor, 2)
        try:
            stamp, ident = datetime.fromisoformat(parts[0]), uuid.UUID(parts[1])
            if stamp.tzinfo is None:
                raise ValueError("cursor timestamp needs timezone")
        except ValueError as exc:
            raise AppError(400, "invalid_cursor", "목록 위치 값이 올바르지 않아요.") from exc
        stmt = stmt.where(tuple_(Notification.notify_at, Notification.id) < (stamp, ident))
    rows = db.execute(
        stmt.order_by(Notification.notify_at.desc(), Notification.id.desc()).limit(limit + 1)
    ).all()
    more = len(rows) > limit
    page = rows[:limit]
    next_cursor = encode_cursor(page[-1][0].notify_at.isoformat(), page[-1][0].id) if more else None
    return NotificationPage(
        items=[_out(row, status) for row, status in page], next_cursor=next_cursor
    )


def unread_count(db: Session, user_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == user_id, Notification.read_at.is_(None))
        )
        or 0
    )


def mark_read(db: Session, user_id: uuid.UUID, notification_id: uuid.UUID) -> NotificationOut:
    row = get_owned_or_404(db, Notification, notification_id, user_id)
    if row.read_at is None:
        row.read_at = utcnow()
    db.commit()
    email_status = db.scalar(
        select(OutboundEmail.status).where(OutboundEmail.notification_id == row.id)
    )
    return _out(row, email_status)


def mark_all_read(db: Session, user_id: uuid.UUID) -> None:
    db.execute(
        update(Notification)
        .where(Notification.user_id == user_id, Notification.read_at.is_(None))
        .values(read_at=utcnow())
    )
    db.commit()


def record_guidance(
    db: Session, user_id: uuid.UUID, event_id: uuid.UUID, message_id: uuid.UUID
) -> None:
    """An inserted food-warning event yields exactly one in-app warning, never an email."""
    db.execute(
        insert(Notification)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            guidance_event_id=event_id,
            title="음식 섭취 안내를 확인해 주세요",
            body="챗봇의 음식 섭취 안내를 확인하고, 걱정되면 동물병원에 문의해 주세요.",
            notify_at=utcnow(),
            target_type="message",
            target_id=message_id,
        )
        .on_conflict_do_nothing(index_elements=["guidance_event_id"])
    )


def extend_recurrences(db: Session, now: datetime) -> None:
    today = now.astimezone(TZ).date()
    horizon = today + timedelta(days=schedules.WINDOW_DAYS)
    rows = db.scalars(
        select(Schedule)
        .where(Schedule.rrule.is_not(None), Schedule.generated_until < horizon)
        .with_for_update(skip_locked=True)
        .limit(100)
    ).all()
    for schedule in rows:
        schedules.generate(db, schedule, horizon, today)
    db.commit()


def create_due(db: Session, now: datetime) -> int:
    """Create one reminder per scheduled day at 06:00 Asia/Seoul."""
    local_now = now.astimezone(TZ)
    today = local_now.date()
    day_start = datetime.combine(today, time.min, TZ)
    day_end = day_start + timedelta(days=1)
    rows = db.execute(
        select(ScheduleOccurrence, Schedule, User, NotificationSetting)
        .join(Schedule, Schedule.id == ScheduleOccurrence.schedule_id)
        .join(User, User.id == ScheduleOccurrence.user_id)
        .outerjoin(NotificationSetting, NotificationSetting.user_id == User.id)
        .where(
            ScheduleOccurrence.starts_at >= day_start,
            ScheduleOccurrence.starts_at < day_end,
            ScheduleOccurrence.status == OccurrenceStatus.PLANNED.value,
            User.status == UserStatus.ACTIVE.value,
        )
        .with_for_update(of=ScheduleOccurrence, skip_locked=True)
    ).all()
    created = 0
    for occurrence, schedule, user, setting in rows:
        event_date = occurrence.starts_at.astimezone(TZ).date()
        due_at = datetime.combine(event_date, time(6, 0), TZ)
        if local_now < due_at:
            continue
        identifier = uuid.uuid4()
        inserted = db.execute(
            insert(Notification)
            .values(
                id=identifier,
                user_id=user.id,
                occurrence_id=occurrence.id,
                title=occurrence.title_override or schedule.title,
                body="예정된 일정이 있어요.",
                notify_at=now,
                target_type="occurrence",
                target_id=occurrence.id,
                target_date=event_date,
            )
            .on_conflict_do_nothing(index_elements=["occurrence_id", "target_date"])
            .returning(Notification.id)
        ).scalar_one_or_none()
        if inserted is None:
            continue
        created += 1
        if (
            user.notification_email
            and user.notification_email_verified_at
            and (setting is None or setting.email_enabled)
        ):
            db.add(
                OutboundEmail(
                    user_id=user.id,
                    notification_id=identifier,
                    recipient_hash=_fingerprint(user.notification_email),
                    occurrence_start=occurrence.starts_at,
                    status="pending",
                    attempts=0,
                    next_attempt_at=now,
                )
            )
    db.commit()
    return created


def process_one_email(db: Session, mailer: Mailer, now: datetime) -> bool:
    """Lock one queue item; recheck consent and schedule just before delivery."""
    row = db.scalar(
        select(OutboundEmail)
        .where(OutboundEmail.status == "pending", OutboundEmail.next_attempt_at <= now)
        .order_by(OutboundEmail.next_attempt_at, OutboundEmail.id)
        .with_for_update(skip_locked=True)
        .limit(1)
    )
    if row is None:
        db.rollback()
        return False
    user = db.scalar(select(User).where(User.id == row.user_id).with_for_update())
    setting = _settings(db, row.user_id)
    notification = db.get(Notification, row.notification_id)
    occurrence = (
        db.get(ScheduleOccurrence, notification.occurrence_id, with_for_update=True)
        if notification and notification.occurrence_id
        else None
    )
    valid = bool(
        user
        and user.status == UserStatus.ACTIVE.value
        and user.notification_email
        and user.notification_email_verified_at
        and _fingerprint(user.notification_email) == row.recipient_hash
        and (setting is None or setting.email_enabled)
        and occurrence
        and occurrence.status == OccurrenceStatus.PLANNED.value
        and occurrence.starts_at == row.occurrence_start
    )
    if not valid:
        row.status = "cancelled"
    else:
        assert user is not None and user.notification_email is not None  # noqa: S101
        row.attempts += 1
        try:
            mailer.send(
                EmailMessage(
                    to=user.notification_email,
                    subject="[크럼비] 확인할 일정이 있어요",
                    text="크럼비에 확인할 일정이 있어요. 앱의 알림함에서 확인해 주세요.",
                )
            )
        except MailDeliveryError:
            if row.attempts > len(RETRY_MINUTES):
                row.status = "failed"
            else:
                row.next_attempt_at = now + timedelta(minutes=RETRY_MINUTES[row.attempts - 1])
        else:
            row.status = "sent"
    db.commit()
    return True


def run_once(db: Session, mailer: Mailer, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    extend_recurrences(db, now)
    created = create_due(db, now)
    for _ in range(100):
        if not process_one_email(db, mailer, now):
            break
    return created
