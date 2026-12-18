"""Voice transcription: review first, memory-only audio, validation and safe retries."""

import asyncio
import io
import uuid
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.activities.models import Activity
from app.ai.budget import CircuitBreaker, InMemoryUsageStore
from app.ai.llm import LLMClient, get_llm
from app.ai.providers import FakeProvider
from app.ai.stt import OpenAISTTProvider, Transcript, get_stt
from app.chat.models import Message
from app.core.config import Settings
from app.core.errors import AppError
from app.core.idempotency import IdempotencyKey
from tests.auth_helpers import bearer, signup
from tests.chat_helpers import extraction, intents, item, new_conversation, register_pet, send


class FakeVoice:
    def __init__(self, text: str = "오늘 산책했어", *, fail: bool = False):
        self.text, self.fail, self.calls = text, fail, 0

    async def transcribe(self, audio: bytes, mime_type: str, language: str = "ko") -> Transcript:
        self.calls += 1
        if self.fail:
            raise AppError(503, "stt_unavailable", "음성 변환을 사용할 수 없어요.")
        return Transcript(self.text)


def wav(seconds: float = 0.1) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        stream.writeframes(b"\0\0" * int(seconds * 16000))
    return output.getvalue()


@pytest.fixture
def owner(client: TestClient) -> dict[str, str]:
    return bearer(signup(client)["access_token"])


@pytest.fixture
def voice(app: FastAPI) -> FakeVoice:
    fake = FakeVoice()
    app.dependency_overrides[get_stt] = lambda: fake
    return fake


def upload(
    client: TestClient,
    headers: dict[str, str],
    audio: bytes,
    *,
    key: str | None = None,
    mime: str = "audio/wav",
):
    return client.post(
        "/api/v1/voice-transcriptions",
        headers={**headers, "Idempotency-Key": key or str(uuid.uuid4())},
        files={"audio": ("recording.wav", audio, mime)},
    )


def test_review_then_submit_edited_voice_as_normal_chat(
    client: TestClient,
    app: FastAPI,
    settings: Settings,
    owner: dict[str, str],
    db_session: Session,
    voice: FakeVoice,
):
    pet = register_pet(client, owner)
    conv = new_conversation(client, owner)
    before = db_session.scalar(select(func.count()).select_from(Message))
    result = upload(client, owner, wav())
    assert result.status_code == 200, result.text
    assert result.json()["transcript"] == "오늘 산책했어"
    assert result.headers["cache-control"] == "no-store"
    assert db_session.scalar(select(func.count()).select_from(Message)) == before
    assert db_session.scalar(select(func.count()).select_from(Activity)) == 0
    fake = FakeProvider().script(intents("record"), extraction(item("walk", title="20분 산책")))
    llm = LLMClient(
        fake, settings, InMemoryUsageStore(), CircuitBreaker(100, 60), sleep=lambda _: None
    )
    app.dependency_overrides[get_llm] = lambda: llm
    sent = send(client, owner, conv, "오늘 20분 산책했어", input_source="voice")
    assert sent.status_code == 200, sent.text
    assert sent.json()["user_message"]["content"] == "오늘 20분 산책했어"
    activity = db_session.scalar(select(Activity))
    assert str(activity.pet_id) == pet
    assert activity.input_source == "voice"


def test_transcription_never_persists_voice_or_text_and_duplicate_is_not_rebilled(
    client: TestClient,
    owner: dict[str, str],
    db_session: Session,
    settings: Settings,
    voice: FakeVoice,
):
    root = Path(settings.storage_local_path)
    before = set(root.rglob("*")) if root.exists() else set()
    key = str(uuid.uuid4())
    assert upload(client, owner, wav(), key=key).status_code == 200
    replay = upload(client, owner, wav(), key=key)
    assert replay.status_code == 409
    assert voice.calls == 1
    assert (set(root.rglob("*")) if root.exists() else set()) == before
    claim = db_session.scalar(select(IdempotencyKey).where(IdempotencyKey.key == key))
    assert claim.response_body == {"completed": True}
    assert voice.text not in str(claim.response_body)


def test_rejects_invalid_duration_content_and_unauthenticated_upload(
    client: TestClient, owner: dict[str, str], voice: FakeVoice
):
    assert upload(client, owner, b"not wav").status_code == 422
    assert upload(client, owner, wav(), mime="text/plain").status_code == 415
    assert upload(client, owner, wav(30.1)).status_code == 413
    client.cookies.clear()
    assert upload(client, {}, wav()).status_code == 401
    assert voice.calls == 0


def test_provider_failure_leaves_no_voice_file_or_message(
    client: TestClient,
    owner: dict[str, str],
    settings: Settings,
    db_session: Session,
    voice: FakeVoice,
):
    voice.fail = True
    root = Path(settings.storage_local_path)
    before = set(root.rglob("*")) if root.exists() else set()
    response = upload(client, owner, wav())
    assert response.status_code == 503
    assert voice.calls == 1
    assert (set(root.rglob("*")) if root.exists() else set()) == before
    assert db_session.scalar(select(func.count()).select_from(Message)) == 0
    assert db_session.scalar(select(func.count()).select_from(IdempotencyKey)) == 0


def test_openai_adapter_uses_current_korean_language_parameter(settings: Settings):
    create = AsyncMock(return_value=SimpleNamespace(text="인식 결과"))
    client = SimpleNamespace(audio=SimpleNamespace(transcriptions=SimpleNamespace(create=create)))
    provider = OpenAISTTProvider(settings, client=client)
    result = asyncio.run(provider.transcribe(wav(), "audio/wav"))
    assert result.text == "인식 결과"
    assert create.call_args.kwargs["model"] == "gpt-transcribe"
    assert create.call_args.kwargs["languages"] == ["ko"]
    assert "language" not in create.call_args.kwargs


def test_cancelled_request_stops_inflight_transcription():
    from app.voice.router import _await_transcription

    class SlowVoice:
        cancelled = False

        async def transcribe(
            self, audio: bytes, mime_type: str, language: str = "ko"
        ) -> Transcript:
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                self.cancelled = True
                raise
            return Transcript("unexpected")

    async def disconnected() -> bool:
        return True

    voice = SlowVoice()
    request = SimpleNamespace(is_disconnected=disconnected)
    with pytest.raises(AppError) as error:
        asyncio.run(_await_transcription(request, voice, wav(), "audio/wav"))
    assert error.value.code == "voice_cancelled"
    assert voice.cancelled
