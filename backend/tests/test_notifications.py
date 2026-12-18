"""Step 13: scheduled inbox and email delivery safety."""

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.core.mail import MailDeliveryError, MemoryMailer
from app.notifications import service
from app.notifications.models import Notification, OutboundEmail
from app.pets.models import Pet
from app.schedules.models import Schedule, ScheduleOccurrence
from tests.auth_helpers import bearer, signup
from tests.chat_helpers import register_pet

MORNING = datetime.fromisoformat("2030-01-02T06:00:00+09:00").astimezone(UTC)


def setup_occurrence(client: TestClient, db: Session, *, all_day: bool = False):
    owner = signup(client)
    headers = bearer(owner["access_token"])
    pet_id = register_pet(client, headers)
    user = db.get(User, uuid.UUID(owner["user"]["id"]))
    start = datetime.fromisoformat(
        "2030-01-02T00:00:00+09:00" if all_day else "2030-01-02T15:00:00+09:00"
    )
    schedule = Schedule(
        user_id=user.id,
        pet_id=uuid.UUID(pet_id),
        title="개인 일정 제목",
        type="vet",
        starts_at=start,
        all_day=all_day,
        timezone="Asia/Seoul",
        generated_until=date(2030, 1, 2),
    )
    db.add(schedule)
    db.flush()
    occurrence = ScheduleOccurrence(
        user_id=user.id,
        pet_id=uuid.UUID(pet_id),
        schedule_id=schedule.id,
        starts_at=start,
        original_start=start,
        status="planned",
    )
    db.add(occurrence)
    db.commit()
    return headers, user, occurrence


def test_default_morning_and_unverified_inbox_once(
    client: TestClient, db_session: Session, mailer: MemoryMailer
):
    headers, user, _ = setup_occurrence(client, db_session, all_day=True)
    user.notification_email = "recipient@example.com"
    db_session.commit()
    assert service.create_due(db_session, MORNING - timedelta(seconds=1)) == 0
    assert service.create_due(db_session, MORNING) == 1
    assert service.create_due(db_session, MORNING + timedelta(minutes=1)) == 0
    assert not service.process_one_email(db_session, mailer, MORNING)
    assert mailer.outbox == []
    inbox = client.get("/api/v1/notifications", headers=headers)
    assert inbox.status_code == 200
    assert len(inbox.json()["items"]) == 1
    assert inbox.json()["items"][0]["email_status"] == "none"
    assert client.get("/api/v1/notifications/unread-count", headers=headers).json()["count"] == 1


def test_verified_mail_has_no_personal_schedule_details(
    client: TestClient, db_session: Session, mailer: MemoryMailer
):
    _, user, _ = setup_occurrence(client, db_session)
    user.notification_email = "recipient@example.com"
    user.notification_email_verified_at = MORNING
    db_session.commit()
    assert service.create_due(db_session, MORNING) == 1
    assert service.process_one_email(db_session, mailer, MORNING)
    assert len(mailer.outbox) == 1
    assert mailer.outbox[0].to == "recipient@example.com"
    assert "개인 일정 제목" not in mailer.outbox[0].text
    assert db_session.scalar(select(OutboundEmail.status)) == "sent"


def test_disabled_or_changed_address_cancels_pending(
    client: TestClient, db_session: Session, mailer: MemoryMailer
):
    _, user, _ = setup_occurrence(client, db_session)
    user.notification_email = "recipient@example.com"
    user.notification_email_verified_at = MORNING
    db_session.commit()
    service.create_due(db_session, MORNING)
    user.notification_email = "different@example.com"
    db_session.commit()
    assert service.process_one_email(db_session, mailer, MORNING)
    assert mailer.outbox == []
    assert db_session.scalar(select(OutboundEmail.status)) == "cancelled"


def test_changed_occurrence_cancels_pending(
    client: TestClient, db_session: Session, mailer: MemoryMailer
):
    _, user, occurrence = setup_occurrence(client, db_session)
    user.notification_email = "recipient@example.com"
    user.notification_email_verified_at = MORNING
    db_session.commit()
    service.create_due(db_session, MORNING)
    occurrence.status = "skipped"
    db_session.commit()
    service.process_one_email(db_session, mailer, MORNING)
    assert not mailer.outbox
    assert db_session.scalar(select(OutboundEmail.status)) == "cancelled"


def test_inbox_is_owned_and_readable(client: TestClient, db_session: Session):
    headers, _, _ = setup_occurrence(client, db_session)
    service.create_due(db_session, MORNING)
    item = client.get("/api/v1/notifications", headers=headers).json()["items"][0]
    other = bearer(signup(client, email="other@example.com")["access_token"])
    assert client.get("/api/v1/notifications", headers=other).json()["items"] == []
    assert client.post(f"/api/v1/notifications/{item['id']}/read", headers=other).status_code == 404
    assert client.post(f"/api/v1/notifications/{item['id']}/read", headers=headers).json()[
        "read_at"
    ]
    assert client.get("/api/v1/notifications/unread-count", headers=headers).json()["count"] == 0
    assert client.post("/api/v1/notifications/read-all", headers=headers).status_code == 204
    assert client.get("/api/v1/notifications?cursor=bad", headers=headers).status_code == 400
    client.cookies.clear()
    assert client.get("/api/v1/notifications").status_code == 401


