"""Structured outputs the chatbot asks the LLM for (prompts intent_classify, record_extract).

Kept free of length/range constraints so the JSON schema stays valid for OpenAI strict mode;
the chat service sanitizes values after validation (DECISIONS.md S6-05).
"""

from typing import Literal

from pydantic import BaseModel, Field

Intent = Literal[
    "record",  # life record: walk, vet visit, grooming, other activity, health statement
    "document",  # medical certificate / test result (step 9)
    "schedule",  # future plan or reminder (step 12)
    "diary",  # diary request (step 11)
    "food_question",  # "can my pet eat X?" (step 10)
    "food_intake",  # "my pet ate X" (step 10 warning)
    "disease_question",  # general disease information (step 10)
    "photo_search",  # find photos (P1, step 8)
    "other",  # chit-chat, diagnosis/prescription requests, anything out of scope
]
INTENTS: tuple[str, ...] = Intent.__args__  # type: ignore[attr-defined]


class IntentResult(BaseModel):
    intents: list[Intent] = Field(
        description="입력에 들어 있는 요청 종류. 여러 개면 모두, 입력에 나온 순서대로"
    )


RecordType = Literal["walk", "vet", "grooming", "other", "unclear"]


class RecordItem(BaseModel):
    type: RecordType = Field(
        description="walk 산책, vet 동물병원 방문, grooming 미용, other 그 밖의 활동, "
        "unclear 어떤 활동인지 입력만으로 알 수 없음"
    )
    title: str = Field(description="15자 이내 한국어 제목. 입력에 있는 말로만")
    description: str = Field(description="사용자가 말한 내용을 짧게 정리. 새 사실을 더하지 않음")
    date_expression: str | None = Field(
        description="날짜를 나타내는 사용자 표현 그대로 (예: '어제', '지난 토요일'). 없으면 null"
    )
    time_expression: str | None = Field(
        description="시간대 표현 그대로 (예: '저녁', '오전'). 없으면 null"
    )
    clock_time: str | None = Field(
        description="오전·오후가 분명한 시각만 24시간 'HH:MM'. 애매하면 null"
    )
    tags: list[str] = Field(description="입력 글에 나온 장소·대상·특징 단어 (최대 5개)")


class RecordExtraction(BaseModel):
    items: list[RecordItem] = Field(description="입력에 있는 서로 다른 활동. 없으면 빈 배열")
    health_mentioned: bool = Field(description="증상·투약·몸무게 같은 건강 관련 진술이 있으면 true")


SearchField = Literal["date", "keywords", "activity_types", "tags"]
SearchActivityType = Literal["walk", "vet", "grooming", "other"]


class PhotoSearchEdit(BaseModel):
    """How the user's new words change the current photo-search conditions (FR-062, FR-066).

    Only changes are returned; the server applies them to the stored conditions.
    """

    reset: bool = Field(description="이전 조건과 상관없는 완전히 새로운 검색이면 true")
    date_from: str | None = Field(
        description="기간을 새로 정하거나 바꾸면 시작일 YYYY-MM-DD. 기간 언급이 없으면 null"
    )
    date_to: str | None = Field(
        description="기간을 새로 정하거나 바꾸면 종료일 YYYY-MM-DD. 기간 언급이 없으면 null"
    )
    add_keywords: list[str] = Field(
        description="새로 더할 장소·상황 단어 (예: 바다, 공원). 활동 유형·태그는 제외"
    )
    add_activity_types: list[SearchActivityType] = Field(
        description="새로 더할 활동 유형. walk 산책, vet 병원, grooming 미용, other 그 밖의 활동"
    )
    add_tags: list[str] = Field(description="사용자가 태그라고 말한 단어 (# 없이)")
    remove_keywords: list[str] = Field(description="조건에서 뺄 단어")
    remove_activity_types: list[SearchActivityType] = Field(description="조건에서 뺄 활동 유형")
    remove_tags: list[str] = Field(description="조건에서 뺄 태그")
    clear: list[SearchField] = Field(
        description="그 종류의 조건을 통째로 지우라는 말이면 종류 이름 "
        "(date 기간, keywords 단어, activity_types 활동 유형, tags 태그)"
    )


