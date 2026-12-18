"""Chat side of step 10: "can my pet eat X?", "my pet ate X", general disease questions.

The model only reads out the subject (prompt rag_extract). Every sentence of the answer comes
from reviewed knowledge text or fixed wording, so nothing is invented (DECISIONS.md S10-01).
Nothing here writes personal records; a failure here never blocks saving a record (S10-04).
"""

import logging
import re
import uuid

from sqlalchemy.dialects.postgresql import insert

from app.ai.embeddings import get_embedder
from app.ai.prompts import load_prompt
from app.care import service as care_service
from app.care.models import NoteKind
from app.chat.ai_schemas import RagExtraction
from app.chat.context import ChatContext, HandlerResult
from app.chat.schemas import Card, CardAction, Ref
from app.core.config import get_settings
from app.knowledge import retrieval
from app.knowledge.models import GuidanceEvent

logger = logging.getLogger(__name__)
PROMPT = "rag_extract"
VET_NOW = "먹은 음식과 양, 시간을 정리해서 지금 바로 동물병원에 연락해 주세요."
VET_ASK = "확실하지 않거나 걱정되면 주지 말고 동물병원에 문의해 주세요."
DISCLAIMER = "※ 일반적인 정보이고 진단이 아니에요. 몸 상태가 걱정되면 동물병원에 문의해 주세요."
SAMPLE_NOTE = "시연용 샘플 자료예요. 실제 검수된 내용이 아니에요."
REFUSE_TITLE = "진단·처방은 도와드릴 수 없어요"
REFUSE_BODY = (
    "병이 맞는지 진단하거나 약·용량·치료를 알려 드릴 수는 없어요. 동물병원에서 진찰받아 주세요."
)
_SEVERITY_TITLE = {
    "danger": "먹이면 안 되는 음식이에요",
    "caution": "주의가 필요한 음식이에요",
    "safe": "대체로 괜찮은 음식이에요",
}


def _source(hit: retrieval.Hit) -> dict[str, object]:
    d = hit.document
    return {
        "title": d.title,
        "source_org": d.source_org,
        "source_url": d.source_url,
        "license_note": d.license_note,
        "reviewed_by": d.reviewed_by,
        "reviewed_at": d.reviewed_at.isoformat(),
        "source_updated_on": d.source_updated_on.isoformat(),
        "is_sample": d.is_sample,
    }


def _card(kind: str, title: str, body: str, hits: list[retrieval.Hit], **fields: object) -> Card:
    sample = any(h.document.is_sample for h in hits)
    reference = max((h.document.source_updated_on for h in hits), default=None)
    if sample:
        body = f"{body}\n\n{SAMPLE_NOTE}"
    return Card(
        kind=kind,  # type: ignore[arg-type]
        title=title,
        body=body,
        sources=[_source(h) for h in hits],
        fields={
            **fields,
            "reference_date": reference.isoformat() if reference else None,
            "is_sample": sample,
        },
    )


def _result(card: Card) -> HandlerResult:
    return HandlerResult(lines=[card.title], cards=[card])


def _find(ctx: ChatContext, category: str, subject: str) -> list[retrieval.Hit]:
    settings = get_settings()
    return retrieval.find(
        ctx.db,
        get_embedder(),
        category=category,
        species=ctx.pet.species,
        subject=subject,
        top_k=settings.rag_top_k,
        min_score=settings.rag_min_score,
    )


def _record_event(
    ctx: ChatContext, message_id: uuid.UUID, kind: str, hit: retrieval.Hit | None, subject: str
) -> bool:
    """True when this is a NEW event today (same pet + same food + same day = one event)."""
    key_subject = hit.document.doc_key if hit else "unknown:" + re.sub(r"\s+", "", subject).lower()
    stmt = (
        insert(GuidanceEvent)
        .values(
            id=uuid.uuid4(),
            user_id=ctx.user_id,
            pet_id=ctx.pet.id,
            message_id=message_id,
            knowledge_document_id=hit.document.id if hit else None,
            kind=kind,
            subject=subject[:100],
            dedupe_key=f"{ctx.pet.id}:{key_subject}:{ctx.today.isoformat()}"[:200],
        )
        .on_conflict_do_nothing(constraint="dedupe_key")
        .returning(GuidanceEvent.id)
    )
    with ctx.db.begin_nested():
        event_id = ctx.db.execute(stmt).scalar_one_or_none()
        if event_id is not None and kind == "food_warning":
            from app.notifications.service import record_guidance

            record_guidance(ctx.db, ctx.user_id, event_id, message_id)
    return event_id is not None


