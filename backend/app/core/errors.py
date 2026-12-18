"""One JSON error envelope for every failure (DECISIONS.md D-17).

{"error": {"code": "...", "message": "...", "details": [...], "request_id": "..."}}
Stack traces, exception messages and request input values are never returned.
"""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import REQUEST_ID_HEADER, get_request_id

logger = logging.getLogger(__name__)


class ErrorDetail(BaseModel):
    field: str | None = None
    message: str
    type: str | None = None


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[ErrorDetail] = []
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class AppError(Exception):
    """Raise from services for expected business errors."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: list[ErrorDetail] | None = None,
    ) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []


_STATUS_DEFAULTS: dict[int, tuple[str, str]] = {
    400: ("bad_request", "요청을 처리할 수 없어요."),
    401: ("unauthorized", "로그인이 필요해요."),
    403: ("forbidden", "이 작업을 할 권한이 없어요."),
    404: ("not_found", "찾을 수 없어요."),
    405: ("method_not_allowed", "지원하지 않는 요청 방식이에요."),
    409: ("conflict", "현재 상태에서는 처리할 수 없어요."),
    413: ("payload_too_large", "요청이 너무 커요."),
    415: ("unsupported_media_type", "지원하지 않는 형식이에요."),
    422: ("validation_error", "입력값을 확인해 주세요."),
    429: ("too_many_requests", "요청이 너무 많아요. 잠시 후 다시 시도해 주세요."),
    503: ("service_unavailable", "잠시 후 다시 시도해 주세요."),
}
_INTERNAL = ("internal_error", "일시적인 오류가 발생했어요. 잠시 후 다시 시도해 주세요.")


def _response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: list[ErrorDetail] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = get_request_id(request.scope)
    body = ErrorResponse(
        error=ErrorBody(code=code, message=message, details=details or [], request_id=request_id)
    )
    response_headers = dict(headers or {})
    if request_id:
        response_headers[REQUEST_ID_HEADER] = request_id
    return JSONResponse(
        status_code=status_code, content=body.model_dump(), headers=response_headers
    )


async def _app_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101 (handler registration guarantees it)
    return _response(request, exc.status_code, exc.code, exc.message, exc.details)


async def _http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101
    code, default_message = _STATUS_DEFAULTS.get(exc.status_code, ("http_error", "요청 오류"))
    # Our own code passes Korean user-facing strings as detail; anything else uses the default.
    message = exc.detail if isinstance(exc.detail, str) and exc.detail else default_message
    if exc.status_code in (404, 405) and message in ("Not Found", "Method Not Allowed"):
        message = default_message
    return _response(request, exc.status_code, code, message, headers=exc.headers)


async def _validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    details = [_validation_detail(error) for error in exc.errors()]
    code, message = _STATUS_DEFAULTS[422]
    return _response(request, 422, code, message, details)


def _validation_detail(error: dict[str, Any]) -> ErrorDetail:
    # Drop "input" and "ctx": they can contain passwords or personal data.
    location = [str(part) for part in error.get("loc", ()) if part not in ("body", "query", "path")]
    return ErrorDetail(
        field=".".join(location) or None,
        message=str(error.get("msg", "")),
        type=error.get("type"),
    )


async def _unhandled_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled exception", exc_info=exc)
    code, message = _INTERNAL
    return _response(request, 500, code, message)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(Exception, _unhandled_error)


# Use in route definitions: responses=ERROR_RESPONSES
ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    422: {"model": ErrorResponse, "description": "입력값 오류"},
    500: {"model": ErrorResponse, "description": "서버 오류"},
}
