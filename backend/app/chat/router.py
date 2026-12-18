"""/api/v1/conversations: chatbot (FR-010~012, FR-018, FR-024~027, NFR-013, NFR-019)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.ai.llm import LLMClient, get_llm
from app.chat import service
from app.chat.schemas import (
    ActionCreate,
    ChatReply,
    ConversationCreated,
    ConversationList,
    ConversationOut,
    ConversationUpdate,
    MessageCreate,
    MessageList,
)
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import ERROR_RESPONSES, ErrorResponse
from app.core.idempotency import idempotency_header
from app.core.pagination import DEFAULT_LIMIT, Cursor, Limit
from app.core.security import CurrentPrincipal
from app.core.timeutil import Now

DbSession = Annotated[Session, Depends(get_db)]
Llm = Annotated[LLMClient, Depends(get_llm)]
AppSettings = Annotated[Settings, Depends(get_settings)]
IdempotencyKey = Annotated[str, Depends(idempotency_header)]
REPLAY_HEADER = "Idempotent-Replayed"

router = APIRouter(
    prefix="/api/v1/conversations",
    tags=["conversations"],
    responses={**ERROR_RESPONSES, 401: {"model": ErrorResponse, "description": "로그인 필요"}},
)
NOT_FOUND = {404: {"model": ErrorResponse, "description": "없거나 다른 사용자의 대화"}}
WRITE_ERRORS = {
    **NOT_FOUND,
    400: {"model": ErrorResponse, "description": "Idempotency-Key 없음·형식 오류, 미지원 첨부"},
    409: {
        "model": ErrorResponse,
        "description": "같은 키에 다른 내용(idempotency_key_reused), 처리 중(request_in_progress)",
    },
    429: {"model": ErrorResponse, "description": "AI 사용 한도 초과"},
    502: {"model": ErrorResponse, "description": "AI 응답 형식 오류. 같은 키로 다시 시도"},
    503: {"model": ErrorResponse, "description": "AI 지연·장애. 같은 키로 다시 시도"},
}


@router.post(
    "",
    response_model=ConversationCreated,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse, "description": "반려동물 미등록 (pet_required)"}},
)
def create_conversation(principal: CurrentPrincipal, db: DbSession) -> ConversationCreated:
    """새 대화 시작. 시작 안내와 입력 예시를 함께 준다 (FR-010)."""
    return service.create_conversation(db, principal.user_id)


@router.get("", response_model=ConversationList)
def list_conversations(
    principal: CurrentPrincipal,
    db: DbSession,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> ConversationList:
    """과거 대화 목록 (FR-060). 최근에 대화한 순서. 메시지를 한 번도 안 보낸 대화는 빠진다."""
    return service.list_conversations(db, principal.user_id, limit, cursor)


@router.get("/{conversation_id}", response_model=ConversationOut, responses=NOT_FOUND)
def get_conversation(
    conversation_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> ConversationOut:
    """대화 상태. 답을 기다리는 질문이 있으면 pending_question으로 준다."""
    return service.conversation_out(
        service.get_conversation(db, principal.user_id, conversation_id)
    )


@router.patch("/{conversation_id}", response_model=ConversationOut, responses=NOT_FOUND)
def rename_conversation(
    conversation_id: uuid.UUID, body: ConversationUpdate, principal: CurrentPrincipal, db: DbSession
) -> ConversationOut:
    """대화 제목 수정 (FR-060). 1~60자."""
    return service.rename_conversation(db, principal.user_id, conversation_id, body)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT, responses=NOT_FOUND)
def delete_conversation(
    conversation_id: uuid.UUID, principal: CurrentPrincipal, db: DbSession
) -> Response:
    """대화 하나 삭제 (FR-061). 메시지·첨부 연결·검색 상태만 지워지고, 이미 저장된 활동과
    사진은 그대로 남는다 (NFR-005)."""
    service.delete_conversation(db, principal.user_id, conversation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{conversation_id}/messages", response_model=MessageList, responses=NOT_FOUND)
def list_messages(
    conversation_id: uuid.UUID,
    principal: CurrentPrincipal,
    db: DbSession,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> MessageList:
    """메시지 목록. 최신부터."""
    return service.list_messages(db, principal.user_id, conversation_id, limit, cursor)


@router.post("/{conversation_id}/messages", response_model=ChatReply, responses=WRITE_ERRORS)
def post_message(
    conversation_id: uuid.UUID,
    body: MessageCreate,
    principal: CurrentPrincipal,
    db: DbSession,
    llm: Llm,
    settings: AppSettings,
    key: IdempotencyKey,
    now: Now,
    response: Response,
) -> ChatReply:
    """메시지 보내기. 의도를 분류하고, 기록이면 검증 후 자동 저장하거나 필요한 값만 되묻는다.

    - `Idempotency-Key` 헤더 필수. 네트워크 재시도는 같은 키로 보내면 기록이 한 번만 생기고,
      처음 응답을 그대로 돌려준다 (헤더 `Idempotent-Replayed: true`).
    - 대화가 `awaiting_clarification`이면 이 글을 질문에 대한 답으로 처리한다.
    - AI 실패(502·503) 때는 아무것도 저장하지 않는다. 같은 키로 다시 보내면 된다.
    """
    reply, replayed = service.post_message(
        db, llm, settings, principal.user_id, conversation_id, body, key, now
    )
    if replayed:
        response.headers[REPLAY_HEADER] = "true"
    return reply


@router.post("/{conversation_id}/actions", response_model=ChatReply, responses=WRITE_ERRORS)
def post_action(
    conversation_id: uuid.UUID,
    body: ActionCreate,
    principal: CurrentPrincipal,
    db: DbSession,
    llm: Llm,
    settings: AppSettings,
    key: IdempotencyKey,
    now: Now,
    response: Response,
) -> ChatReply:
    """질문 카드의 버튼 응답 (choice·cancel). `Idempotency-Key` 헤더 필수."""
    reply, replayed = service.post_action(
        db, settings, llm, principal.user_id, conversation_id, body, key, now
    )
    if replayed:
        response.headers[REPLAY_HEADER] = "true"
    return reply
