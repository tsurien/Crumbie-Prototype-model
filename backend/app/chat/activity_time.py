"""Attach a time-only follow-up to the immediately preceding saved activity."""

import re
import uuid
from datetime import datetime, time
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.activities.models import Activity
from app.chat.context import ChatContext, HandlerResult
from app.chat.models import Conversation, Message, Role
from app.chat.schemas import Card, CardAction, Ref
from app.core.dates_ko import time_of_day_for_clock

_CLOCK = re.compile(
    r"^\s*(?:(?P<period>오전|오후|아침|저녁|밤|새벽)\s*)?"
    r"(?P<hour>\d{1,2})(?:시\s*(?:(?P<half>반)|(?P<minute>\d{1,2})\s*분)?|:(?P<colon>\d{2}))"
    r"\s*(?:쯤|경|에)?\s*(?:다녀왔(?:어|어요|습니다)|갔(?:어|어요|습니다)|"
    r"했(?:어|어요|습니다)|이에요|예요|이야|요)?[.!?]?\s*$"
)


class TimePending(BaseModel):
    kind: Literal["activity_time"] = "activity_time"
    activity_id: uuid.UUID
    hour: int = Field(ge=1, le=12)
    minute: int = Field(ge=0, le=59)
    attempts: int = 0


def is_pending(payload: dict[str, Any] | None) -> bool:
    return bool(payload and payload.get("kind") == "activity_time")


def _parse(text: str) -> tuple[int, int, str | None] | None:
    match = _CLOCK.fullmatch(text)
    if not match:
        return None
    hour = int(match["hour"])
    minute = 30 if match["half"] else int(match["minute"] or match["colon"] or 0)
    period = match["period"]
    if hour > 23 or minute > 59 or (period and not 1 <= hour <= 12):
        return None
    if period in ("오전", "아침", "새벽"):
        return hour % 12, minute, "explicit"
    if period in ("오후", "저녁", "밤"):
        return hour % 12 + 12, minute, "explicit"
    return hour, minute, "explicit" if hour == 0 or hour > 12 else None


def pending_question(payload: dict[str, Any]) -> Card:
    pending = TimePending.model_validate(payload)
    clock = f"{pending.hour}시" + (f" {pending.minute}분" if pending.minute else "")
    body = f"방금 저장한 기록의 {clock}은(는) 오전인가요, 오후인가요?"
    if pending.attempts:
        body = "이해하지 못했어요. " + body
    return Card(
        kind="question",
        title="기록한 시간이 오전인가요, 오후인가요?",
        body=body,
        fields={"asking": "activity_time"},
        actions=[
            CardAction(id="time:am", label="오전", kind="choice"),
            CardAction(id="time:pm", label="오후", kind="choice"),
            CardAction(id="cancel", label="시간 변경 안 함", kind="cancel"),
        ],
    )


def _activity(ctx: ChatContext, activity_id: uuid.UUID) -> Activity | None:
    return ctx.db.scalar(
        select(Activity)
        .where(
            Activity.id == activity_id,
            Activity.user_id == ctx.user_id,
            Activity.pet_id == ctx.pet.id,
        )
        .with_for_update()
    )


def _save(ctx: ChatContext, activity: Activity, hour: int, minute: int) -> HandlerResult:
    clock = time(hour, minute)
    activity.occurred_at = datetime.combine(
        activity.occurred_on, clock, tzinfo=ZoneInfo(ctx.timezone)
    )
    activity.time_of_day = time_of_day_for_clock(clock).value
    ctx.db.flush()
    shown_hour = hour % 12 or 12
    label = f"{'오전' if hour < 12 else '오후'} {shown_hour}시" + (f" {minute}분" if minute else "")
    line = "이전에 저장한 기록의 시간을 반영했어요."
    return HandlerResult(
        lines=[line],
        cards=[
            Card(
                kind="notice",
                title="기록 시간을 수정했어요",
                body=f"{activity.title}: {label}",
                refs=[Ref(type="activity", id=activity.id, date=activity.occurred_on.isoformat())],
            )
        ],
    )


