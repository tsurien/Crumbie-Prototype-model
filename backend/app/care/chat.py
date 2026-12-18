"""Chat side of step 9: health statements ("몸무게 4.2kg", "기침했어") and attached documents.

Health statements are saved as small records right away (the user said them; FR-013). Medical
documents are never saved by chat: the reply points to the review card (FR-030).
"""

import logging
import re
import uuid
from datetime import date
from decimal import Decimal

from app.ai.prompts import load_prompt
from app.care import documents, service
from app.care.schemas import HealthProfileBody
from app.care.models import DocStatus, TempDocument, WeightSource
from app.chat.ai_schemas import HealthExtraction
from app.chat.context import ChatContext, HandlerResult
from app.chat.schemas import Card, CardAction, Ref
from app.core.dates_ko import DateStatus, resolve_date
from app.core.errors import AppError

logger = logging.getLogger(__name__)
PROMPT = "health_extract"
SYMPTOM_CARE = "걱정되는 증상이 이어지면 동물병원에 상담해 주세요."
UNIT_ASK = "몸무게는 단위를 붙여 알려 주세요. 예: 4.2kg"


def neutering_status(text: str) -> str | None:
    """Return a status only for a clear statement, never a question or uncertain mention."""
    value = re.sub(r"\s+", "", text)
    if "중성화" not in value or "?" in value or "？" in value:
        return None
    if re.search(r"중성화.{0,20}(?:인지모르|했는지모르|됐는지모르|모르겠|모르는|할지|예정|해도될|해야하|인가요|했나요|했나)", value):
        return None
    if re.search(r"중성화.{0,12}(?:아직)?안(?:했|함|되|됐)|중성화.{0,12}하지않았", value):
        return "no"
    if re.search(r"중성화.{0,16}(?:완료|했(?:어|어요|음|습니다|다|는데|고|지)?|함|되어있|된상태)", value):
        return "yes"
    return None


def is_neutering_only_statement(text: str) -> bool:
    """Recognize a short, certain neutering statement without involving the LLM."""
    if neutering_status(text) is None:
        return False
    value = re.sub(r"[.!。]+$", "", text.strip())
    prefix = r"(?:(?:우리|저희)\s*)?(?:[가-힣A-Za-z0-9]{1,10}\s*)?"
    positive = r"중성화\s*(?:완료(?:했(?:어|어요|습니다)?)?|했(?:어|어요|음|습니다|다|는데|고|지)?|함|되어\s*있(?:어|어요|습니다)?|된\s*상태(?:야|예요|입니다)?)"
    negative = r"중성화\s*(?:(?:아직\s*)?안\s*(?:했(?:어|어요|음|습니다|다)?|됐(?:어|어요|음|습니다)?)|하지\s*않았(?:어|어요|음|습니다)?)"
    return re.fullmatch(prefix + r"(?:" + positive + r"|" + negative + r")", value) is not None


def has_health_details(text: str) -> bool:
    return any(term in text.lower() for term in (
        "몸무게", "kg", "킬로", "그램", "기침", "구토", "설사", "투약", "약",
        "알레르기", "질환", "증상", "진료",
    ))


def update_neutering_profile(ctx: ChatContext, value: str) -> HandlerResult:
    current = service.get_profile(ctx.db, ctx.user_id, ctx.pet.id)
    service.save_profile(
        ctx.db,
        ctx.user_id,
        ctx.pet.id,
        HealthProfileBody(neutered=value, allergies=current.allergies, conditions=current.conditions),
    )
    label = "중성화 완료" if value == "yes" else "중성화 안 함"
    line = f"건강 프로필에 {label}을 기록했어요."
    return HandlerResult(
        lines=[line],
        cards=[
            Card(
                kind="saved",
                title="건강 프로필을 업데이트했어요",
                body=line,
                fields={"neutered": value},
                actions=[CardAction(id="open", label="건강관리에서 보기", kind="open")],
            )
        ],
    )


def _day(expression: str | None, today: date) -> tuple[date | None, bool]:
    """(day, ok). No date words = today. Words that do not name one clear past day = not ok."""
    if not expression:
        return today, True
    found = resolve_date(expression, today)
    if found.status == DateStatus.OK and found.value is not None and found.value <= today:
        return found.value, True
    return None, False


def _not_saved(title: str, body: str) -> HandlerResult:
    return HandlerResult(lines=[body], cards=[Card(kind="failed", title=title, body=body)])