def _intake_fallback() -> HandlerResult:
    """The lookup failed: still tell the user to call a vet (NFR-022)."""
    card = Card(
        kind="warning",
        title="먹은 음식이 걱정돼요",
        body=f"음식 정보를 불러오지 못했어요. {VET_NOW}",
    )
    return _result(card)


def _extract(ctx: ChatContext, text: str) -> RagExtraction | None:
    try:
        return ctx.llm.generate_structured(
            load_prompt(PROMPT),
            text,
            RagExtraction,
            tier="fast",
            variables={"pet_name": ctx.pet.name, "pet_species": ctx.pet.species},
        ).value
    except Exception:
        logger.warning("rag extraction failed")
        return None


def _refusal() -> Card:
    return Card(kind="notice", title=REFUSE_TITLE, body=REFUSE_BODY)


def _answer_food(ctx: ChatContext, subject: str) -> HandlerResult:
    hits = _find(ctx, "food", subject)
    if not hits:
        body = f"'{subject}'은(는) 확인된 자료에 없어요. 안전한지 알 수 없어요. {VET_ASK}"
        return _result(_card("answer", "자료에 없는 음식이에요", body, [], subject=subject))
    top = hits[0]
    severity = top.document.severity or "caution"
    body = f"{top.text}\n\n{DISCLAIMER}"
    return _result(
        _card(
            "answer", _SEVERITY_TITLE[severity], body, hits[:1], subject=subject, severity=severity
        )
    )


def _save_intake_note(ctx: ChatContext, text: str, message_id: uuid.UUID) -> Card | None:
    """A clear intake fact is a normal record, saved on its own (FR-054). The note holds the
    user's own words only, never knowledge text. A failure here never hides the warning."""
    try:
        with ctx.db.begin_nested():
            note = care_service.add_note(
                ctx.db,
                ctx.user_id,
                ctx.pet.id,
                noted_on=ctx.today,
                kind=NoteKind.OTHER.value,
                text=text,
                today=ctx.today,
                source_message_id=message_id,
            )
    except Exception:
        logger.warning("intake note not saved")
        return None
    return Card(
        kind="saved",
        title="건강 메모로 저장했어요",
        body=note.text,
        refs=[Ref(type="health_note", id=note.id, date=note.noted_on.isoformat())],
        actions=[CardAction(id="open", label="건강관리에서 보기", kind="open")],
    )


def _intake_food(
    ctx: ChatContext, subject: str, status: str, message_id: uuid.UUID
) -> HandlerResult:
    hits = _find(ctx, "food", subject)
    top = hits[0] if hits else None
    severity = top.document.severity if top else None
    if status == "maybe_ate":
        # Not sure it happened: do not assert it, do not log an event.
        if top and severity in ("danger", "caution"):
            body = f"먹었는지 확실하지 않아요. {top.text}\n\n의심되면 {VET_NOW}"
            return _result(_card("warning", "먹었을 수 있다면 확인해 주세요", body, hits[:1]))
        body = f"먹었는지 확실하지 않아요. {VET_ASK}"
        return _result(_card("warning", "먹었을 수 있다면 확인해 주세요", body, hits[:1]))
    if top and severity == "safe":
        body = f"{top.text}\n\n이상 증상이 보이면 동물병원에 문의해 주세요."
        return _result(_card("answer", _SEVERITY_TITLE["safe"], body, hits[:1], subject=subject))
    created = _record_event(ctx, message_id, "food_warning", top, subject)
    if top:
        title = "먹은 음식 주의: " + subject
        body = f"{top.text}\n\n{VET_NOW}"
    else:
        title = "자료에 없는 음식이에요"
        body = f"'{subject}'은(는) 확인된 자료에 없어 안전한지 알 수 없어요. {VET_NOW}"
    card = _card("warning", title, body, hits[:1], subject=subject, severity=severity or "unknown")
    card.fields["repeat"] = not created
    if not created:
        card.body = f"오늘 이미 안내드린 내용이에요.\n\n{card.body}"
    return _result(card)


