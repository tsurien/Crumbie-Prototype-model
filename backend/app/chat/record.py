"""Record handler: extract -> validate -> auto-save or ask (FR-012, FR-018, FR-024~027, NFR-019).

The LLM only copies the user's words into RecordExtraction. Everything else is code:
dates are resolved in Asia/Seoul (core.dates_ko), the business rules decide what is missing,
and activities.service saves. Only the activity type (when unclear) and the date (when vague or
in the future) are asked; a missing date means the posting date, a missing time of day stays
empty (planning doc 3.1, FR-026). Health statements are not saved until step 9.
"""

import re
import uuid
from datetime import date, datetime, time
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from app.activities import service as activities
from app.activities.models import ACTIVITY_LABEL, ActivityType, DateSource, InputSource
from app.activities.schemas import clean_tags
from app.care import chat as health_chat
from app.chat.ai_schemas import RecordExtraction, RecordItem
from app.chat.context import ChatContext, HandlerResult
from app.chat.schemas import Card, CardAction, Ref
from app.core.dates_ko import (
    TIME_OF_DAY_LABEL,
    DateStatus,
    TimeOfDay,
    parse_clock,
    resolve_date,
    resolve_time_of_day,
    time_of_day_for_clock,
)
from app.core.timeutil import business_date
from app.photos import service as photos_service

PROMPT = "record_extract"
MAX_ITEMS = 5
MAX_ATTEMPTS = 2  # free-text answers that could not be understood before giving up

Field_ = Literal["type", "date"]


class Draft(BaseModel):
    """One activity waiting to be saved. Stored in conversations.pending_payload."""

    index: int
    type: str  # ActivityType value or "unclear"
    title: str = ""
    description: str = ""
    tags: list[str] = []
    date_expression: str | None = None
    occurred_on: date | None = None
    date_source: DateSource = DateSource.POSTING_DEFAULT
    date_problem: Literal["ambiguous", "future"] | None = None
    time_of_day: TimeOfDay | None = None
    clock: str | None = None


class Pending(BaseModel):
    source_message_id: uuid.UUID
    raw_text: str
    input_source: InputSource
    posted_at: datetime
    drafts: list[Draft]
    asking: Field_ = "type"
    attempts: int = 0
    # Photos sent with the message: linked to the first activity saved from it (FR-016).
    photo_ids: list[uuid.UUID] = []


# --- building drafts ----------------------------------------------------------------------


def _set_date(draft: Draft, resolved_on: date | None, status: DateStatus, today: date) -> None:
    draft.date_problem = None
    if status == DateStatus.AMBIGUOUS:
        draft.occurred_on, draft.date_problem = None, "ambiguous"
    elif status == DateStatus.OK and resolved_on is not None:
        draft.occurred_on, draft.date_source = resolved_on, DateSource.USER
        if resolved_on > today:
            draft.date_problem = "future"


def draft_from_item(item: RecordItem, index: int, today: date) -> Draft:
    clock = parse_clock(item.clock_time)
    time_of_day = time_of_day_for_clock(clock) if clock else None
    time_of_day = time_of_day or resolve_time_of_day(item.time_expression)
    draft = Draft(
        index=index,
        type=item.type,
        title=item.title.strip()[:30],
        description=item.description.strip()[:1000],
        tags=clean_tags(item.tags)[:5],
        date_expression=(item.date_expression or "").strip()[:100] or None,
        time_of_day=time_of_day,
        clock=clock.strftime("%H:%M") if clock else None,
    )
    if draft.date_expression:
        resolution = resolve_date(draft.date_expression, today)
        # Words the extractor copied but that hold no date ("그때") are treated as vague.
        status = (
            DateStatus.AMBIGUOUS if resolution.status == DateStatus.UNKNOWN else resolution.status
        )
        _set_date(draft, resolution.value, status, today)
    return draft


def problem(draft: Draft, today: date) -> Field_ | None:
    if draft.type == "unclear":
        return "type"
    if draft.date_problem or (draft.occurred_on and draft.occurred_on > today):
        return "date"
    return None


# --- saving -------------------------------------------------------------------------------


def _date_label(value: date) -> str:
    return f"{value.month}월 {value.day}일"


