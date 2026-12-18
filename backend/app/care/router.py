"""Health records and medical documents (step 9): /api/v1/pets/{pet_id}/..."""

import uuid
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.ai.llm import LLMClient, get_llm
from app.ai.ocr import OCRProvider
from app.ai.ocr_providers import get_ocr
from app.care import documents, pdf, service
from app.care.schemas import (
    ApproveBody,
    ConfirmMasking,
    DocumentOut,
    HealthProfileBody,
    NoteCreate,
    NoteList,
    NoteOut,
    NoteUpdate,
    VisitList,
    VisitOut,
    VisitUpdate,
    WeightCreate,
    WeightList,
    WeightOut,
    WeightUpdate,
)
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import ERROR_RESPONSES, ErrorResponse
from app.core.idempotency import idempotency_header
from app.core.pagination import Cursor, Limit
from app.core.security import CurrentPrincipal
from app.core.storage import Storage
from app.core.timeutil import Now, Today

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]
IdempotencyKey = Annotated[str, Depends(idempotency_header)]
Llm = Annotated[LLMClient, Depends(get_llm)]
Ocr = Annotated[OCRProvider, Depends(get_ocr)]
REPLAY_HEADER = "Idempotent-Replayed"
DateFrom = Annotated[date | None, Query(alias="from", description="이 날짜부터 (포함)")]
DateTo = Annotated[date | None, Query(alias="to", description="이 날짜까지 (포함)")]
NOT_FOUND = {404: {"model": ErrorResponse, "description": "없거나 다른 사용자의 데이터"}}
UNAUTHORIZED = {401: {"model": ErrorResponse, "description": "로그인 필요"}}

router = APIRouter(
    prefix="/api/v1/pets/{pet_id}",
    tags=["health"],
    responses={**ERROR_RESPONSES, **UNAUTHORIZED, **NOT_FOUND},
)


def _range(date_from: date | None, date_to: date | None, limit: int, cursor: str | None) -> dict:
    return {"date_from": date_from, "date_to": date_to, "limit": limit, "cursor": cursor}


# --- health profile -------------------------------------------------------------------------


@router.get("/health-profile", response_model=HealthProfileBody)
def get_health_profile(pet_id: uuid.UUID, p: CurrentPrincipal, db: DbSession) -> HealthProfileBody:
    """중성화·알레르기·기존 질환. 값이 null이면 미기록이고 'none'과 구분한다."""
    return service.get_profile(db, p.user_id, pet_id)


@router.put("/health-profile", response_model=HealthProfileBody)
def put_health_profile(
    pet_id: uuid.UUID, body: HealthProfileBody, p: CurrentPrincipal, db: DbSession
) -> HealthProfileBody:
    out = service.save_profile(db, p.user_id, pet_id, body)
    db.commit()
    return out


# --- weights --------------------------------------------------------------------------------


@router.get("/weights", response_model=WeightList)
def list_weights(
    pet_id: uuid.UUID,
    p: CurrentPrincipal,
    db: DbSession,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    limit: Limit = 20,
    cursor: Cursor = None,
) -> WeightList:
    """몸무게 기록 (최신순). 그래프용으로 기간을 지정해 받을 수 있다."""
    rows, nxt = service.list_weights(
        db, p.user_id, pet_id, **_range(date_from, date_to, limit, cursor)
    )
    return WeightList(items=[WeightOut.model_validate(r) for r in rows], next_cursor=nxt)


@router.post("/weights", response_model=WeightOut, status_code=status.HTTP_201_CREATED)
def create_weight(
    pet_id: uuid.UUID, body: WeightCreate, p: CurrentPrincipal, db: DbSession, today: Today
) -> WeightOut:
    """몸무게 직접 입력. 날짜를 비우면 오늘."""
    row = service.create_weight(db, p.user_id, pet_id, today, **body.model_dump())
    db.commit()
    return WeightOut.model_validate(row)


@router.patch("/weights/{weight_id}", response_model=WeightOut)
def update_weight(
    pet_id: uuid.UUID,
    weight_id: uuid.UUID,
    body: WeightUpdate,
    p: CurrentPrincipal,
    db: DbSession,
    today: Today,
) -> WeightOut:
    row = service.update_weight(db, p.user_id, pet_id, weight_id, body, today)
    db.commit()
    return WeightOut.model_validate(row)


@router.delete("/weights/{weight_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_weight(
    pet_id: uuid.UUID, weight_id: uuid.UUID, p: CurrentPrincipal, db: DbSession
) -> Response:
    service.delete_weight(db, p.user_id, pet_id, weight_id)
    db.commit()
    return Response(status_code=204)


