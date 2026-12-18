"""OCR interface. Real adapter (local PaddleOCR first, D-08) comes in step 9."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class OCRResult:
    text: str
    confidence: float  # 0..1, used to decide whether to hold the document (NFR-007)


class OCRProvider(Protocol):
    def read(self, image: bytes, mime_type: str) -> OCRResult: ...


@dataclass
class FakeOCRProvider:
    text: str = ""
    confidence: float = 0.99

    def read(self, image: bytes, mime_type: str) -> OCRResult:
        return OCRResult(text=self.text, confidence=self.confidence)
