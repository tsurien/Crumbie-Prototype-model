"""Speech transcription response."""

from pydantic import BaseModel, Field


class TranscriptionOut(BaseModel):
    transcript: str = Field(description="확인·수정 후 챗봇으로 보낼 전사문")