# --- health notes ---------------------------------------------------------------------------


@router.get("/health-notes", response_model=NoteList)
def list_notes(
    pet_id: uuid.UUID,
    p: CurrentPrincipal,
    db: DbSession,
    kind: Annotated[str | None, Query(pattern="^(symptom|medication|other)$")] = None,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    limit: Limit = 20,
    cursor: Cursor = None,
) -> NoteList:
    """증상·투약 메모 (최신순)."""
    rows, nxt = service.list_notes(
        db, p.user_id, pet_id, kind=kind, **_range(date_from, date_to, limit, cursor)
    )
    return NoteList(items=[NoteOut.model_validate(r) for r in rows], next_cursor=nxt)


@router.post("/health-notes", response_model=NoteOut, status_code=status.HTTP_201_CREATED)
def create_note(
    pet_id: uuid.UUID, body: NoteCreate, p: CurrentPrincipal, db: DbSession, today: Today
) -> NoteOut:
    row = service.create_note(db, p.user_id, pet_id, today, **body.model_dump())
    db.commit()
    return NoteOut.model_validate(row)


@router.patch("/health-notes/{note_id}", response_model=NoteOut)
def update_note(
    pet_id: uuid.UUID,
    note_id: uuid.UUID,
    body: NoteUpdate,
    p: CurrentPrincipal,
    db: DbSession,
    today: Today,
) -> NoteOut:
    row = service.update_note(db, p.user_id, pet_id, note_id, body, today)
    db.commit()
    return NoteOut.model_validate(row)


@router.delete("/health-notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(
    pet_id: uuid.UUID, note_id: uuid.UUID, p: CurrentPrincipal, db: DbSession
) -> Response:
    service.delete_note(db, p.user_id, pet_id, note_id)
    db.commit()
    return Response(status_code=204)


# --- medical visits -------------------------------------------------------------------------


@router.get("/medical-visits", response_model=VisitList)
def list_visits(
    pet_id: uuid.UUID,
    p: CurrentPrincipal,
    db: DbSession,
    date_from: DateFrom = None,
    date_to: DateTo = None,
    limit: Limit = 20,
    cursor: Cursor = None,
) -> VisitList:
    """승인해서 저장한 진료 기록 (최신순). 활동 통계에는 들어가지 않는다."""
    rows, nxt = service.list_visits(
        db, p.user_id, pet_id, **_range(date_from, date_to, limit, cursor)
    )
    return VisitList(items=[VisitOut.model_validate(r) for r in rows], next_cursor=nxt)


@router.get("/medical-visits/{visit_id}", response_model=VisitOut)
def get_visit(
    pet_id: uuid.UUID, visit_id: uuid.UUID, p: CurrentPrincipal, db: DbSession
) -> VisitOut:
    return VisitOut.model_validate(service.get_visit(db, p.user_id, pet_id, visit_id))


@router.patch("/medical-visits/{visit_id}", response_model=VisitOut)
def update_visit(
    pet_id: uuid.UUID,
    visit_id: uuid.UUID,
    body: VisitUpdate,
    p: CurrentPrincipal,
    db: DbSession,
    today: Today,
) -> VisitOut:
    row = service.update_visit(db, p.user_id, pet_id, visit_id, body, today)
    db.commit()
    return VisitOut.model_validate(row)


@router.delete("/medical-visits/{visit_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_visit(
    pet_id: uuid.UUID, visit_id: uuid.UUID, p: CurrentPrincipal, db: DbSession
) -> Response:
    """진료 기록만 지운다. 거기서 나온 몸무게 기록은 남는다."""
    service.delete_visit(db, p.user_id, pet_id, visit_id)
    db.commit()
    return Response(status_code=204)


# --- medical documents ----------------------------------------------------------------------


