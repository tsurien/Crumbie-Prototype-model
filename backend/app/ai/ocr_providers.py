"""Which OCR adapter the API uses (DECISIONS.md D-08, S9-02).

Only the offline demo adapter exists in this prototype. A real adapter (local PaddleOCR first,
then CLOVA OCR) implements `OCRProvider` and is selected here; nothing else changes.
"""

from datetime import timedelta

from app.ai.ocr import FakeOCRProvider, OCRProvider
from app.core.models import utcnow

_SAMPLE = """크럼비 동물병원
진료일: {day}
보호자: 홍길동  연락처 010-1234-5678
주소: 서울특별시 양천구 신정로 123
몸무게: 4.2kg
검사 종류: 혈액검사
ALT: 45 U/L
BUN: 18 mg/dL
소견: 특이 사항 없음, 2주 뒤 재검
"""


def get_ocr() -> OCRProvider:
    """FastAPI dependency. Tests override it. Demo text only, NOT a real reading of the image."""
    day = (utcnow() - timedelta(days=3)).date().isoformat()
    return FakeOCRProvider(text=_SAMPLE.format(day=day), confidence=0.95)
