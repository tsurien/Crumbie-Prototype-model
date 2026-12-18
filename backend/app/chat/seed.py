"""Demo chat history and activities for the mid-term demo (python -m app.scripts.seed).

Creates, for the demo account's pet, one conversation whose messages saved three activities
(walk yesterday evening, grooming 3 days ago, vet visit a week ago). Skipped if the demo
account already has any conversation.
"""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.activities import service as activities
from app.activities.models import ActivityType, DateSource
from app.auth.models import User
from app.auth.service import normalize_email
from app.chat.models import Conversation, Message, Role
from app.chat.schemas import Card, CardAction, Ref
from app.core.config import get_settings
from app.core.dates_ko import TimeOfDay
from app.core.models import utcnow
from app.core.timeutil import business_date
from app.pets.models import Pet

DEMO = [
    # (days ago, type, time of day, user text, title, tags)
    (
        7,
        ActivityType.VET,
        TimeOfDay.MORNING,
        "일주일 전 아침에 접종하러 병원 다녀왔어",
        "예방접종",
        [],
    ),
    (3, ActivityType.GROOMING, None, "3일 전에 미용했어. 동그래졌어", "미용", ["동그래짐"]),
    (
        1,
        ActivityType.WALK,
        TimeOfDay.EVENING,
        "어제 저녁에 공원에서 30분 산책했어",
        "공원 산책",
        ["공원"],
    ),
]


def seed_demo_chat(session: Session) -> int:
    settings = get_settings()
    user = session.scalar(
        select(User).where(User.login_email == normalize_email(settings.demo_user_email))
    )
    pet = user and session.scalar(select(Pet).where(Pet.user_id == user.id))
    if user is None or pet is None:
        return 0
    if session.scalar(select(Conversation.id).where(Conversation.user_id == user.id)):
        return 0

    now = utcnow()
    today = business_date(now, settings.business_timezone)
    conversation = Conversation(
        user_id=user.id, pet_id=pet.id, title=DEMO[-1][3][:30], last_message_at=now
    )
    session.add(conversation)
    session.flush()
    for offset, (days_ago, kind, time_of_day, text, title, tags) in enumerate(DEMO):
        posted_at = now - timedelta(minutes=10 * (len(DEMO) - offset))
        question = Message(
            user_id=user.id,
            conversation_id=conversation.id,
            role=Role.USER,
            content=text,
            input_source="text",
            intent="record",
            created_at=posted_at,
        )
        session.add(question)
        session.flush()
        occurred_on = today - timedelta(days=days_ago)
        activity = activities.create_activity(
            session,
            activities.NewActivity(
                user_id=user.id,
                pet_id=pet.id,
                type=kind,
                occurred_on=occurred_on,
                date_source=DateSource.USER,
                posted_at=posted_at,
                title=title,
                description=text,
                raw_text=text,
                time_of_day=time_of_day,
                tags=tags,
                source_message_id=question.id,
                item_index=0,
            ),
            today,
        )
        card = Card(
            kind="saved",
            title="기록을 저장했어요",
            body=title,
            refs=[Ref(type="activity", id=activity.id, date=occurred_on.isoformat())],
            fields={
                "type": kind.value,
                "title": title,
                "occurred_on": occurred_on.isoformat(),
                "date_source": "user",
                "time_of_day": time_of_day.value if time_of_day else None,
                "tags": tags,
            },
            actions=[
                CardAction(id="open", label="보기", kind="open"),
                CardAction(id="edit", label="수정", kind="edit"),
                CardAction(id="delete", label="삭제", kind="delete"),
            ],
        )
        session.add(
            Message(
                user_id=user.id,
                conversation_id=conversation.id,
                role=Role.ASSISTANT,
                content=f"{occurred_on.month}월 {occurred_on.day}일 기록을 저장했어요.",
                result={"cards": [card.model_dump(mode="json")]},
                created_at=posted_at + timedelta(seconds=2),
            )
        )
        session.flush()
    return 1 + len(DEMO)
