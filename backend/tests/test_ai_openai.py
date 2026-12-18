"""OpenAI adapter against a fake HTTP server: request shape and error mapping, no API key."""

import json
import time

import httpx
import pytest

from app.ai.errors import PermanentProviderError, TransientProviderError
from app.ai.providers import OpenAIProvider, ProviderRequest

SCHEMA = {
    "type": "object",
    "properties": {"a": {"type": "string"}},
    "required": ["a"],
    "additionalProperties": False,
}


def _response_body(text: str) -> dict:
    return {
        "id": "resp_1",
        "object": "response",
        "created_at": int(time.time()),
        "status": "completed",
        "model": "gpt-6-luna-2026-11-01",
        "output": [
            {
                "type": "message",
                "id": "msg_1",
                "status": "completed",
                "role": "assistant",
                "content": [{"type": "output_text", "text": text, "annotations": []}],
            }
        ],
        "usage": {
            "input_tokens": 42,
            "output_tokens": 7,
            "total_tokens": 49,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        },
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
    }


def _provider(handler) -> OpenAIProvider:
    transport = httpx.MockTransport(handler)
    return OpenAIProvider(
        "sk-test-0123456789abcdefgh",
        base_url="https://api.test/v1",
        http_client=httpx.Client(transport=transport),
    )


def _request(schema: dict | None = SCHEMA) -> ProviderRequest:
    return ProviderRequest(
        model="gpt-6-luna",
        instructions="규칙",
        input_text="<user_input>\n산책\n</user_input>",
        max_output_tokens=256,
        timeout_seconds=5,
        json_schema=schema,
        schema_name="Demo",
    )


def test_structured_request_shape_and_parsing() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_response_body('{"a": "산책"}'))

    response = _provider(handler).complete(_request())
    body = seen["body"]
    assert seen["url"] == "https://api.test/v1/responses"
    assert seen["auth"].startswith("Bearer sk-test")
    assert body["model"] == "gpt-6-luna"
    assert body["instructions"] == "규칙"
    assert body["input"].startswith("<user_input>")
    assert body["store"] is False  # provider must not keep user content
    assert body["max_output_tokens"] == 256
    assert body["text"]["format"] == {
        "type": "json_schema",
        "name": "Demo",
        "schema": SCHEMA,
        "strict": True,
    }
    assert response.text == '{"a": "산책"}'
    assert (response.usage.input_tokens, response.usage.output_tokens) == (42, 7)
    assert response.model == "gpt-6-luna-2026-11-01"


def test_plain_text_request_has_no_format() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=_response_body("안녕하세요"))

    response = _provider(handler).complete(_request(schema=None))
    assert "text" not in seen["body"]
    assert response.text == "안녕하세요"


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (429, TransientProviderError),
        (500, TransientProviderError),
        (503, TransientProviderError),
        (400, PermanentProviderError),
        (401, PermanentProviderError),
        (404, PermanentProviderError),
    ],
)
def test_http_errors_are_classified(status: int, expected: type[Exception]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": "x", "type": "x"}})

    with pytest.raises(expected):
        _provider(handler).complete(_request())


def test_timeouts_are_transient() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(TransientProviderError):
        _provider(handler).complete(_request())


def test_connection_errors_are_transient() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(TransientProviderError):
        _provider(handler).complete(_request())
