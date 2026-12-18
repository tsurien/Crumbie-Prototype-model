"""Authenticated, bounded transcription with no server-side audio or text retention."""

import asyncio
from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.ai.stt import STTProvider, get_stt
from app.core import idempotency
from app.core.db import get_db
from app.core.errors import ERROR_RESPONSES, AppError
from app.core.idempotency import idempotency_header
from app.core.security import CurrentPrincipal
from app.core.timeutil import Now
from app.voice.schemas import TranscriptionOut
from app.voice.service import MAX_AUDIO_BYTES, validate_audio, validate_transcript

router = APIRouter(prefix="/api/v1/voice-transcriptions", tags=["voice"], responses=ERROR_RESPONSES)
DbSession = Annotated[Session, Depends(get_db)]
Provider = Annotated[STTProvider, Depends(get_stt)]
IdempotencyKey = Annotated[str, Depends(idempotency_header)]
MAX_REQUEST_BYTES = MAX_AUDIO_BYTES + 64 * 1024


async def _read_audio(request: Request) -> tuple[bytes, str]:
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
        raise AppError(415, "voice_format", "음성 파일을 다시 보내 주세요.")

    async def bounded() -> AsyncGenerator[bytes, None]:
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_REQUEST_BYTES:
                raise AppError(413, "voice_too_large", "음성은 10MB 이하여야 해요.")
            yield chunk

    parser = MultiPartParser(request.headers, bounded(), max_files=1, max_fields=0)
    # Requests are bounded before reaching this threshold: SpooledTemporaryFile stays in RAM.
    parser.spool_max_size = MAX_REQUEST_BYTES + 1
    try:
        form = await parser.parse()
    except MultiPartException as exc:
        raise AppError(400, "voice_upload_invalid", "음성 파일을 다시 보내 주세요.") from exc
    try:
        values = form.getlist("audio")
        if len(form) != 1 or len(values) != 1 or not isinstance(values[0], UploadFile):
            raise AppError(400, "voice_upload_invalid", "음성 파일을 다시 보내 주세요.")
        upload = values[0]
        return await upload.read(MAX_AUDIO_BYTES + 1), upload.content_type or ""
    finally:
        await form.close()


async def _await_transcription(
    request: Request, provider: STTProvider, audio: bytes, mime: str
) -> str:
    async def watch_disconnect() -> None:
        while not await request.is_disconnected():
            await asyncio.sleep(0.1)

    task = asyncio.create_task(provider.transcribe(audio, mime, "ko"))
    watcher = asyncio.create_task(watch_disconnect())
    try:
        done, _ = await asyncio.wait((task, watcher), return_when=asyncio.FIRST_COMPLETED)
        if task in done:
            return validate_transcript(task.result().text)
        raise AppError(499, "voice_cancelled", "음성 변환이 취소됐어요.")
    finally:
        for pending in (task, watcher):
            if not pending.done():
                pending.cancel()
        await asyncio.gather(task, watcher, return_exceptions=True)


@router.post(
    "",
    response_model=TranscriptionOut,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["audio"],
                        "properties": {"audio": {"type": "string", "format": "binary"}},
                    }
                }
            },
        }
    },
)
async def transcribe(
    request: Request,
    response: Response,
    principal: CurrentPrincipal,
    db: DbSession,
    provider: Provider,
    key: IdempotencyKey,
    now: Now,
) -> TranscriptionOut:
    audio, mime = await _read_audio(request)
    validate_audio(audio, mime)
    # Only the request key is recorded, never audio bytes, audio hashes, or a transcript.
    try:
        claim = idempotency.begin(
            db, principal.user_id, key, idempotency.request_hash("voice"), now
        )
    except idempotency.Replay as exc:
        raise AppError(
            409, "voice_already_processed", "변환이 끝난 요청이에요. 다시 녹음해 주세요."
        ) from exc
    try:
        text = await _await_transcription(request, provider, audio, mime)
        idempotency.complete(db, claim, 200, {"completed": True})
        db.commit()
        response.headers["Cache-Control"] = "no-store"
        return TranscriptionOut(transcript=text)
    except BaseException:
        idempotency.abandon(db, claim)
        raise
