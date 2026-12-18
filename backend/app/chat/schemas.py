"""API contract for /api/v1/conversations (API_OUTLINE.md 2.6, cards fixed in step 6)."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.activities.models import InputSource
from app.chat.models import CONTENT_MAX, TITLE_MAX, ConversationState, Role
from app.photos.search import SearchConditions

CardKind = Literal[
    "saved",  # a record was saved (refs point to it)
    "question",  # a required value is missing or conflicting; answer with actions or text
    "failed",  # nothing was saved for this part
    "notice",  # coming-soon features, scope guidance, health statements not saved yet
    "draft",  # later steps (diary, document review)
    "warning",  # later steps (food safety)
    "answer",  # later steps (RAG)
    "search_result",  # P1
    "range_confirm",  # later steps (long diary)
]
ActionKind = Literal["choice", "cancel", "open", "edit", "delete"]


class Ref(BaseModel):
    type: str = Field(description="참조 대상 종류. 예: activity")
    id: uuid.UUID
    date: str | None = Field(default=None, description="화면 이동용 날짜 (YYYY-MM-DD)")


class CardAction(BaseModel):
    id: str = Field(
        description="choice·cancel은 POST /actions의 action_id로 보낸다. "
        "open·edit·delete는 refs의 대상을 REST API로 처리한다"
    )
    label: str
    kind: ActionKind


class Card(BaseModel):
    kind: CardKind
    title: str
    body: str | None = None
    refs: list[Ref] = []
    fields: dict[str, Any] = {}
    actions: list[CardAction] = []
    sources: list[dict[str, Any]] = []


class MessageOut(BaseModel):
    id: uuid.UUID
    role: Role
    content: str
    input_source: InputSource | None
    intent: str | None = Field(description="사용자 메시지의 분류 결과 (쉼표로 여러 개)")
    photo_ids: list[uuid.UUID] = Field(default=[], description="이 메시지에 첨부한 사진 id")
    cards: list[Card]
    created_at: datetime


class PhotoSearchOut(BaseModel):
    conditions: SearchConditions
    summary: str = Field(description="조건을 한 줄로 풀어 쓴 문장")
    photo_ids: list[uuid.UUID] = Field(
        description="마지막 검색 결과 사진 id. 그 뒤에 삭제된 사진은 빠진다"
    )


class ConversationOut(BaseModel):
    id: uuid.UUID
    pet_id: uuid.UUID
    title: str
    state: ConversationState = Field(
        description="idle: 새 입력 대기, awaiting_clarification: 질문에 대한 답 대기"
    )
    pending_question: Card | None = Field(description="답을 기다리는 질문 카드 (화면 복원용)")
    photo_search: PhotoSearchOut | None = Field(
        default=None, description="사진 검색 조건과 결과 (검색한 적이 없으면 null)"
    )
    created_at: datetime
    last_message_at: datetime | None


class ConversationSummary(BaseModel):
    id: uuid.UUID
    title: str
    created_at: datetime
    last_message_at: datetime


class ConversationList(BaseModel):
    items: list[ConversationSummary] = Field(description="최근에 대화한 순서")
    next_cursor: str | None


class ConversationUpdate(BaseModel):
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=TITLE_MAX)
    ]


class Welcome(BaseModel):
    message: str
    examples: list[str]


class ConversationCreated(ConversationOut):
    welcome: Welcome = Field(description="챗봇 시작 안내와 입력 예시 (FR-010)")


class MessageList(BaseModel):
    items: list[MessageOut] = Field(description="최신 메시지부터")
    next_cursor: str | None


Content = Annotated[str, StringConstraints(strip_whitespace=True, max_length=CONTENT_MAX)]
MAX_PHOTOS_PER_MESSAGE = 10


class MessageCreate(BaseModel):
    content: Content = Field(
        default="", description="사용자 글 또는 확인한 음성 전사문. 사진만 보낼 때는 비워도 된다"
    )
    input_source: InputSource = InputSource.TEXT
    photo_ids: list[uuid.UUID] = Field(
        default=[],
        max_length=MAX_PHOTOS_PER_MESSAGE,
        description="먼저 POST /pets/{pet_id}/photos로 올린 사진 id (내 반려동물의 사진만)",
    )
    temp_document_id: uuid.UUID | None = Field(
        default=None,
        description="먼저 POST /pets/{pet_id}/medical-documents로 올린 문서 id. "
        "첨부해도 승인 전에는 저장되지 않는다",
    )

    @model_validator(mode="after")
    def _something_to_send(self) -> Self:
        if not self.content and not self.photo_ids and self.temp_document_id is None:
            raise ValueError("글이나 사진을 보내 주세요.")
        return self


class ActionCreate(BaseModel):
    action_id: Annotated[str, StringConstraints(min_length=1, max_length=100)] = Field(
        description="질문 카드의 actions[].id (choice 또는 cancel)"
    )


class ChatReply(BaseModel):
    conversation: ConversationOut
    user_message: MessageOut = Field(description="버튼 응답(/actions)은 버튼 이름이 내용이 된다")
    assistant_message: MessageOut