def _save(ctx: ChatContext, draft: Draft, pending: Pending) -> HandlerResult:
    activity_type = ActivityType(draft.type)
    tz = ZoneInfo(ctx.timezone)
    occurred_on = draft.occurred_on or business_date(pending.posted_at, ctx.timezone)
    date_source = draft.date_source if draft.occurred_on else DateSource.POSTING_DEFAULT
    occurred_at = None
    if draft.clock:
        clock = time.fromisoformat(draft.clock)
        occurred_at = datetime.combine(occurred_on, clock, tzinfo=tz)
    activity = activities.create_activity(
        ctx.db,
        activities.NewActivity(
            user_id=ctx.user_id,
            pet_id=ctx.pet.id,
            type=activity_type,
            occurred_on=occurred_on,
            date_source=date_source,
            posted_at=pending.posted_at,
            input_source=pending.input_source,
            title=draft.title,
            description=draft.description,
            raw_text=pending.raw_text,
            time_of_day=draft.time_of_day,
            occurred_at=occurred_at,
            tags=draft.tags,
            source_message_id=pending.source_message_id,
            item_index=draft.index,
        ),
        ctx.today,
    )
    linked = photos_service.attach_by_ids(ctx.db, ctx.user_id, pending.photo_ids, activity)
    pending.photo_ids = []  # only the first activity of a message gets the photos
    label = ACTIVITY_LABEL[activity_type]
    when = _date_label(occurred_on)
    if draft.time_of_day:
        when += " " + TIME_OF_DAY_LABEL[draft.time_of_day]
    line = f"{when} {label} 기록을 저장했어요."
    if date_source == DateSource.POSTING_DEFAULT:
        line += " 날짜를 말하지 않아 입력한 날로 저장했어요."
    card = Card(
        kind="saved",
        title=f"{label} 기록을 저장했어요",
        body=activity.title,
        refs=[
            Ref(type="activity", id=activity.id, date=occurred_on.isoformat()),
            *[Ref(type="photo", id=p.id, date=occurred_on.isoformat()) for p in linked],
        ],
        fields={
            "type": activity_type.value,
            "title": activity.title,
            "occurred_on": occurred_on.isoformat(),
            "date_source": date_source.value,
            "time_of_day": draft.time_of_day.value if draft.time_of_day else None,
            "tags": [t.tag for t in activity.tags],
            **({"photo_ids": [str(p.id) for p in linked]} if linked else {}),
        },
        actions=[
            CardAction(id="open", label="보기", kind="open"),
            CardAction(id="edit", label="수정", kind="edit"),
            CardAction(id="delete", label="삭제", kind="delete"),
        ],
    )
    return HandlerResult(lines=[line], cards=[card])


# --- questions ----------------------------------------------------------------------------

TYPE_CHOICES = [ActivityType.WALK, ActivityType.VET, ActivityType.GROOMING, ActivityType.OTHER]
CANCEL = CardAction(id="cancel", label="기록 안 함", kind="cancel")


def question_card(draft: Draft, field: Field_, retry: bool) -> Card:
    summary = draft.description or draft.title
    if field == "type":
        title = "어떤 활동이었나요?"
        body = f"'{summary}'을(를) 어떤 활동으로 기록할까요?" if summary else None
        actions = [
            CardAction(id=f"type:{t.value}", label=ACTIVITY_LABEL[t], kind="choice")
            for t in TYPE_CHOICES
        ]
    else:
        title = "언제 있었던 일인가요?"
        if draft.date_problem == "future" and draft.occurred_on:
            day = _date_label(draft.occurred_on)
            body = f"{day}은(는) 아직 오지 않은 날이에요. 날짜를 알려 주세요."
        else:
            expression = draft.date_expression or "날짜"
            body = f"'{expression}'이(가) 정확히 며칠인지 알려 주세요. 예: 12월 14일, 어제"
        actions = [
            CardAction(id="date:today", label="오늘", kind="choice"),
            CardAction(id="date:yesterday", label="어제", kind="choice"),
        ]
    if retry:
        body = "답을 이해하지 못했어요. " + (body or "버튼에서 골라 주세요.")
    return Card(
        kind="question",
        title=title,
        body=body,
        fields={"asking": field, "summary": summary},
        actions=[*actions, CANCEL],
    )


def pending_question(payload: dict[str, Any] | None) -> Card | None:
    if not payload:
        return None
    pending = Pending.model_validate(payload)
    return question_card(pending.drafts[0], pending.asking, pending.attempts > 0)


def allowed_actions(payload: dict[str, Any]) -> set[str]:
    card = pending_question(payload)
    return {a.id for a in card.actions} if card else set()


# --- flow ---------------------------------------------------------------------------------


def _advance(ctx: ChatContext, pending: Pending) -> HandlerResult:
    """Save every draft that is ready, in order, until one needs an answer."""
    result = HandlerResult()
    while pending.drafts:
        draft = pending.drafts[0]
        field = problem(draft, ctx.today)
        if field is not None:
            if field != pending.asking:
                pending.asking, pending.attempts = field, 0
            card = question_card(draft, field, pending.attempts > 0)
            result.lines.append(card.title)
            result.cards.append(card)
            result.pending = pending.model_dump(mode="json")
            return result
        result.extend(_save(ctx, draft, pending))
        pending.drafts.pop(0)
        pending.asking, pending.attempts = "type", 0
    return result


