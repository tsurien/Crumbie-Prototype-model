"""Medical document flow (step 9: FR-028~FR-032, NFR-007, NFR-008).

upload (TEMP storage) -> OCR -> mask -> [ask if doubtful] -> AI extraction on masked text only
-> draft for review -> user approves/edits -> save the visit.

Rules that must hold on every path:
- Nothing is saved as a record before the user approves (FR-030).
- The original file is deleted on every outcome: draft ready, approved, rejected, failed,
  expired (NFR-007). Only the masked draft is kept, until the user answers or it expires.
- The OCR text is never stored or logged. Only counts and status are.
"""

import hashlib
import io
import logging
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from PIL import Image, UnidentifiedImageError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai import privacy
from app.ai.llm import LLMClient
from app.ai.ocr import OCRProvider
from app.ai.prompts import load_prompt
from app.care import service
from app.care.models import DocStatus, MedicalVisit, TempDocument, WeightSource
from app.care.schemas import (
    ApproveBody,
    DocumentOut,
    Draft,
    DuplicateOut,
    MaskingInfo,
    VisitItem,
)
from app.chat.ai_schemas import MedicalExtraction
from app.core import idempotency
from app.core.config import Settings
from app.core.errors import AppError, ErrorDetail
from app.core.security import get_owned_or_404
from app.core.storage import StorageArea, StorageBackend, delete_quietly, new_key
from app.pets.service import get_pet

logger = logging.getLogger(__name__)

PROMPT = "medical_extract"
ALLOWED = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
ACTIVE = (
    DocStatus.UPLOADED,
    DocStatus.PROCESSING,
    DocStatus.NEEDS_CONFIRMATION,
    DocStatus.REVIEW,
)
PURGE_AFTER = timedelta(days=1)


def _sniff(data: bytes, settings: Settings) -> str:
    if not data:
        raise AppError(422, "empty_file", "빈 파일이에요.")
    if len(data) > settings.document_max_bytes:
        raise AppError(413, "file_too_large", "파일이 너무 커요.")
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.verify()
            fmt = image.format or ""
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise AppError(
            415, "unsupported_file_type", "JPEG·PNG·WebP 사진만 올릴 수 있어요."
        ) from exc
    if fmt not in ALLOWED:
        raise AppError(415, "unsupported_file_type", "JPEG·PNG·WebP 사진만 올릴 수 있어요.")
    return ALLOWED[fmt]


# --- state helpers --------------------------------------------------------------------------


def _drop_original(doc: TempDocument, storage: StorageBackend) -> None:
    if doc.storage_key:
        delete_quietly(storage, [doc.storage_key])
        doc.storage_key = None


def _finish(doc: TempDocument, storage: StorageBackend, status: DocStatus) -> None:
    """Terminal state: the original and the draft are gone."""
    _drop_original(doc, storage)
    doc.status = status.value
    doc.draft = None
    doc.needs_confirmation = []


def _fail(doc: TempDocument, storage: StorageBackend, code: str) -> None:
    _finish(doc, storage, DocStatus.FAILED)
    doc.error_code = code


def duplicates(
    db: Session, doc: TempDocument, visited_on: date | None, hospital: str
) -> list[MedicalVisit]:
    if visited_on is None:
        return []
    rows = db.scalars(
        select(MedicalVisit).where(
            MedicalVisit.user_id == doc.user_id,
            MedicalVisit.pet_id == doc.pet_id,
            MedicalVisit.visited_on == visited_on,
        )
    )
    name = hospital.strip()
    return [r for r in rows if not name or not r.hospital_name or r.hospital_name == name]


def to_out(db: Session, doc: TempDocument) -> DocumentOut:
    draft = Draft.model_validate(doc.draft) if doc.draft else None
    dups = []
    if draft and doc.status == DocStatus.REVIEW:
        dups = [
            DuplicateOut(id=v.id, visited_on=v.visited_on, hospital_name=v.hospital_name)
            for v in duplicates(db, doc, draft.visited_on, draft.hospital_name)
        ]
    return DocumentOut(
        id=doc.id,
        status=doc.status,  # type: ignore[arg-type]
        masking=MaskingInfo(
            masked_count=doc.masked_count, needs_confirmation=doc.needs_confirmation
        ),
        draft=draft,
        duplicates=dups,
        error_code=doc.error_code,
        expires_at=doc.expires_at,
        visit_id=doc.visit_id,
    )


def get_owned(db: Session, user_id: uuid.UUID, doc_id: uuid.UUID) -> TempDocument:
    return get_owned_or_404(db, TempDocument, doc_id, user_id)


