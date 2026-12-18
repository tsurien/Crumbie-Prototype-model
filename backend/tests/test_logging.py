import json
import logging

import pytest

from app.core.logging import (
    JsonFormatter,
    RedactionFilter,
    RequestIdFilter,
    redact,
    request_id_var,
)


@pytest.mark.parametrize(
    ("raw", "leaked"),
    [
        ("contact owner@example.com now", "owner@example.com"),
        ("call 010-1234-5678", "010-1234-5678"),
        ("call 01012345678", "01012345678"),
        ("call +82 10-1234-5678", "10-1234-5678"),
        ("clinic 02-123-4567", "02-123-4567"),
        ("Authorization: Bearer abc.def.ghi", "abc.def.ghi"),
        ("token=eyJhbGciOi.eyJzdWIiOi.c2lnbmF0dXJl", "eyJzdWIiOi"),
        ("key sk-proj-ABCDEFGHIJKLMNOPQRSTUV", "ABCDEFGHIJKLMNOPQRSTUV"),
        ('{"password": "hunter2"}', "hunter2"),
        ("password=hunter2&x=1", "hunter2"),
        ("/api/v1/public/diary-shares/test-secret/photos/123", "test-secret"),
        ("/api/v1/public/shares/photo-secret", "photo-secret"),
    ],
)
def test_redact_removes_personal_data_and_secrets(raw: str, leaked: str) -> None:
    assert leaked not in redact(raw)


def test_redact_keeps_ordinary_text() -> None:
    text = "초코가 30분 산책했어요 (2026-12-09, 4.2kg)"
    assert redact(text) == text


def _format(record: logging.LogRecord) -> dict:
    RequestIdFilter().filter(record)
    RedactionFilter().filter(record)
    return json.loads(JsonFormatter().format(record))


def test_json_log_includes_request_id_and_redacted_extras() -> None:
    token = request_id_var.set("trace-json0001")
    try:
        record = logging.LogRecord(
            "app.test", logging.INFO, __file__, 1, "user %s logged in", ("a@b.com",), None
        )
        record.user = {"email": "a@b.com", "steps": 3}
        payload = _format(record)
    finally:
        request_id_var.reset(token)

    assert payload["request_id"] == "trace-json0001"
    assert payload["level"] == "INFO"
    assert "a@b.com" not in json.dumps(payload)
    assert payload["user"]["steps"] == 3


def test_json_log_redacts_exception_text() -> None:
    try:
        raise ValueError("bad token=supersecretvalue")
    except ValueError:
        import sys

        record = logging.LogRecord(
            "app.test", logging.ERROR, __file__, 1, "failed", None, sys.exc_info()
        )
    payload = _format(record)
    assert "supersecretvalue" not in payload["exc_info"]
