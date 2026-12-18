"""Cursor pagination (DECISIONS.md D-16): `?limit=20&cursor=<opaque>` -> `{items, next_cursor}`.

The cursor is the sort key of the last returned row, base64-encoded JSON. Clients treat it as
opaque.
"""

import base64
import binascii
import json
from typing import Annotated, Any

from fastapi import Query

from app.core.errors import AppError

DEFAULT_LIMIT = 20
MAX_LIMIT = 100

Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT, description="한 번에 받을 개수 (기본 20)")]
Cursor = Annotated[str | None, Query(description="이전 응답의 next_cursor. 첫 페이지는 비워 둔다")]


def encode_cursor(*values: Any) -> str:
    raw = json.dumps([str(v) for v in values], separators=(",", ":"))
    return base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")


def decode_cursor(cursor: str, size: int) -> list[str]:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        values = json.loads(base64.urlsafe_b64decode(padded.encode()).decode())
    except (binascii.Error, ValueError, UnicodeDecodeError) as exc:
        raise AppError(400, "invalid_cursor", "목록 위치 값이 올바르지 않아요.") from exc
    if not isinstance(values, list) or len(values) != size:
        raise AppError(400, "invalid_cursor", "목록 위치 값이 올바르지 않아요.")
    return [str(v) for v in values]