def handle(ctx: ChatContext, text: str, source_message_id: uuid.UUID) -> HandlerResult:
    try:
        found = ctx.llm.generate_structured(
            load_prompt(PROMPT),
            text,
            HealthExtraction,
            tier="fast",
            variables={"pet_name": ctx.pet.name},
        ).value
    except Exception:
        logger.warning("health extraction failed")
        return _not_saved(
            "건강 기록을 저장하지 못했어요",
            "건강 기록을 읽지 못했어요. 잠시 뒤 다시 말씀해 주세요.",
        )
    result = HandlerResult()
    saved_symptom = False

    for mention in found.weights[:3]:
        if mention.unit == "none":
            result.extend(_not_saved("몸무게를 저장하지 않았어요", UNIT_ASK))
            continue
        kg = Decimal(str(mention.value)) / (1000 if mention.unit == "g" else 1)
        kg = kg.quantize(Decimal("0.01"))
        if not (Decimal("0.05") <= kg <= Decimal(150)):
            result.extend(
                _not_saved(
                    "몸무게를 저장하지 않았어요", "몸무게 값이 올바르지 않아요. 다시 알려 주세요."
                )
            )
            continue
        day, ok = _day(mention.date_expression, ctx.today)
        if not ok or day is None:
            result.extend(
                _not_saved(
                    "몸무게를 저장하지 않았어요", "날짜를 정확히 알려 주세요. 예: 오늘, 12월 14일"
                )
            )
            continue
        row = service.add_weight(
            ctx.db,
            ctx.user_id,
            ctx.pet.id,
            measured_on=day,
            weight_kg=kg,
            source=WeightSource.CHAT,
            today=ctx.today,
            source_message_id=source_message_id,
            raw_text=text,
        )
        line = f"{day.month}월 {day.day}일 몸무게 {kg.normalize():f}kg을 기록했어요."
        result.lines.append(line)
        result.cards.append(
            Card(
                kind="saved",
                title="몸무게를 기록했어요",
                body=line,
                refs=[Ref(type="weight", id=row.id, date=day.isoformat())],
                fields={"weight_kg": str(kg), "date": day.isoformat()},
                actions=[CardAction(id="open", label="건강 기록 보기", kind="open")],
            )
        )

    for mention in found.notes[:3]:
        day, ok = _day(mention.date_expression, ctx.today)
        if not ok or day is None or not mention.text.strip():
            result.extend(
                _not_saved(
                    "건강 메모를 저장하지 않았어요", "날짜를 정확히 알려 주세요. 예: 오늘, 어제"
                )
            )
            continue
        row = service.add_note(
            ctx.db,
            ctx.user_id,
            ctx.pet.id,
            noted_on=day,
            kind=mention.kind,
            text=mention.text,
            today=ctx.today,
            source_message_id=source_message_id,
        )
        saved_symptom |= mention.kind == "symptom"
        line = f"{day.month}월 {day.day}일 건강 메모를 기록했어요."
        result.lines.append(line)
        result.cards.append(
            Card(
                kind="saved",
                title="건강 메모를 기록했어요",
                body=row.text,
                refs=[Ref(type="health_note", id=row.id, date=day.isoformat())],
                fields={"kind": row.kind, "date": day.isoformat()},
                actions=[CardAction(id="open", label="건강 기록 보기", kind="open")],
            )
        )

    if not result.cards:
        return _not_saved(
            "건강 기록을 찾지 못했어요",
            "몸무게나 증상·투약을 알려 주시면 기록할게요. 예: 오늘 몸무게 4.2kg",
        )
    if saved_symptom:
        result.lines.append(SYMPTOM_CARE)
    return result


def attach_document(ctx: ChatContext, doc_id: uuid.UUID) -> tuple[TempDocument, HandlerResult]:
    """The user attached an uploaded document to a chat message."""
    doc = documents.get_owned(ctx.db, ctx.user_id, doc_id)
    if doc.pet_id != ctx.pet.id:
        raise AppError(404, "not_found", "찾을 수 없어요.")
    status = DocStatus(doc.status)
    if status == DocStatus.REVIEW or status == DocStatus.NEEDS_CONFIRMATION:
        title = (
            "진단서 정리 결과를 확인해 주세요"
            if status == DocStatus.REVIEW
            else "문서를 읽기 전에 확인이 필요해요"
        )
        body = "아직 저장하지 않았어요. 내용을 확인하고 수정한 뒤 승인하면 진료 기록으로 저장돼요."
        card = Card(
            kind="draft",
            title=title,
            body=body,
            refs=[Ref(type="medical_document", id=doc.id)],
            fields={"status": status.value},
            actions=[CardAction(id="open", label="확인하러 가기", kind="open")],
        )
    elif status == DocStatus.APPROVED:
        body = "이미 진료 기록으로 저장한 문서예요."
        card = Card(kind="notice", title="이미 저장한 문서예요", body=body)
    else:
        body = "이 문서는 정리하지 못했어요. 사진을 다시 올려 주세요."
        card = Card(kind="failed", title="문서를 정리하지 못했어요", body=body)
    return doc, HandlerResult(lines=[body], cards=[card])