@router.post(
    "/medical-documents",
    response_model=DocumentOut,
    status_code=status.HTTP_202_ACCEPTED,
    responses={
        413: {"model": ErrorResponse, "description": "파일이 너무 큼"},
        415: {"model": ErrorResponse, "description": "JPEG·PNG·WebP가 아님"},
    },
)
def upload_document(
    pet_id: uuid.UUID,
    p: CurrentPrincipal,
    db: DbSession,
    storage: Storage,
    ocr: Ocr,
    llm: Llm,
    settings: AppSettings,
    key: IdempotencyKey,
    now: Now,
    today: Today,
    response: Response,
    file: Annotated[UploadFile, File(description="진단서·검사결과지·처방전 사진 (JPEG·PNG·WebP)")],
) -> DocumentOut:
    """문서 사진을 올리면 글자를 읽고 개인정보를 가린 뒤 AI가 정리한 초안을 돌려준다.

    - 이 시점에는 **아무것도 저장되지 않는다.** 확인해서 승인(`approve`)해야 진료 기록이 된다.
    - 원본은 임시 보관 후 결과가 나오면 바로 삭제되고, 승인하지 않으면 일정 시간 뒤 사라진다.
    - `status`가 `needs_confirmation`이면 가려지지 않은 정보가 남았을 수 있어
      `confirm-masking`으로 묻는다.
    - `Idempotency-Key` 필수.
    - 이 프로토타입의 글자 읽기는 데모용이라 사진 내용과 상관없는 예시 문서를 읽은 것으로 처리한다.
    """
    data = file.file.read(settings.document_max_bytes + 1)
    out, replayed = documents.upload(
        db, storage, ocr, llm, settings, p.user_id, pet_id, data, key, now, today
    )
    if replayed:
        response.headers[REPLAY_HEADER] = "true"
    return out


@router.get("/medical-documents/{document_id}", response_model=DocumentOut)
def get_document(
    pet_id: uuid.UUID,
    document_id: uuid.UUID,
    p: CurrentPrincipal,
    db: DbSession,
    storage: Storage,
    now: Now,
) -> DocumentOut:
    """정리 상태와 초안. 중복 가능성(`duplicates`)도 함께 알려 준다."""
    documents.cleanup_expired(db, storage, now)
    return documents.to_out(db, documents.load(db, p.user_id, pet_id, document_id))


@router.post("/medical-documents/{document_id}/confirm-masking", response_model=DocumentOut)
def confirm_masking(
    pet_id: uuid.UUID,
    document_id: uuid.UUID,
    body: ConfirmMasking,
    p: CurrentPrincipal,
    db: DbSession,
    storage: Storage,
    ocr: Ocr,
    llm: Llm,
    settings: AppSettings,
    today: Today,
) -> DocumentOut:
    """가리고도 불안한 문서를 가린 글만 AI에 보내 읽을지(`proceed`) 취소할지 정한다."""
    doc = documents.load(db, p.user_id, pet_id, document_id)
    out = documents.confirm_masking(db, storage, ocr, llm, settings, doc, body.proceed, today)
    db.commit()
    return out


@router.post("/medical-documents/{document_id}/approve", response_model=DocumentOut)
def approve_document(
    pet_id: uuid.UUID,
    document_id: uuid.UUID,
    body: ApproveBody,
    p: CurrentPrincipal,
    db: DbSession,
    storage: Storage,
    key: IdempotencyKey,
    now: Now,
    today: Today,
    response: Response,
) -> DocumentOut:
    """확인·수정한 값으로 진료 기록을 저장한다.

    같은 날 비슷한 기록이 있으면 409(`duplicate_visit`). 그래도 저장하려면 `acknowledge_duplicate`.
    """
    doc = documents.load(db, p.user_id, pet_id, document_id)
    out, replayed = documents.approve(db, storage, p.user_id, doc, body, key, now, today)
    if replayed:
        response.headers[REPLAY_HEADER] = "true"
    return out


@router.post("/medical-documents/{document_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
def cancel_document(
    pet_id: uuid.UUID, document_id: uuid.UUID, p: CurrentPrincipal, db: DbSession, storage: Storage
) -> Response:
    """저장하지 않고 취소한다. 임시 원본과 초안이 바로 지워진다."""
    documents.cancel(db, storage, documents.load(db, p.user_id, pet_id, document_id))
    db.commit()
    return Response(status_code=204)


# --- PDF ------------------------------------------------------------------------------------


@router.get(
    "/health/export.pdf",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def export_pdf(
    pet_id: uuid.UUID,
    p: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    today: Today,
    date_from: DateFrom = None,
    date_to: DateTo = None,
) -> Response:
    """몸무게·증상·투약·진료 기록을 PDF로 내려받는다 (병원 상담용). 기간을 비우면 최근 90일."""
    end = date_to or today
    start = date_from or end - timedelta(days=89)
    data = pdf.export_pdf(db, p.user_id, pet_id, start, end, settings.health_pdf_max_days)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'attachment; filename="health.pdf"',
            "Cache-Control": "no-store",
        },
    )