def load(db: Session, user_id: uuid.UUID, pet_id: uuid.UUID, doc_id: uuid.UUID) -> TempDocument:
    doc = get_owned_or_404(db, TempDocument, doc_id, user_id)
    if doc.pet_id != pet_id:
        raise AppError(404, "not_found", "찾을 수 없어요.")
    return doc


# --- processing -----------------------------------------------------------------------------


def _clean_draft(value: MedicalExtraction, today: date) -> Draft:
    visited: date | None = None
    if value.visited_on:
        try:
            visited = date.fromisoformat(value.visited_on)
        except ValueError:
            visited = None
        if visited and visited > today:
            visited = None
    weight: Decimal | None = None
    if value.weight_kg is not None:
        try:
            weight = Decimal(str(value.weight_kg)).quantize(Decimal("0.01"))
        except InvalidOperation:
            weight = None
        if weight is not None and not (Decimal(0) < weight <= Decimal(150)):
            weight = None
    return Draft(
        visited_on=visited,
        hospital_name=value.hospital_name.strip()[:100],
        kind=value.kind,
        summary=value.summary.strip()[:500],
        items=[
            VisitItem(
                name=i.name.strip()[:100], value=i.value.strip()[:100], note=i.note.strip()[:200]
            )
            for i in value.items[:30]
            if i.name.strip()
        ],
        weight_kg=weight,
    )


def process(
    db: Session,
    storage: StorageBackend,
    ocr: OCRProvider,
    llm: LLMClient,
    settings: Settings,
    doc: TempDocument,
    today: date,
    *,
    proceed: bool = False,
) -> None:
    """Run OCR -> mask -> extract. `proceed` = the user accepted sending the masked text."""
    assert doc.storage_key  # noqa: S101 (callers check the state)
    doc.status = DocStatus.PROCESSING.value
    try:
        data = b"".join(storage.open(doc.storage_key))
        result = ocr.read(data, doc.mime_type)
    except Exception:
        logger.warning("ocr failed", extra={"doc": {"id": str(doc.id)}})
        _fail(doc, storage, "ocr_failed")
        return
    masked = privacy.mask(result.text)
    if not masked.text.strip():
        _fail(doc, storage, "no_text_found")
        return
    needs: list[str] = []
    if result.confidence < settings.ocr_min_confidence:
        needs.append("low_confidence")
    if masked.uncertain:
        needs.append("possible_identifier")
    doc.masked_count = masked.masked
    if needs and not proceed:
        # Hold: nothing leaves the server until the user agrees (Q-12). Original kept for now.
        doc.status = DocStatus.NEEDS_CONFIRMATION.value
        doc.needs_confirmation = needs
        return
    try:
        extraction = llm.generate_structured(
            load_prompt(PROMPT),
            masked.text,
            MedicalExtraction,
            tier="main",
            variables={"pet_name": _pet_name(db, doc), "today": today.isoformat()},
        ).value
    except Exception:
        logger.warning("extraction failed", extra={"doc": {"id": str(doc.id)}})
        _fail(doc, storage, "extraction_failed")
        return
    doc.draft = _clean_draft(extraction, today).model_dump(mode="json")
    doc.needs_confirmation = []
    doc.status = DocStatus.REVIEW.value
    _drop_original(doc, storage)  # the masked draft is all that is needed from here on


def _pet_name(db: Session, doc: TempDocument) -> str:
    return get_pet(db, doc.user_id, doc.pet_id).name


# --- public operations ----------------------------------------------------------------------


def upload(
    db: Session,
    storage: StorageBackend,
    ocr: OCRProvider,
    llm: LLMClient,
    settings: Settings,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    data: bytes,
    key: str,
    now: datetime,
    today: date,
) -> tuple[DocumentOut, bool]:
    get_pet(db, user_id, pet_id)
    cleanup_expired(db, storage, now)
    mime = _sniff(data, settings)
    req_hash = idempotency.request_hash("document", str(pet_id), hashlib.sha256(data).hexdigest())
    try:
        claim = idempotency.begin(db, user_id, key, req_hash, now)
    except idempotency.Replay as replay:
        doc = get_owned_or_404(db, TempDocument, uuid.UUID(replay.body["document_id"]), user_id)
        return to_out(db, doc), True
    storage_key = new_key(StorageArea.TEMP, user_id)
    try:
        storage.put(storage_key, data, mime)
        doc = TempDocument(
            user_id=user_id,
            pet_id=pet_id,
            status=DocStatus.UPLOADED.value,
            storage_key=storage_key,
            mime_type=mime,
            expires_at=now + timedelta(minutes=settings.document_ttl_minutes),
        )
        db.add(doc)
        db.flush()
        process(db, storage, ocr, llm, settings, doc, today)
        idempotency.complete(db, claim, 202, {"document_id": str(doc.id)})
        db.commit()
    except Exception:
        db.rollback()
        delete_quietly(storage, [storage_key])
        idempotency.abandon(db, claim)
        raise
    return to_out(db, doc), False


