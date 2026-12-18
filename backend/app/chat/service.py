"""Chat state machine (D-06, ARCHITECTURE.md 4장).

POST message:  idle -> classify intents -> route (record handler, or "coming soon" notices)
               awaiting_clarification -> the text answers the pending question (no LLM call)
POST action:   awaiting_clarification -> button answer / cancel

Every write runs under an Idempotency-Key. The user message, assistant message, saved records
and the stored response are committed in one transaction; on any failure nothing is kept and
the key is released, so the client can retry with the same key (NFR-013, NFR-029).
"""

import logging
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, object_session

from app.activities.models import InputSource
from app.ai.llm import LLMClient
from app.care import chat as health_chat
from app.chat import activity_time, notices, photo_search, rag, record
from app.chat.ai_schemas import INTENTS, IntentResult
from app.chat.context import ChatContext, HandlerResult
from app.chat.models import (
    TITLE_MAX,
    Attachment,
    Conversation,
    ConversationState,
    Message,
    Role,
)
from app.chat.schemas import (
    ActionCreate,
    Card,
    CardAction,
    ChatReply,
    ConversationCreated,
    ConversationList,
    ConversationOut,
    ConversationSummary,
    ConversationUpdate,
    MessageCreate,
    MessageList,
    MessageOut,
    Ref,
    Welcome,
)
from app.core import idempotency
from app.core.config import Settings
from app.core.errors import AppError
from app.core.models import utcnow
from app.core.pagination import decode_cursor, encode_cursor
from app.core.security import get_owned_or_404
from app.core.timeutil import business_date
from app.diaries import chat as diary_chat
from app.pets import service as pets_service
from app.pets.models import Pet
from app.photos import service as photos_service
from app.photos.models import Photo
from app.schedules import chat as schedule_chat

logger = logging.getLogger(__name__)

INTENT_PROMPT = "intent_classify"


# --- conversations ------------------------------------------------------------------------


def _pet_of(db: Session, user_id: uuid.UUID) -> Pet:
    pet_id = pets_service.pet_id_of(db, user_id)
    if pet_id is None:
        raise AppError(409, "pet_required", "반려동물을 먼저 등록해 주세요.")
    return pets_service.get_pet(db, user_id, pet_id)


def _pending_question(payload: dict[str, Any] | None) -> Card | None:
    if activity_time.is_pending(payload):
        assert payload is not None  # noqa: S101
        return activity_time.pending_question(payload)
    return record.pending_question(payload)


def _allowed_actions(payload: dict[str, Any]) -> set[str]:
    card = _pending_question(payload)
    return {action.id for action in card.actions} if card else set()


def _answer_pending(
    ctx: ChatContext,
    payload: dict[str, Any],
    *,
    text: str | None = None,
    action_id: str | None = None,
) -> HandlerResult:
    if activity_time.is_pending(payload):
        return activity_time.answer(ctx, payload, text=text, action_id=action_id)
    return record.handle_answer(ctx, payload, text=text, action_id=action_id)


def conversation_out(conversation: Conversation) -> ConversationOut:
    db = object_session(conversation)
    return ConversationOut(
        id=conversation.id,
        pet_id=conversation.pet_id,
        title=conversation.title,
        state=ConversationState(conversation.state),
        pending_question=_pending_question(conversation.pending_payload),
        photo_search=photo_search.state_out(db, conversation) if db is not None else None,
        created_at=conversation.created_at,
        last_message_at=conversation.last_message_at,
    )


def create_conversation(db: Session, user_id: uuid.UUID) -> ConversationCreated:
    pet = _pet_of(db, user_id)
    conversation = Conversation(user_id=user_id, pet_id=pet.id, title="")
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return ConversationCreated(
        **conversation_out(conversation).model_dump(),
        welcome=Welcome(message=notices.WELCOME, examples=notices.EXAMPLES),
    )


