"""Chat requests for diary generation."""

import re
from datetime import date, timedelta
from urllib.parse import urlencode

from pydantic import BaseModel

from app.ai.providers import FakeProvider
from app.chat.context import ChatContext, HandlerResult
from app.chat.schemas import Card, CardAction, Ref
from app.diaries import service
from app.diaries.schemas import DiaryCreate


class RequestExtraction(BaseModel):
    period_start: str | None
    period_end: str | None
    topic: str


def _offline(text: str, today: date) -> RequestExtraction:
    monday = today - timedelta(days=today.weekday())
    if re.search(r"지난\s*주|저번\s*주", text):
        start, end = monday - timedelta(days=7), monday - timedelta(days=1)
    elif re.search(r"이번\s*주", text):
        start, end = monday, today
    elif "어제" in text:
        start = end = today - timedelta(days=1)
    elif "오늘" in text:
        start = end = today
    elif re.search(r"이번\s*달", text):
        start, end = today.replace(day=1), today
    elif re.search(r"지난\s*달|저번\s*달", text):
        end = today.replace(day=1) - timedelta(days=1)
        start = end.replace(day=1)
    else:
        dates = re.findall(r"\d{4}-\d{2}-\d{2}", text)
        return RequestExtraction(
            period_start=dates[0] if len(dates) >= 2 else None,
            period_end=dates[1] if len(dates) >= 2 else None,
            topic="",
        )
    cleaned = re.sub(
        r"지난\s*주|저번\s*주|이번\s*주|지난\s*달|저번\s*달|이번\s*달|어제|오늘", " ", text
    )
    cleaned = re.sub(
        r"다이어리|일기|일지|만들어\s*줘|만들어줘|써\s*줘|써줘|생성해\s*줘", " ", cleaned
    )
    return RequestExtraction(
        period_start=start.isoformat(),
        period_end=end.isoformat(),
        topic=" ".join(cleaned.split())[:100],
    )


def handle(ctx: ChatContext, text: str) -> HandlerResult:
    if isinstance(ctx.llm.provider, FakeProvider) and not ctx.llm.provider.queue:
        found = _offline(text, ctx.today)
    else:
        found = ctx.llm.generate_structured(
            "diary_request", text, RequestExtraction, variables={"today": ctx.today.isoformat()}
        ).value
    try:
        if not found.period_start or not found.period_end:
            raise ValueError("missing period")
        body = DiaryCreate(
            period_start=date.fromisoformat(found.period_start),
            period_end=date.fromisoformat(found.period_end),
            topic=found.topic[:100],
        )
    except ValueError:
        message = "기간을 알려 주세요. 예: 지난주 여행 다이어리 만들어줘"
        return HandlerResult(
            lines=[message],
            cards=[Card(kind="notice", title="다이어리 기간을 알려 주세요", body=message)],
        )
    out = service.start(ctx.db, ctx.user_id, ctx.pet.id, body)
    if out.status == "range_confirm":
        params = urlencode(
            {
                "from": body.period_start.isoformat(),
                "to": body.period_end.isoformat(),
                "topic": body.topic,
            }
        )
        message = f"기록 {out.record_count}건을 확인해야 해요. 범위를 확인한 뒤 생성해 주세요."
        return HandlerResult(
            lines=[message],
            cards=[
                Card(
                    kind="range_confirm",
                    title="다이어리 범위를 확인해 주세요",
                    body=message,
                    fields={"href": f"/diary/new?{params}"},
                )
            ],
        )
    if out.diary_id is None:
        raise RuntimeError("Diary job was not created")
    message = "다이어리 초안을 만들고 있어요. 완료되면 내용을 확인해 주세요."
    return HandlerResult(
        lines=[message],
        cards=[
            Card(
                kind="draft",
                title="다이어리 만들기",
                body=message,
                refs=[Ref(type="diary", id=out.diary_id)],
                actions=[CardAction(id="open", label="초안 확인하기", kind="open")],
            )
        ],
    )
