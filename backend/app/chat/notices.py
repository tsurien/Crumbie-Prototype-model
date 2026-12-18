"""Replies for intents that later steps implement, and scope guidance (FR-010).

No LLM text here: fixed wording, so nothing medical can be generated (NFR-020, NFR-022).
"""

from app.chat.context import HandlerResult
from app.chat.schemas import Card

EXAMPLES = [
    "어제 저녁에 초코랑 공원에서 30분 산책했어",
    "오늘 오전에 동물병원 다녀왔어",
    "지난 토요일에 미용했어",
    "포도 먹어도 돼?",
    "다음 주 화요일 병원 예약 알려줘 (준비 중)",
]

WELCOME = (
    "반려동물과의 하루를 말해 주시면 기록으로 정리해 드려요. "
    "산책·병원·미용 같은 활동을 편하게 적어 주세요. "
    "진단·처방이나 자유 대화는 지원하지 않아요."
)

_COMING_SOON = {
    "diary": ("다이어리 만들기는 준비 중이에요", "다이어리 작성 요청은 곧 지원할게요."),
}

SCOPE_TEXT = (
    "크럼비 챗봇은 활동 기록, 건강·일정·다이어리, 음식·질병 정보 질문을 도와요. "
    "진단·처방이나 자유 대화는 지원하지 않아요."
)


def coming_soon(intent: str) -> HandlerResult:
    title, body = _COMING_SOON[intent]
    return HandlerResult(
        lines=[body],
        cards=[Card(kind="notice", title=title, body=body, fields={"intent": intent})],
    )


DOCUMENT_HOWTO = (
    "진단서·검사결과지·처방전은 사진으로 올려 주세요. 읽어서 정리한 초안을 보여 드리고, "
    "확인하고 승인하면 그때 저장해요."
)


def document_howto() -> HandlerResult:
    return HandlerResult(
        lines=[DOCUMENT_HOWTO],
        cards=[
            Card(
                kind="notice",
                title="문서 사진을 올려 주세요",
                body=DOCUMENT_HOWTO,
                fields={"intent": "document"},
            )
        ],
    )


def out_of_scope() -> HandlerResult:
    return HandlerResult(
        lines=[SCOPE_TEXT],
        cards=[
            Card(
                kind="notice",
                title="이렇게 말해 보세요",
                body=SCOPE_TEXT,
                fields={"intent": "other", "examples": EXAMPLES[:3]},
            )
        ],
    )


HEALTH_NOT_SAVED = (
    "증상·투약·몸무게 같은 건강 기록은 곧 지원할게요. 이 부분은 아직 저장하지 않았어요."
)


def health_not_saved() -> HandlerResult:
    return HandlerResult(
        lines=[HEALTH_NOT_SAVED],
        cards=[
            Card(
                kind="notice",
                title="건강 기록은 준비 중이에요",
                body=HEALTH_NOT_SAVED,
                fields={"intent": "record", "part": "health"},
            )
        ],
    )