def get_conversation(db: Session, user_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation:
    return get_owned_or_404(db, Conversation, conversation_id, user_id)


def list_conversations(
    db: Session, user_id: uuid.UUID, limit: int, cursor: str | None
) -> ConversationList:
    """Past conversations, most recently used first. Empty (never used) ones are hidden."""
    query = select(Conversation).where(
        Conversation.user_id == user_id, Conversation.last_message_at.is_not(None)
    )
    if cursor:
        raw_time, raw_id = decode_cursor(cursor, 2)
        try:
            last_time, last_id = datetime.fromisoformat(raw_time), uuid.UUID(raw_id)
        except ValueError as exc:
            raise AppError(400, "invalid_cursor", "목록 위치 값이 올바르지 않아요.") from exc
        query = query.where(
            or_(
                Conversation.last_message_at < last_time,
                and_(Conversation.last_message_at == last_time, Conversation.id < last_id),
            )
        )
    rows = list(
        db.scalars(
            query.order_by(Conversation.last_message_at.desc(), Conversation.id.desc()).limit(
                limit + 1
            )
        )
    )
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        last = rows[-1]
        assert last.last_message_at is not None  # noqa: S101 (filtered above)
        next_cursor = encode_cursor(last.last_message_at.isoformat(), last.id)
    items = [
        ConversationSummary(
            id=c.id,
            title=c.title,
            created_at=c.created_at,
            last_message_at=c.last_message_at,  # type: ignore[arg-type]
        )
        for c in rows
    ]
    return ConversationList(items=items, next_cursor=next_cursor)


def rename_conversation(
    db: Session, user_id: uuid.UUID, conversation_id: uuid.UUID, body: ConversationUpdate
) -> ConversationOut:
    conversation = get_conversation(db, user_id, conversation_id)
    conversation.title = body.title
    db.commit()
    db.refresh(conversation)
    return conversation_out(conversation)


def delete_conversation(db: Session, user_id: uuid.UUID, conversation_id: uuid.UUID) -> None:
    """Deletes messages, attachments and the search state only. Activities and photos stay
    (FR-061, NFR-005): their source link is cleared by the database (SET NULL)."""
    conversation = get_conversation(db, user_id, conversation_id)
    db.delete(conversation)
    db.commit()


def message_out(message: Message) -> MessageOut:
    cards = (message.result or {}).get("cards", [])
    return MessageOut(
        id=message.id,
        role=Role(message.role),
        content=message.content,
        input_source=InputSource(message.input_source) if message.input_source else None,
        intent=message.intent,
        photo_ids=[a.photo_id for a in message.attachments if a.photo_id is not None],
        cards=[Card.model_validate(c) for c in cards],
        created_at=message.created_at,
    )


def list_messages(
    db: Session, user_id: uuid.UUID, conversation_id: uuid.UUID, limit: int, cursor: str | None
) -> MessageList:
    get_conversation(db, user_id, conversation_id)
    query = select(Message).where(
        Message.conversation_id == conversation_id, Message.user_id == user_id
    )
    if cursor:
        (raw_id,) = decode_cursor(cursor, 1)
        try:
            query = query.where(Message.id < uuid.UUID(raw_id))
        except ValueError as exc:
            raise AppError(400, "invalid_cursor", "목록 위치 값이 올바르지 않아요.") from exc
    rows = list(db.scalars(query.order_by(Message.id.desc()).limit(limit + 1)))
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = encode_cursor(rows[-1].id)
    return MessageList(items=[message_out(m) for m in rows], next_cursor=next_cursor)


# --- idempotent write wrapper ---------------------------------------------------------------


def _run_idempotent(
    db: Session,
    user_id: uuid.UUID,
    key: str,
    req_hash: str,
    now: datetime,
    work: Callable[[], ChatReply],
) -> tuple[ChatReply, bool]:
    """Returns (reply, replayed)."""
    try:
        claim = idempotency.begin(db, user_id, key, req_hash, now)
    except idempotency.Replay as replay:
        return ChatReply.model_validate(replay.body), True
    try:
        reply = work()
        idempotency.complete(db, claim, 200, reply.model_dump(mode="json"))
        db.commit()
    except Exception:
        idempotency.abandon(db, claim)
        raise
    return reply, False


def _lock(db: Session, conversation_id: uuid.UUID) -> Conversation:
    """Serialize state changes of one conversation."""
    conversation = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id).with_for_update()
    )
    if conversation is None:  # deleted between the ownership check and now
        raise AppError(404, "not_found", "찾을 수 없어요.")
    return conversation


def _context(
    db: Session,
    llm: LLMClient,
    user_id: uuid.UUID,
    now: datetime,
    settings: Settings,
    input_source: InputSource,
) -> ChatContext:
    return ChatContext(
        db=db,
        llm=llm,
        user_id=user_id,
        pet=_pet_of(db, user_id),
        now=now,
        today=business_date(now, settings.business_timezone),
        timezone=settings.business_timezone,
        input_source=input_source,
    )


