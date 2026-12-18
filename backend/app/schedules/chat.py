"""Chat side of step 12: "다음 주 화요일 병원 예약 잡아줘" creates a schedule (FR-046, FR-047)."""

import logging
import re
import uuid
from datetime import date, datetime, timedelta

from app.ai.prompts import load_prompt
from app.chat.ai_schemas import ScheduleExtraction, ScheduleItem
from app.chat.context import ChatContext, HandlerResult
from app.chat.schemas import Card, CardAction, Ref
from app.core.dates_ko import DateStatus, resolve_date
from app.schedules import service
from app.schedules.rules import WEEKDAY_CODES, local_start
from app.schedules.schemas import ScheduleCreate

logger = logging.getLogger(__name__)
PROMPT = "schedule_extract"
MAX_ITEMS = 3
WEEKDAY_NAME = "월화수목금토일"
_PREFIXED = re.compile(r"(이번|다음|지난|저번)\s*주")
_BARE_WEEKDAY = re.compile(r"([월화수목금토일])요일")
_HAS_YEAR = re.compile(r"\d{4}")
_MONTH_DAY = re.compile(r"\d{1,2}\s*월\s*\d{1,2}\s*일")
ASK_DATE = "언제인지 알려 주세요. 예: 다음 주 화요일, 12월 20일, 내일"


def resolve_future(expression: str | None, today: date) -> date | None:
    """A day that is today or later, or None when the words do not name one clear day."""
    if not expression:
        return None
    bare = _BARE_WEEKDAY.search(expression)
    if bare and not _PREFIXED.search(expression):
        wanted = WEEKDAY_NAME.index(bare[1])
        return today + timedelta(days=(wanted - today.weekday()) % 7 or 7)
    found = resolve_date(expression, today)
    if found.status != DateStatus.OK or found.value is None:
        return None
    if found.value >= today:
        return found.value
    if _MONTH_DAY.search(expression) and not _HAS_YEAR.search(
        expression
    ):  # "1월 5일" said in December means next year
        try:
            return found.value.replace(year=found.value.year + 1)
        except ValueError:
            return None
    return None


def _rrule(item: ScheduleItem, start: date) -> str | None:
    if item.repeat_freq == "none":
        return None
    parts = [f"FREQ={item.repeat_freq.upper()}"]
    interval = min(max(item.repeat_interval, 1), 52)
    if interval > 1:
        parts.append(f"INTERVAL={interval}")
    if item.repeat_freq == "weekly" and item.repeat_weekdays:
        parts.append("BYDAY=" + ",".join(item.repeat_weekdays))
    return ";".join(parts)


def _start_date(item: ScheduleItem, today: date) -> date | None:
    start = resolve_future(item.date_expression, today)
    if start is not None:
        return start
    if item.date_expression is None and item.repeat_freq == "weekly" and item.repeat_weekdays:
        # "매주 토요일": begin with the next such day, today included.
        days = [WEEKDAY_CODES.index(d) for d in item.repeat_weekdays]
        return today + timedelta(days=min((d - today.weekday()) % 7 for d in days))
    if item.date_expression is None and item.repeat_freq == "daily":
        return today
    return None


def _clock(value: str | None) -> tuple[int, int] | None:
    match = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", value or "")
    return (int(match[1]), int(match[2])) if match else None


def _label(start: datetime, all_day: bool) -> str:
    text = f"{start.month}월 {start.day}일"
    if not all_day:
        hour = start.hour % 12 or 12
        text += f" {'오전' if start.hour < 12 else '오후'} {hour}시"
        if start.minute:
            text += f" {start.minute}분"
    return text


def handle(ctx: ChatContext, text: str, source_message_id: uuid.UUID) -> HandlerResult:
    try:
        found = ctx.llm.generate_structured(
            load_prompt(PROMPT),
            text,
            ScheduleExtraction,
            tier="fast",
            variables={
                "pet_name": ctx.pet.name,
                "today": ctx.today.isoformat(),
                "weekday": WEEKDAY_NAME[ctx.today.weekday()] + "요일",
            },
        ).value
    except Exception:
        logger.warning("schedule extraction failed")
        body = "일정을 읽지 못했어요. 잠시 뒤 다시 말씀해 주세요."
        return HandlerResult(
            lines=[body], cards=[Card(kind="failed", title="일정을 등록하지 못했어요", body=body)]
        )
    result = HandlerResult()
    for item in found.items[:MAX_ITEMS]:
        start_day = _start_date(item, ctx.today)
        title = item.title.strip()[:60]
        if start_day is None or not title:
            result.lines.append(ASK_DATE)
            result.cards.append(
                Card(kind="failed", title="일정을 등록하지 못했어요", body=ASK_DATE)
            )
            continue
        clock = _clock(item.clock_time)
        start = datetime(start_day.year, start_day.month, start_day.day, *(clock or (0, 0)))
        body = ScheduleCreate(
            title=title,
            type=item.type,
            starts_at=_aware(start),
            all_day=clock is None,
            rrule=_rrule(item, start_day),
        )
        row = service.create_schedule(
            ctx.db, ctx.user_id, ctx.pet.id, body, ctx.today, source_message_id
        )
        out = service.schedule_out(row)
        label = _label(local_start(row.starts_at, "Asia/Seoul"), row.all_day)
        line = f"{label} '{row.title}' 일정을 등록했어요." + (
            f" ({out.rrule_text} 반복)" if out.rrule_text else ""
        )
        result.lines.append(line)
        result.cards.append(
            Card(
                kind="saved",
                title="일정을 등록했어요",
                body=line,
                refs=[Ref(type="schedule", id=row.id, date=start_day.isoformat())],
                fields={"repeat": out.rrule_text, "all_day": row.all_day},
                actions=[CardAction(id="open", label="캘린더에서 보기", kind="open")],
            )
        )
    if not result.cards:
        body = "등록할 일정을 찾지 못했어요. 예: 다음 주 화요일 오후 3시에 병원 예약"
        return HandlerResult(
            lines=[body], cards=[Card(kind="failed", title="일정을 찾지 못했어요", body=body)]
        )
    return result


def _aware(naive: datetime) -> datetime:
    from zoneinfo import ZoneInfo

    return naive.replace(tzinfo=ZoneInfo("Asia/Seoul"))