class MedicalItem(BaseModel):
    name: str = Field(description="검사 항목·약·백신 이름 (문서에 적힌 그대로)")
    value: str = Field(description="수치·용량·횟수 (문서 그대로). 없으면 빈 문자열")
    note: str = Field(description="문서에 적힌 비고. 없으면 빈 문자열")


class MedicalExtraction(BaseModel):
    """Structured reading of a masked medical document (prompt medical_extract, step 9)."""

    visited_on: str | None = Field(description="YYYY-MM-DD. 문서에 없거나 불확실하면 null")
    hospital_name: str = Field(description="병원 이름. 없으면 빈 문자열")
    kind: Literal["consultation", "test", "prescription", "vaccination"] = Field(
        description="vaccination 접종, prescription 처방, test 검사 결과, consultation 그 밖"
    )
    summary: str = Field(description="문서에 적힌 내용을 200자 이내로 옮김. 새 내용 금지")
    items: list[MedicalItem] = Field(description="검사 항목·약·백신 목록")
    weight_kg: float | None = Field(description="문서에 kg로 적힌 몸무게. 없으면 null")


WeightUnitState = Literal["kg", "no_unit"]


class WeightMention(BaseModel):
    value: float = Field(description="말한 숫자 그대로")
    unit: Literal["kg", "g", "none"] = Field(
        description="말한 단위. kg/킬로는 kg, g/그램은 g, 단위를 말하지 않았으면 none"
    )
    date_expression: str | None = Field(description="날짜 표현 그대로. 없으면 null")


class NoteMention(BaseModel):
    kind: Literal["symptom", "medication", "other"] = Field(
        description="symptom 증상, medication 투약·복용, other 그 밖의 건강 관련 말"
    )
    text: str = Field(description="사용자가 말한 내용을 짧게 정리. 진단·원인 추측 금지")
    date_expression: str | None = Field(description="날짜 표현 그대로. 없으면 null")


class HealthExtraction(BaseModel):
    """Health statements in a chat message (prompt health_extract, step 9)."""

    weights: list[WeightMention]
    notes: list[NoteMention]


class ScheduleItem(BaseModel):
    title: str = Field(description="20자 이내 제목. 입력에 있는 말로만")
    type: Literal["walk", "vet", "grooming", "health", "other"] = Field(
        description="walk 산책, vet 병원·접종, grooming 미용, health 약·영양제, other 그 밖"
    )
    date_expression: str | None = Field(
        description="첫 일정 날짜 표현 그대로 (예: '다음 주 화요일'). 없으면 null"
    )
    clock_time: str | None = Field(
        description="오전·오후가 분명한 시각만 24시간 'HH:MM'. 애매하거나 없으면 null"
    )
    repeat_freq: Literal["none", "daily", "weekly", "monthly", "yearly"] = Field(
        description="반복하지 않으면 none"
    )
    repeat_interval: int = Field(description="간격. 기본 1")
    repeat_weekdays: list[Literal["MO", "TU", "WE", "TH", "FR", "SA", "SU"]] = Field(
        description="매주 반복일 때 요일. 없으면 빈 배열"
    )


class ScheduleExtraction(BaseModel):
    """Plans and reminders in a chat message (prompt schedule_extract, step 12)."""

    items: list[ScheduleItem]


RagStatus = Literal["asking", "ate", "maybe_ate", "not_ate", "mention"]


class RagExtraction(BaseModel):
    """What the user asked about food or a disease (prompt rag_extract). Subject only: the
    answer itself is never written by the model (DECISIONS.md S10-01)."""

    subject: str | None = Field(
        description="음식 또는 질병의 이름만. 반려동물 이름·조사·수식어는 뺀다. 없으면 null"
    )
    status: RagStatus = Field(
        description="asking 먹어도 되는지·병이 무엇인지 묻는 말, ate 먹었다고 분명히 말함, "
        "maybe_ate 먹었는지 확실하지 않음, not_ate 먹지 않았음, mention 그 밖의 언급"
    )
    asks_diagnosis_or_prescription: bool = Field(
        description="병이 맞는지 진단해 달라거나, 어떤 약·용량·치료를 알려 달라는 요청이면 true"
    )