def _finish(
    db: Session,
    conversation: Conversation,
    user_message: Message,
    result: HandlerResult,
    now: datetime,
) -> ChatReply:
    repeated = {
        text.strip()
        for card in result.cards
        if card.kind in {"notice", "question", "warning", "failed", "answer"}
        for text in (card.title, card.body)
        if text and text.strip()
    }
    lines = [line for line in result.lines if line.strip() not in repeated]
    content = "\n".join(lines) or ("" if result.cards else "확인했어요.")
    assistant = Message(
        user_id=conversation.user_id,
        conversation_id=conversation.id,
        role=Role.ASSISTANT,
        content=content,
        result={"cards": [c.model_dump(mode="json") for c in result.cards]},
        created_at=now,
    )
    db.add(assistant)
    conversation.pending_payload = result.pending
    conversation.state = (
        ConversationState.AWAITING_CLARIFICATION if result.pending else ConversationState.IDLE
    )
    conversation.last_message_at = now
    if not conversation.title:
        text = " ".join(user_message.content.split()) or "사진"
        conversation.title = text if len(text) <= 30 else text[:29] + "…"
        conversation.title = conversation.title[:TITLE_MAX]
    db.flush()
    db.refresh(conversation)
    return ChatReply(
        conversation=conversation_out(conversation),
        user_message=message_out(user_message),
        assistant_message=message_out(assistant),
    )


def _classify(ctx: ChatContext, conversation: Conversation, text: str) -> list[str]:
    searching = photo_search.is_searching(conversation)
    result = ctx.llm.generate_structured(
        INTENT_PROMPT,
        text,
        IntentResult,
        tier="fast",
        variables={"pet_name": ctx.pet.name, "search_active": "예" if searching else "아니오"},
    )
    intents: list[str] = []
    for intent in result.value.intents:
        if intent in INTENTS and intent not in intents:
            intents.append(intent)
    if result.info.injection:
        # Not blocked: the text was sent as data only. Logged for review (S6-08).
        logger.info(
            "chat input flagged", extra={"chat": {"injection": list(result.info.injection)}}
        )
    return intents or ["other"]


def _route(
    ctx: ChatContext, conversation: Conversation, text: str, user_message: Message
) -> HandlerResult:
    intents = ["record"] if record.health_chat.neutering_status(text) is not None else _classify(ctx, conversation, text)
    user_message.intent = ",".join(intents)
    result = HandlerResult()
    if "record" in intents:
        result.extend(record.handle_new(ctx, text, user_message.id, user_message.created_at))
    for intent in intents:
        if intent == "record":
            continue
        if intent == "other":
            if len(intents) == 1:
                result.extend(notices.out_of_scope())
            continue
        if intent == "schedule":
            result.extend(schedule_chat.handle(ctx, text, user_message.id))
            continue
        if intent == "diary":
            result.extend(diary_chat.handle(ctx, text))
            continue
        if intent == "document":
            result.extend(notices.document_howto())
            continue
        if intent == "photo_search":
            result.extend(photo_search.handle(ctx, conversation, text))
            continue
        if intent in ("food_question", "food_intake", "disease_question"):
            result.extend(rag.handle(ctx, intent, text, user_message.id))
            continue
        result.extend(notices.coming_soon(intent))
    return result


def _photos_only(photos: list[Photo], pending: dict[str, Any] | None) -> HandlerResult:
    """Photos without text are album entries only. A waiting question stays open."""
    count = len(photos)
    line = f"사진 {count}장을 사진첩에 저장했어요."
    card = Card(
        kind="saved",
        title="사진을 사진첩에 저장했어요",
        body=f"{count}장",
        refs=[Ref(type="photo", id=p.id, date=p.activity_date.isoformat()) for p in photos],
        fields={"photo_count": count},
        actions=[CardAction(id="open", label="사진첩에서 보기", kind="open")],
    )
    result = HandlerResult(lines=[line], cards=[card])
    question = _pending_question(pending)
    if pending and question:
        result.lines.append(question.title)
        result.cards.append(question)
        result.pending = pending  # keep waiting for the answer
    return result


def _after_text_with_photos(photos: list[Photo], text: str, result: HandlerResult) -> None:
    """The user's words become the photo comment; say so when no record took the photos."""
    photos_service.set_comment_from_chat(photos, text)
    taken = {ref.id for card in result.cards for ref in card.refs if ref.type == "photo"}
    waiting_for_record = bool(result.pending and result.pending.get("photo_ids"))
    left = [p for p in photos if p.id not in taken]
    if left and not waiting_for_record:
        result.lines.append(f"사진 {len(left)}장은 사진첩에 저장했어요.")


