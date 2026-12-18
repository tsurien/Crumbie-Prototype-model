"""Photo search by chat (step 8, FR-062, FR-066).

Flow: the LLM turns the user's words into *edits* of the conversation's stored conditions
(PhotoSearchEdit); the server applies them (add / replace / remove / clear / reset), then a
deterministic SQL search runs (app/photos/search.py). The picture itself is never analysed.
The conditions and result ids are stored per conversation, so reopening restores them and a
new conversation starts empty.
"""

import json
import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.chat.ai_schemas import PhotoSearchEdit
from app.chat.context import ChatContext, HandlerResult
from app.chat.models import Conversation, PhotoSearchState
from app.chat.schemas import Card, CardAction, PhotoSearchOut, Ref
from app.photos.models import Photo
from app.photos.search import (
    MAX_RESULTS,
    SEARCHABLE_TYPES,
    SearchConditions,
    search_photos,
)

PROMPT = "photo_search"
TERM_MAX = 20  # same as the tag length limit
TERMS_MAX = 5
_WEEKDAYS = ["월요일", "화요일", "수요일", "목요일", "금요일", "토요일", "일요일"]

ASK_CONDITION = "어떤 사진을 찾을지 알려 주세요. 예: 작년 여름 바다 사진, 산책한 날 사진"
NO_RESULT = (
    "조건에 맞는 사진이 없어요. 사진 속 모습은 보지 않고 날짜·코멘트·태그·연결된 기록 설명만 "
    "찾아요. 조건을 바꿔 보세요."
)


def conditions_of(state: PhotoSearchState | None) -> SearchConditions:
    if state is None or not state.conditions:
        return SearchConditions()
    return SearchConditions.model_validate(state.conditions)


def is_searching(conversation: Conversation) -> bool:
    """True when this conversation already has photo-search conditions to refine."""
    return not conditions_of(conversation.photo_search).is_empty()


def _term(raw: str) -> str:
    return " ".join(raw.strip().lstrip("#").split())[:TERM_MAX]


def _same(a: str, b: str) -> bool:
    a, b = a.casefold(), b.casefold()
    return a == b or a in b or b in a


def _without(items: list[str], targets: list[str]) -> list[str]:
    wanted = [_term(t) for t in targets if _term(t)]
    return [i for i in items if not any(_same(i, w) for w in wanted)]


def _added(items: list[str], new: list[str]) -> list[str]:
    result = list(items)
    for raw in new:
        term = _term(raw)
        if term and term.casefold() not in {r.casefold() for r in result}:
            result.append(term)
    return result[:TERMS_MAX]


def _parse_day(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


def apply_edit(current: SearchConditions, edit: PhotoSearchEdit) -> SearchConditions:
    """Pure function: stored conditions + the LLM's edit -> new conditions."""
    base = SearchConditions() if edit.reset else current
    date_from, date_to = base.date_from, base.date_to
    keywords, types, tags = list(base.keywords), list(base.activity_types), list(base.tags)

    if "date" in edit.clear:
        date_from = date_to = None
    if "keywords" in edit.clear:
        keywords = []
    if "activity_types" in edit.clear:
        types = []
    if "tags" in edit.clear:
        tags = []

    keywords = _without(keywords, edit.remove_keywords)
    tags = _without(tags, edit.remove_tags)
    types = [t for t in types if t not in edit.remove_activity_types]

    keywords = _added(keywords, edit.add_keywords)
    tags = _added(tags, edit.add_tags)
    for kind in edit.add_activity_types:
        if kind in SEARCHABLE_TYPES and kind not in types:
            types.append(kind)

    new_from, new_to = _parse_day(edit.date_from), _parse_day(edit.date_to)
    if new_from or new_to:  # a new period replaces the old one
        if new_from and new_to and new_from > new_to:
            new_from, new_to = new_to, new_from
        date_from, date_to = new_from, new_to

    return SearchConditions(
        date_from=date_from, date_to=date_to, keywords=keywords, activity_types=types, tags=tags
    )


def existing_photo_ids(db: Session, user_id: uuid.UUID, ids: list[uuid.UUID]) -> list[uuid.UUID]:
    """Stored result ids minus photos deleted since (FR-062), in the stored order."""
    if not ids:
        return []
    alive = set(db.scalars(select(Photo.id).where(Photo.id.in_(ids), Photo.user_id == user_id)))
    return [i for i in ids if i in alive]


def state_out(db: Session, conversation: Conversation) -> PhotoSearchOut | None:
    """Last search of this conversation for the screen, or None when nothing was searched."""
    state = conversation.photo_search
    conditions = conditions_of(state)
    if state is None or conditions.is_empty():
        return None
    return PhotoSearchOut(
        conditions=conditions,
        summary=conditions.summary(),
        photo_ids=existing_photo_ids(db, conversation.user_id, list(state.result_photo_ids)),
    )


def _card(conditions: SearchConditions, photos: list[Photo]) -> Card:
    count = len(photos)
    if not photos:
        return Card(
            kind="search_result",
            title="찾는 사진이 없어요",
            body=conditions.summary(),
            fields={"count": 0, "conditions": conditions.model_dump(mode="json")},
        )
    return Card(
        kind="search_result",
        title=f"사진 {count}장을 찾았어요",
        body=conditions.summary(),
        refs=[Ref(type="photo", id=p.id, date=p.activity_date.isoformat()) for p in photos],
        fields={
            "count": count,
            "conditions": conditions.model_dump(mode="json"),
            "limited": count >= MAX_RESULTS,
        },
        actions=[CardAction(id="open", label="사진첩에서 보기", kind="open")],
    )


def handle(ctx: ChatContext, conversation: Conversation, text: str) -> HandlerResult:
    state = conversation.photo_search
    current = conditions_of(state)
    edit = ctx.llm.generate_structured(
        PROMPT,
        text,
        PhotoSearchEdit,
        tier="fast",
        variables={
            "pet_name": ctx.pet.name,
            "today": ctx.today.isoformat(),
            "weekday": _WEEKDAYS[ctx.today.weekday()],
            "current": json.dumps(current.model_dump(mode="json"), ensure_ascii=False),
        },
    ).value
    conditions = apply_edit(current, edit)

    photos = search_photos(ctx.db, ctx.user_id, ctx.pet.id, conditions)
    if state is None:
        state = PhotoSearchState(user_id=ctx.user_id)
        conversation.photo_search = state
    state.conditions = conditions.model_dump(mode="json")
    state.result_photo_ids = [p.id for p in photos]

    if conditions.is_empty():
        return HandlerResult(
            lines=[ASK_CONDITION],
            cards=[
                Card(
                    kind="notice",
                    title="어떤 사진을 찾을까요?",
                    body=ASK_CONDITION,
                    fields={"intent": "photo_search"},
                )
            ],
        )
    card = _card(conditions, photos)
    line = f"{card.title}. ({conditions.summary()})"
    lines = [line] if photos else [line, NO_RESULT]
    return HandlerResult(lines=lines, cards=[card])
