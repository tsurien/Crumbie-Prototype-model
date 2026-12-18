"""Validate bounded PCM audio without persisting the original."""

import io
import wave

from app.chat.models import CONTENT_MAX
from app.core.errors import AppError

MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_SECONDS = 30


def validate_audio(audio: bytes, mime: str) -> float:
    if mime.lower() not in {"audio/wav", "audio/wave", "audio/x-wav"}:
        raise AppError(415, "voice_format", "지원하지 않는 음성 형식이에요. 다시 녹음해 주세요.")
    if len(audio) > MAX_AUDIO_BYTES:
        raise AppError(413, "voice_too_large", "음성은 10MB 이하여야 해요.")
    try:
        with wave.open(io.BytesIO(audio), "rb") as wav:
            frames = wav.getnframes()
            rate = wav.getframerate()
            if (
                wav.getnchannels() != 1
                or wav.getsampwidth() != 2
                or wav.getcomptype() != "NONE"
                or not 8_000 <= rate <= 48_000
                or not frames
            ):
                raise ValueError("unsupported PCM")
            duration = frames / rate
            if duration > MAX_SECONDS:
                raise AppError(413, "voice_too_long", "녹음은 30초까지만 할 수 있어요.")
            if len(wav.readframes(frames)) != frames * 2:
                raise ValueError("truncated audio")
            return duration
    except (EOFError, wave.Error, ValueError, OSError) as exc:
        raise AppError(422, "voice_invalid", "음성을 읽지 못했어요. 다시 녹음해 주세요.") from exc


def validate_transcript(text: str) -> str:
    result = text.strip()
    if not result:
        raise AppError(
            422, "voice_empty", "말소리를 알아듣지 못했어요. 다시 녹음하거나 글로 입력해 주세요."
        )
    if len(result) > CONTENT_MAX:
        raise AppError(
            422, "voice_transcript_too_long", "전사문이 너무 길어요. 더 짧게 나눠 녹음해 주세요."
        )
    return result