def post_message(
    db: Session,
    llm: LLMClient,
    settings: Settings,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    body: MessageCreate,
    key: str,
    now: datetime | None = None,
) -> tuple[ChatReply, bool]:
    now = now or utcnow()
    conversation = get_conversation(db, user_id, conversation_id)  # 404 before the key is claimed
    photos = photos_service.load_for_message(db, user_id, conversation.pet_id, body.photo_ids)
    req_hash = idempotency.request_hash(
        "message", str(conversation_id), body.model_dump(mode="json")
    )

    def work() -> ChatReply:
        conversation = _lock(db, conversation_id)
        ctx = _context(db, llm, user_id, now, settings, body.input_source)
        ctx.photo_ids = [p.id for p in photos]
        user_message = Message(
            user_id=user_id,
            conversation_id=conversation.id,
            role=Role.USER,
            content=body.content,
            input_source=body.input_source,
            created_at=now,
        )
        db.add(user_message)
        db.flush()
        for photo in photos:
            db.add(
                Attachment(
                    user_id=user_id, message_id=user_message.id, kind="photo", photo_id=photo.id
                )
            )
        doc_result: HandlerResult | None = None
        if body.temp_document_id is not None:
            doc, doc_result = health_chat.attach_document(ctx, body.temp_document_id)
            db.add(
                Attachment(
                    user_id=user_id,
                    message_id=user_message.id,
                    kind="document",
                    temp_document_id=doc.id,
                )
            )
        waiting = (
            conversation.state == ConversationState.AWAITING_CLARIFICATION
            and conversation.pending_payload
        )
        if not body.content and doc_result is not None:  # a document alone (nothing is saved)
            user_message.intent = "document"
            result = doc_result
            if waiting:
                result.pending = conversation.pending_payload
        elif not body.content:  # photos only: nothing to classify, no activity is created (FR-016)
            user_message.intent = "photo"
            result = _photos_only(photos, conversation.pending_payload if waiting else None)
        elif waiting:
            user_message.intent = "clarification"
            result = _answer_pending(ctx, conversation.pending_payload, text=body.content)
        elif (
            not photos
            and doc_result is None
            and (followup := activity_time.begin(ctx, conversation, body.content)) is not None
        ):
            user_message.intent = "clarification"
            result = followup
        else:
            result = _route(ctx, conversation, body.content, user_message)
        if doc_result is not None and body.content:
            result.lines[:0] = doc_result.lines
            result.cards[:0] = doc_result.cards
        if photos and body.content:
            _after_text_with_photos(photos, body.content, result)
        db.flush()
        db.refresh(user_message)
        return _finish(db, conversation, user_message, result, now)

    return _run_idempotent(db, user_id, key, req_hash, now, work)


def post_action(
    db: Session,
    settings: Settings,
    llm: LLMClient,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    body: ActionCreate,
    key: str,
    now: datetime | None = None,
) -> tuple[ChatReply, bool]:
    now = now or utcnow()
    conversation = get_conversation(db, user_id, conversation_id)
    req_hash = idempotency.request_hash(
        "action", str(conversation_id), body.model_dump(mode="json")
    )

    def check(payload: dict[str, Any] | None, state: str) -> None:
        if state != ConversationState.AWAITING_CLARIFICATION or not payload:
            raise AppError(409, "no_pending_question", "답할 질문이 없어요.")
        if body.action_id not in _allowed_actions(payload):
            raise AppError(400, "unknown_action", "선택할 수 없는 항목이에요.")

    try:
        check(conversation.pending_payload, conversation.state)
    except AppError:
        # A replay of an action that already moved the state on must still return the reply.
        try:
            claim = idempotency.begin(db, user_id, key, req_hash, now)
        except idempotency.Replay as replay:
            return ChatReply.model_validate(replay.body), True
        idempotency.abandon(db, claim)
        raise

    def work() -> ChatReply:
        locked = _lock(db, conversation_id)
        check(locked.pending_payload, locked.state)
        assert locked.pending_payload is not None  # noqa: S101 (checked above)
        card = _pending_question(locked.pending_payload)
        label = (
            next((a.label for a in card.actions if a.id == body.action_id), body.action_id)
            if card
            else body.action_id
        )
        ctx = _context(db, llm, user_id, now, settings, InputSource.TEXT)
        user_message = Message(
            user_id=user_id,
            conversation_id=locked.id,
            role=Role.USER,
            content=label,
            input_source=InputSource.TEXT,
            intent="clarification",
            created_at=now,
        )
        db.add(user_message)
        db.flush()
        result = _answer_pending(ctx, locked.pending_payload, action_id=body.action_id)
        return _finish(db, locked, user_message, result, now)

    return _run_idempotent(db, user_id, key, req_hash, now, work)
