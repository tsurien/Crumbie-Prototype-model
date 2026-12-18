"""Speech-to-text adapters. Audio is only held in memory during a request."""

from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Protocol

from app.core.config import Settings, get_settings
from app.core.errors import AppError


@dataclass(frozen=True)
class Transcript:
    text: str


class STTProvider(Protocol):
    async def transcribe(
        self, audio: bytes, mime_type: str, language: str = "ko"
    ) -> Transcript: ...


@dataclass
class FakeSTTProvider:
    """Only for tests or an explicitly selected fake provider."""

    text: str = ""

    async def transcribe(self, audio: bytes, mime_type: str, language: str = "ko") -> Transcript:
        return Transcript(text=self.text)


class UnavailableSTTProvider:
    async def transcribe(self, audio: bytes, mime_type: str, language: str = "ko") -> Transcript:
        raise AppError(
            503, "stt_unconfigured", "음성 변환 설정이 준비되지 않았어요. 글로 입력해 주세요."
        )


class OpenAISTTProvider:
    """gpt-transcribe uses the plural languages field; automatic retries stay off."""

    def __init__(self, settings: Settings, client: Any = None) -> None:
        from openai import AsyncOpenAI

        self.model = settings.stt_model
        self.timeout = settings.stt_timeout_seconds
        self.client = client or AsyncOpenAI(
            api_key=settings.openai_api_key.get_secret_value() if settings.openai_api_key else "",
            base_url=settings.openai_base_url,
            max_retries=0,
        )

    async def transcribe(self, audio: bytes, mime_type: str, language: str = "ko") -> Transcript:
        import openai

        try:
            response = await self.client.audio.transcriptions.create(
                model=self.model,
                file=("recording.wav", audio, mime_type),
                languages=[language],
                response_format="json",
                timeout=self.timeout,
            )
        except (
            openai.APITimeoutError,
            openai.APIConnectionError,
            openai.RateLimitError,
            openai.InternalServerError,
        ) as exc:
            raise AppError(
                503,
                "stt_unavailable",
                "음성을 변환하지 못했어요. 다시 녹음하거나 글로 입력해 주세요.",
            ) from exc
        except openai.APIStatusError as exc:
            raise AppError(
                503, "stt_provider_error", "음성 변환을 사용할 수 없어요. 글로 입력해 주세요."
            ) from exc
        except Exception as exc:
            raise AppError(
                503, "stt_unavailable", "음성을 변환하지 못했어요. 글로 입력해 주세요."
            ) from exc
        text = getattr(response, "text", None)
        if not isinstance(text, str):
            raise AppError(
                502, "stt_invalid_response", "음성을 변환하지 못했어요. 글로 입력해 주세요."
            )
        return Transcript(text=text)


def build_stt(settings: Settings) -> STTProvider:
    mode = settings.stt_provider
    if mode == "fake":
        return FakeSTTProvider()
    if mode == "openai" or (mode == "auto" and settings.effective_llm_provider == "openai"):
        if settings.openai_api_key is None:
            return UnavailableSTTProvider()
        return OpenAISTTProvider(settings)
    return UnavailableSTTProvider()


@lru_cache
def get_stt() -> STTProvider:
    return build_stt(get_settings())