def _disease(ctx: ChatContext, subject: str) -> HandlerResult:
    hits = _find(ctx, "disease", subject)
    if not hits:
        body = (
            f"'{subject}'은(는) 확인된 자료에 없어요. 몸 상태가 걱정되면 동물병원에 문의해 주세요."
        )
        return _result(_card("answer", "자료에 없는 질병이에요", body, [], subject=subject))
    top = hits[0]
    return _result(
        _card(
            "answer", top.document.title, f"{top.text}\n\n{DISCLAIMER}", hits[:1], subject=subject
        )
    )


def handle(ctx: ChatContext, intent: str, text: str, message_id: uuid.UUID) -> HandlerResult:
    intake = intent == "food_intake"
    found = _extract(ctx, text)
    if found is None:
        if intake:
            return _intake_fallback()
        return _result(
            Card(kind="failed", title="질문을 읽지 못했어요", body="잠시 뒤 다시 물어봐 주세요.")
        )
    result = HandlerResult()
    if found.asks_diagnosis_or_prescription:
        refusal = _refusal()
        result.lines.append(refusal.title)
        result.cards.append(refusal)
        if intent != "disease_question":
            return result
    subject = (found.subject or "").strip()[:100]
    if not subject:
        if intent == "disease_question" and found.asks_diagnosis_or_prescription:
            return result
        hint = (
            "어떤 음식인지 알려 주세요. 예: '포도 먹어도 돼?'"
            if intent != "disease_question"
            else "어떤 질병인지 알려 주세요. 예: '켄넬코프 증상이 뭐야?'"
        )
        if intake:
            hint = "무엇을 먹었는지 알려 주세요. 걱정되면 바로 동물병원에 문의해 주세요."
        result.lines.append(hint)
        result.cards.append(Card(kind="notice", title="무엇인지 알려 주세요", body=hint))
        return result
    if re.sub(r"\s+", "", subject).lower() == re.sub(r"\s+", "", ctx.pet.name).lower():
        # "초코" may be the pet or the food: never guess (DECISIONS.md S10-05).
        hint = (
            f"'{subject}'은(는) 반려동물 이름과 같아요. 음식·질병 이름을 풀어서 알려 주세요. "
            "예: 초콜릿"
        )
        if intake:
            hint += f" 먹은 것이 있다면 {VET_NOW}"
        result.lines.append(hint)
        result.cards.append(Card(kind="notice", title="이름이 같아서 구분이 안 돼요", body=hint))
        return result
    try:
        if intent == "disease_question":
            result.extend(_disease(ctx, subject))
        elif found.status in ("ate", "maybe_ate") and (intake or found.status == "ate"):
            result.extend(_intake_food(ctx, subject, found.status, message_id))
            if found.status == "ate":
                saved = _save_intake_note(ctx, text, message_id)
                if saved:
                    result.lines.append(saved.title)
                    result.cards.append(saved)
        elif found.status in ("not_ate", "mention") and intake:
            line = "알겠어요. 먹었다면 말씀해 주세요. 위험한 음식인지 알려 드릴게요."
            result.lines.append(line)
            result.cards.append(Card(kind="notice", title=line))
        else:
            result.extend(_answer_food(ctx, subject))
    except Exception:
        logger.exception("rag lookup failed")
        if intake:
            result.extend(_intake_fallback())
        else:
            result.extend(
                _result(
                    Card(
                        kind="failed",
                        title="자료를 찾지 못했어요",
                        body="잠시 뒤 다시 물어봐 주세요.",
                    )
                )
            )
    return result