def confirm_masking(
    db: Session,
    storage: StorageBackend,
    ocr: OCRProvider,
    llm: LLMClient,
    settings: Settings,
    doc: TempDocument,
    proceed: bool,
    today: date,
) -> DocumentOut:
    if doc.status != DocStatus.NEEDS_CONFIRMATION:
        raise AppError(409, "not_waiting", "확인을 기다리는 문서가 아니에요.")
    if proceed:
        process(db, storage, ocr, llm, settings, doc, today, proceed=True)
    else:
        _finish(doc, storage, DocStatus.REJECTED)
    db.flush()
    return to_out(db, doc)


def cancel(db: Session, storage: StorageBackend, doc: TempDocument) -> None:
    if doc.status == DocStatus.APPROVED:
        raise AppError(409, "already_approved", "이미 저장한 문서예요.")
    if doc.status in ACTIVE:
        _finish(doc, storage, DocStatus.REJECTED)
        db.flush()


def approve(
    db: Session,
    storage: StorageBackend,
    user_id: uuid.UUID,
    doc: TempDocument,
    body: ApproveBody,
    key: str,
    now: datetime,
    today: date,
) -> tuple[DocumentOut, bool]:
    req_hash = idempotency.request_hash("approve", str(doc.id), body.model_dump(mode="json"))
    try:
        claim = idempotency.begin(db, user_id, key, req_hash, now)
    except idempotency.Replay:
        return to_out(db, doc), True
    try:
        db.refresh(doc)
        if doc.status != DocStatus.REVIEW:
            raise AppError(409, "not_in_review", "검토 중인 문서가 아니에요.")
        fields = body.fields
        if fields.visited_on is None:
            raise AppError(422, "date_required", "진료 날짜를 입력해 주세요.")
        if fields.visited_on > today:
            raise AppError(422, "future_date", "앞으로의 날짜는 기록할 수 없어요.")
        dups = duplicates(db, doc, fields.visited_on, fields.hospital_name)
        if dups and not body.acknowledge_duplicate:
            raise AppError(
                409,
                "duplicate_visit",
                "같은 날 비슷한 진료 기록이 이미 있어요.",
                details=[
                    ErrorDetail(field=str(v.id), message=v.visited_on.isoformat(), type="duplicate")
                    for v in dups
                ],
            )
        visit = MedicalVisit(
            user_id=user_id,
            pet_id=doc.pet_id,
            visited_on=fields.visited_on,
            hospital_name=fields.hospital_name.strip(),
            kind=fields.kind,
            summary=fields.summary.strip(),
            items=[i.model_dump() for i in fields.items],
            approved_at=now,
            created_via="document",
        )
        db.add(visit)
        db.flush()
        if fields.weight_kg is not None:
            service.add_weight(
                db,
                user_id,
                doc.pet_id,
                measured_on=fields.visited_on,
                weight_kg=fields.weight_kg,
                source=WeightSource.DOCUMENT,
                today=today,
                medical_visit_id=visit.id,
            )
        doc.visit_id = visit.id
        _finish(doc, storage, DocStatus.APPROVED)
        idempotency.complete(db, claim, 200, {"document_id": str(doc.id)})
        db.commit()
    except Exception:
        db.rollback()
        idempotency.abandon(db, claim)
        raise
    return to_out(db, doc), False


# --- cleanup --------------------------------------------------------------------------------


def cleanup_expired(db: Session, storage: StorageBackend, now: datetime) -> int:
    """Expire unreviewed documents (deleting originals) and purge old finished rows (NFR-007)."""
    rows = list(
        db.scalars(
            select(TempDocument)
            .where(
                TempDocument.status.in_([s.value for s in ACTIVE]), TempDocument.expires_at <= now
            )
            .with_for_update(skip_locked=True)
        )
    )
    for doc in rows:
        _finish(doc, storage, DocStatus.EXPIRED)
    db.execute(
        delete(TempDocument).where(
            TempDocument.status.not_in([s.value for s in ACTIVE]),
            TempDocument.updated_at <= now - PURGE_AFTER,
        )
    )
    db.commit()
    return len(rows)
