"""Grounded diary drafting behind the AI interface."""

import json
import time
from collections import defaultdict
from typing import Any

from pydantic import BaseModel, Field

from app.ai.errors import AIError, AIOutputError
from app.ai.llm import LLMClient
from app.ai.providers import FakeProvider

BATCH_SIZE = 50
MAX_TOTAL_TOKENS = 100_000
MAX_SECONDS = 300
MAX_PARAGRAPHS = 100


class DiaryGenerationLimitError(AIError):
    def __init__(self) -> None:
        super().__init__(
            422, "diary_generation_limit", "기록 범위가 넓어요. 기간을 줄여 다시 시도해 주세요."
        )


class GeneratedParagraph(BaseModel):
    text: str = Field(min_length=1, max_length=1500)
    source_keys: list[str] = Field(min_length=1, max_length=10)


class GeneratedBatch(BaseModel):
    paragraphs: list[GeneratedParagraph] = Field(max_length=8)


class VerificationItem(BaseModel):
    index: int
    supported: bool


class VerificationBatch(BaseModel):
    items: list[VerificationItem]


def _offline(facts: list[dict[str, str]], topic: str) -> list[dict[str, Any]]:
    chosen = [fact for fact in facts if not topic or topic.casefold() in fact["text"].casefold()]
    if len(chosen) > MAX_PARAGRAPHS:
        raise DiaryGenerationLimitError()
    return [
        {"text": fact["text"], "sources": [{"type": fact["type"], "id": fact["id"]}]}
        for fact in chosen
    ]


def generate(llm: LLMClient, facts: list[dict[str, str]], topic: str) -> list[dict[str, Any]]:
    """Generate per-month batches and reject any unsupported or unreferenced result."""
    if (
        isinstance(llm.provider, FakeProvider)
        and not llm.provider.queue
        and (
            llm.provider.handler is None
            or getattr(llm.provider.handler, "__module__", "") == "app.ai.fake_rules"
        )
    ):
        return _offline(facts, topic)
    groups: dict[str, list[dict[str, str]]] = defaultdict(list)
    for fact in facts:
        groups[fact["date"][:7]].append(fact)
    result: list[dict[str, Any]] = []
    started = time.monotonic()
    used = 0
    for month in sorted(groups):
        group = groups[month]
        for offset in range(0, len(group), BATCH_SIZE):
            if time.monotonic() - started > MAX_SECONDS or used >= MAX_TOTAL_TOKENS:
                raise DiaryGenerationLimitError()
            batch = group[offset : offset + BATCH_SIZE]
            keyed = {str(i): fact for i, fact in enumerate(batch)}
            request = {
                "topic": topic,
                "records": [{"key": key, **fact} for key, fact in keyed.items()],
            }
            draft = llm.generate_structured(
                "diary_generate",
                json.dumps(request, ensure_ascii=False),
                GeneratedBatch,
                tier="main",
            )
            used += draft.info.usage.total
            if not draft.value.paragraphs:
                continue
            checks = []
            for index, paragraph in enumerate(draft.value.paragraphs):
                if any(key not in keyed for key in paragraph.source_keys):
                    raise AIOutputError()
                checks.append(
                    {
                        "index": index,
                        "text": paragraph.text,
                        "records": [keyed[key] for key in paragraph.source_keys],
                    }
                )
            if time.monotonic() - started > MAX_SECONDS or used >= MAX_TOTAL_TOKENS:
                raise DiaryGenerationLimitError()
            review = llm.generate_structured(
                "diary_verify",
                json.dumps(checks, ensure_ascii=False),
                VerificationBatch,
                tier="main",
            )
            used += review.info.usage.total
            verdicts = {item.index: item.supported for item in review.value.items}
            if (
                len(review.value.items) != len(checks)
                or set(verdicts) != set(range(len(checks)))
                or not all(verdicts.values())
            ):
                raise AIOutputError()
            for paragraph in draft.value.paragraphs:
                result.append(
                    {
                        "text": paragraph.text,
                        "sources": [
                            {"type": keyed[key]["type"], "id": keyed[key]["id"]}
                            for key in dict.fromkeys(paragraph.source_keys)
                        ],
                    }
                )
            if (
                len(result) > MAX_PARAGRAPHS
                or used > MAX_TOTAL_TOKENS
                or time.monotonic() - started > MAX_SECONDS
            ):
                raise DiaryGenerationLimitError()
    return result