def handle_new(
    ctx: ChatContext, text: str, source_message_id: uuid.UUID, posted_at: datetime
) -> HandlerResult:
    if health_chat.is_neutering_only_statement(text):
        status = health_chat.neutering_status(text)
        assert status is not None  # guaranteed by is_neutering_only_statement
        return health_chat.update_neutering_profile(ctx, status)

    extraction = ctx.llm.generate_structured(
        PROMPT, text, RecordExtraction, tier="fast", variables={"pet_name": ctx.pet.name}
    ).value
    posted_on = business_date(posted_at, ctx.timezone)
    drafts = [
        draft_from_item(item, i, posted_on) for i, item in enumerate(extraction.items[:MAX_ITEMS])
    ]
    result = HandlerResult()
    neutered = health_chat.neutering_status(text)
    if not drafts and not extraction.health_mentioned and neutered is None:
        body = "어떤 활동이었는지 알려 주시면 기록할게요. 예: 오늘 아침에 산책했어"
        result.lines.append(body)
        result.cards.append(Card(kind="failed", title="기록할 활동을 찾지 못했어요", body=body))
        return result
    pending = Pending(
        source_message_id=source_message_id,
        raw_text=text,
        input_source=ctx.input_source,
        posted_at=posted_at,
        drafts=drafts,
        photo_ids=ctx.photo_ids,
    )
    result.extend(_advance(ctx, pending))
    if neutered is not None:
        result.extend(health_chat.update_neutering_profile(ctx, neutered))
    if extraction.health_mentioned and (neutered is None or health_chat.has_health_details(text)):
        result.extend(health_chat.handle(ctx, text, source_message_id))
    return result


_TYPE_WORDS = [
    (re.compile(r"산책|걷|walk", re.I), ActivityType.WALK),
    (re.compile(r"병원|진료|검진|접종|vet", re.I), ActivityType.VET),
    (re.compile(r"미용|털\s*깎|그루밍|grooming", re.I), ActivityType.GROOMING),
    (re.compile(r"기타|그\s*외|다른\s*거|other", re.I), ActivityType.OTHER),
]


def _type_from_text(text: str) -> ActivityType | None:
    hits = {value for pattern, value in _TYPE_WORDS if pattern.search(text)}
    return hits.pop() if len(hits) == 1 else None


def _apply_date(draft: Draft, text: str, today: date) -> bool:
    resolution = resolve_date(text, today)
    if resolution.status != DateStatus.OK:
        return False
    draft.date_expression = text.strip()[:100]
    _set_date(draft, resolution.value, resolution.status, today)
    tod = resolve_time_of_day(text)
    if tod and not draft.time_of_day:
        draft.time_of_day = tod
    return True


def _drop_current(ctx: ChatContext, pending: Pending, line: str, card: Card) -> HandlerResult:
    pending.drafts.pop(0)
    pending.asking, pending.attempts = "type", 0
    result = HandlerResult(lines=[line], cards=[card])
    result.extend(_advance(ctx, pending))
    return result


def handle_answer(
    ctx: ChatContext,
    payload: dict[str, Any],
    *,
    text: str | None = None,
    action_id: str | None = None,
) -> HandlerResult:
    """Apply the user's answer (button or free text) to the draft being asked about."""
    pending = Pending.model_validate(payload)
    draft = pending.drafts[0]

    if action_id == "cancel":
        body = "이 기록은 저장하지 않았어요."
        return _drop_current(
            ctx, pending, body, Card(kind="notice", title="기록하지 않았어요", body=body)
        )

    understood = False
    if action_id is not None:
        kind, _, value = action_id.partition(":")
        if kind == "type":
            draft.type, understood = ActivityType(value).value, True
        elif kind == "date":
            word = {"today": "오늘", "yesterday": "어제"}[value]
            understood = _apply_date(draft, word, ctx.today)
    elif text is not None:
        if pending.asking == "type":
            found = _type_from_text(text)
            if found is not None:
                draft.type, understood = found.value, True
        else:
            understood = _apply_date(draft, text, ctx.today)

    if understood:
        pending.attempts = 0
        return _advance(ctx, pending)

    pending.attempts += 1
    if pending.attempts >= MAX_ATTEMPTS:
        body = "답을 이해하지 못해 이 기록은 저장하지 않았어요. 처음부터 다시 말해 주세요."
        return _drop_current(
            ctx, pending, body, Card(kind="failed", title="저장하지 않았어요", body=body)
        )
    card = question_card(draft, pending.asking, retry=True)
    return HandlerResult(
        lines=[card.body or card.title], cards=[card], pending=pending.model_dump(mode="json")
    )