def begin(ctx: ChatContext, conversation: Conversation, text: str) -> HandlerResult | None:
    parsed = _parse(text)
    if parsed is None:
        return None
    previous = ctx.db.scalar(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.user_id == ctx.user_id,
            Message.role == Role.ASSISTANT.value,
        )
        .order_by(Message.id.desc())
        .limit(1)
    )
    cards = (previous.result or {}).get("cards", []) if previous else []
    saved = [card for card in cards if card.get("kind") == "saved"]
    refs = [ref for card in saved for ref in card.get("refs", []) if ref.get("type") == "activity"]
    if not refs:
        return None
    if len(saved) != 1 or len(refs) != 1:
        body = "어느 기록의 시간인지 알려 주세요. 새 기록은 만들지 않았어요."
        return HandlerResult(
            lines=[body], cards=[Card(kind="notice", title="기록을 확인해 주세요", body=body)]
        )
    try:
        activity_id = uuid.UUID(str(refs[0]["id"]))
    except (KeyError, ValueError):
        return None
    activity = _activity(ctx, activity_id)
    if activity is None:
        body = "이전에 저장한 기록을 찾을 수 없어요. 기록을 확인해 주세요."
        return HandlerResult(
            lines=[body], cards=[Card(kind="notice", title="기록을 찾지 못했어요", body=body)]
        )
    if activity.occurred_at is not None:
        body = "이 기록에는 이미 시간이 있어요. 기록 수정 화면에서 바꿔 주세요."
        return HandlerResult(
            lines=[body], cards=[Card(kind="notice", title="시간을 확인해 주세요", body=body)]
        )
    hour, minute, explicit = parsed
    if explicit:
        return _save(ctx, activity, hour, minute)
    pending = TimePending(activity_id=activity.id, hour=hour, minute=minute)
    card = pending_question(pending.model_dump(mode="json"))
    return HandlerResult(lines=[card.title], cards=[card], pending=pending.model_dump(mode="json"))


def answer(
    ctx: ChatContext,
    payload: dict[str, Any],
    *,
    text: str | None = None,
    action_id: str | None = None,
) -> HandlerResult:
    pending = TimePending.model_validate(payload)
    if action_id == "cancel":
        body = "기록의 시간은 변경하지 않았어요."
        return HandlerResult(
            lines=[body], cards=[Card(kind="notice", title="시간 변경을 취소했어요", body=body)]
        )
    period = None
    hour, minute = pending.hour, pending.minute
    if action_id in ("time:am", "time:pm"):
        period = action_id.removeprefix("time:")
    elif text:
        parsed = _parse(text)
        if parsed and parsed[2]:
            hour, minute, _ = parsed
            period = "direct"
        elif bool(re.search(r"오전|아침|새벽", text)) != bool(re.search(r"오후|저녁|밤", text)):
            period = "am" if re.search(r"오전|아침|새벽", text) else "pm"
    if period:
        activity = _activity(ctx, pending.activity_id)
        if activity is None:
            body = "이전에 저장한 기록을 찾을 수 없어요."
            return HandlerResult(
                lines=[body], cards=[Card(kind="notice", title="기록을 찾지 못했어요", body=body)]
            )
        if activity.occurred_at is not None:
            body = "기록이 이미 바뀌었어요. 수정 화면에서 다시 확인해 주세요."
            return HandlerResult(
                lines=[body], cards=[Card(kind="notice", title="시간을 확인해 주세요", body=body)]
            )
        hour = hour if period == "direct" else hour % 12 + (12 if period == "pm" else 0)
        return _save(ctx, activity, hour, minute)
    pending.attempts += 1
    if pending.attempts >= 2:
        body = "답을 이해하지 못해 기록의 시간을 바꾸지 않았어요."
        return HandlerResult(
            lines=[body], cards=[Card(kind="notice", title="시간을 변경하지 않았어요", body=body)]
        )
    card = pending_question(pending.model_dump(mode="json"))
    return HandlerResult(lines=[card.title], cards=[card], pending=pending.model_dump(mode="json"))