def test_preferences_validate_and_change_due_time(client: TestClient, db_session: Session):
    headers, _, _ = setup_occurrence(client, db_session)
    assert (
        client.get("/api/v1/notification-settings", headers=headers).json()["default_reminder"]
        == "06:00"
    )
    payload = {"default_reminder": "06:00", "email_enabled": False}
    assert (
        client.put("/api/v1/notification-settings", headers=headers, json=payload).json() == payload
    )
    assert (
        client.put(
            "/api/v1/notification-settings",
            headers=headers,
            json={**payload, "default_reminder": "08:30"},
        ).status_code
        == 422
    )
    assert service.create_due(db_session, MORNING) == 1
    assert service.create_due(db_session, MORNING + timedelta(hours=2, minutes=30)) == 0
    assert db_session.scalar(select(Notification)) is not None


class FailingMailer:
    def send(self, message):
        raise MailDeliveryError("temporary")


def test_retry_is_bounded(client: TestClient, db_session: Session):
    _, user, _ = setup_occurrence(client, db_session)
    user.notification_email = "recipient@example.com"
    user.notification_email_verified_at = MORNING
    db_session.commit()
    service.create_due(db_session, MORNING)
    for minutes in (0, 1, 6, 36):
        assert service.process_one_email(
            db_session, FailingMailer(), MORNING + timedelta(minutes=minutes)
        )
    row = db_session.scalar(select(OutboundEmail))
    assert row.status == "failed"
    assert row.attempts == 4


def test_disabled_email_still_creates_in_app(
    client: TestClient, db_session: Session, mailer: MemoryMailer
):
    headers, user, _ = setup_occurrence(client, db_session)
    user.notification_email = "recipient@example.com"
    user.notification_email_verified_at = MORNING
    db_session.commit()
    assert (
        client.put(
            "/api/v1/notification-settings",
            headers=headers,
            json={"default_reminder": "06:00", "email_enabled": False},
        ).status_code
        == 200
    )
    assert service.create_due(db_session, MORNING) == 1
    assert not service.process_one_email(db_session, mailer, MORNING)
    assert not mailer.outbox


def test_moving_occurrence_to_another_day_creates_another_reminder(
    client: TestClient, db_session: Session
):
    _, _, occurrence = setup_occurrence(client, db_session)
    assert service.create_due(db_session, MORNING) == 1
    occurrence.starts_at += timedelta(days=1)
    db_session.commit()
    assert service.create_due(db_session, MORNING + timedelta(days=1)) == 1
    assert len(db_session.scalars(select(Notification)).all()) == 2


def test_schedule_reminder_is_fixed_at_0600_and_links_to_event_date(
    client: TestClient, db_session: Session
):
    headers, _, occurrence = setup_occurrence(client, db_session)
    schedule = db_session.get(Schedule, occurrence.schedule_id)
    schedule.reminder_offset_minutes = 24 * 60
    db_session.commit()
    due = datetime.combine(occurrence.starts_at.astimezone(service.TZ).date(), time(6, 0), service.TZ)
    assert service.create_due(db_session, due - timedelta(seconds=1)) == 0
    assert service.create_due(db_session, due) == 1
    item = client.get("/api/v1/notifications", headers=headers).json()["items"][0]
    assert item["target"]["date"] == "2030-01-02"
    assert service.create_due(db_session, MORNING) == 0


def test_two_workers_do_not_duplicate_notification_or_email(db_engine: Engine):
    mailer = MemoryMailer()
    user_id = None
    try:
        with Session(db_engine, expire_on_commit=False) as db:
            user = User(
                notification_email="recipient@example.com", notification_email_verified_at=MORNING
            )
            db.add(user)
            db.flush()
            user_id = user.id
            pet = Pet(
                user_id=user.id,
                name="모카",
                species="cat",
                age_value=2,
                age_unit="year",
                age_reference_date=date(2030, 1, 1),
            )
            db.add(pet)
            db.flush()
            start = MORNING + timedelta(hours=9)
            schedule = Schedule(
                user_id=user.id,
                pet_id=pet.id,
                title="병원",
                type="vet",
                starts_at=start,
                all_day=False,
                timezone="Asia/Seoul",
                generated_until=date(2030, 1, 2),
            )
            db.add(schedule)
            db.flush()
            db.add(
                ScheduleOccurrence(
                    user_id=user.id,
                    pet_id=pet.id,
                    schedule_id=schedule.id,
                    starts_at=start,
                    original_start=start,
                    status="planned",
                )
            )
            db.commit()

        def simultaneous(action):
            barrier = threading.Barrier(2)

            def worker():
                with Session(db_engine, expire_on_commit=False) as db:
                    barrier.wait(timeout=5)
                    return action(db)

            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(worker) for _ in range(2)]
                return [future.result(timeout=10) for future in futures]

        assert sum(simultaneous(lambda db: service.create_due(db, MORNING))) == 1
        assert sum(simultaneous(lambda db: service.process_one_email(db, mailer, MORNING))) == 1
        assert len(mailer.outbox) == 1
        with Session(db_engine) as db:
            assert (
                len(db.scalars(select(Notification).where(Notification.user_id == user_id)).all())
                == 1
            )
            assert (
                db.scalar(select(OutboundEmail.status).where(OutboundEmail.user_id == user_id))
                == "sent"
            )
    finally:
        if user_id is not None:
            with Session(db_engine) as db:
                user = db.get(User, user_id)
                if user:
                    db.delete(user)
                    db.commit()
