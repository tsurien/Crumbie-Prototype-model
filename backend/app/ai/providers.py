"""LLM provider adapters: a raw call to one model, nothing else.

Retries, budgets, masking, guardrails and logging live in `app.ai.llm.LLMClient`.
"""

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from app.ai.errors import PermanentProviderError, TransientProviderError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass(frozen=True)
class ProviderRequest:
    model: str
    instructions: str
    input_text: str
    max_output_tokens: int
    timeout_seconds: float
    json_schema: dict[str, Any] | None = None
    schema_name: str | None = None
    # Prompt reference, only for fakes and logs.
    prompt_ref: str = ""


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    usage: Usage
    model: str


class LLMProvider(Protocol):
    name: str

    def complete(self, request: ProviderRequest) -> ProviderResponse: ...


# --- OpenAI --------------------------------------------------------------------------------


class OpenAIProvider:
    """OpenAI Responses API (DECISIONS.md D-05). Requests are not stored by OpenAI (store=False)."""

    name = "openai"

    def __init__(self, api_key: str, base_url: str | None = None, http_client: Any = None) -> None:
        """http_client: optional HTTP client for the SDK (tests pass one with a mock transport)."""
        from openai import OpenAI

        # SDK retries are off: LLMClient owns retry policy and the circuit breaker.
        self._client = OpenAI(
            api_key=api_key, base_url=base_url, max_retries=0, http_client=http_client
        )

    def complete(self, request: ProviderRequest) -> ProviderResponse:
        import openai

        kwargs: dict[str, Any] = {
            "model": request.model,
            "instructions": request.instructions,
            "input": request.input_text,
            "max_output_tokens": request.max_output_tokens,
            "timeout": request.timeout_seconds,
            "store": False,
        }
        if request.json_schema is not None:
            kwargs["text"] = {
                "format": {
                    "type": "json_schema",
                    "name": request.schema_name or "output",
                    "schema": request.json_schema,
                    "strict": True,
                }
            }
        try:
            response = self._client.responses.create(**kwargs)
        except (
            openai.APITimeoutError,
            openai.APIConnectionError,
            openai.RateLimitError,
            openai.InternalServerError,
        ) as exc:
            raise TransientProviderError(type(exc).__name__) from exc
        except openai.APIStatusError as exc:
            raise PermanentProviderError(f"{type(exc).__name__} {exc.status_code}") from exc

        usage = response.usage
        return ProviderResponse(
            text=response.output_text or "",
            usage=Usage(
                input_tokens=usage.input_tokens if usage else 0,
                output_tokens=usage.output_tokens if usage else 0,
            ),
            model=response.model,
        )


# --- Fake (tests and offline development) -------------------------------------------------------

FakeHandler = Callable[[ProviderRequest], str | None]  # None = use the default output


@dataclass
class FakeProvider:
    """Offline provider driven by scripted outputs.

    - `script(...)` queues outputs (strings, or exceptions to raise) returned in order.
    - `handler` answers when the queue is empty, e.g. per prompt name.
    - Every request is kept in `calls`, so tests can check what would have been sent.
    """

    name: str = "fake"
    handler: FakeHandler | None = None
    queue: list[str | Exception] = field(default_factory=list)
    calls: list[ProviderRequest] = field(default_factory=list)

    def script(self, *outputs: str | Exception | dict[str, Any]) -> "FakeProvider":
        for output in outputs:
            self.queue.append(
                json.dumps(output, ensure_ascii=False) if isinstance(output, dict) else output
            )
        return self

    def complete(self, request: ProviderRequest) -> ProviderResponse:
        self.calls.append(request)
        if self.queue:
            item = self.queue.pop(0)
            if isinstance(item, Exception):
                raise item
            text = item
        else:
            handled = self.handler(request) if self.handler is not None else None
            text = handled if handled is not None else _default_fake_output(request)
        usage = Usage(
            input_tokens=len(request.input_text) // 4 + 1, output_tokens=len(text) // 4 + 1
        )
        return ProviderResponse(text=text, usage=usage, model=f"fake:{request.model}")


def _default_fake_output(request: ProviderRequest) -> str:
    if request.json_schema is None:
        return "(가짜 AI 응답) 실제 AI를 쓰려면 OPENAI_API_KEY를 설정하세요."
    # Minimal object with nulls / empty values that satisfies most schemas.
    properties = request.json_schema.get("properties", {})
    return json.dumps({key: None for key in properties}, ensure_ascii=False)
