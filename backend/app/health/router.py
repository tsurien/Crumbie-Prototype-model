"""Liveness and readiness probes (NFR-032) and the root endpoint used by CI smoke tests."""

import logging
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel
from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from app.core.db import get_engine, ping

logger = logging.getLogger(__name__)
router = APIRouter(tags=["system"])


class RootResponse(BaseModel):
    message: str


class HealthResponse(BaseModel):
    status: Literal["ok"]


class ReadyResponse(BaseModel):
    status: Literal["ok", "unavailable"]
    checks: dict[str, Literal["ok", "fail"]]


@router.get("/", response_model=RootResponse)
def read_root() -> RootResponse:
    return RootResponse(message="Hello World")


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Process is alive. Does not touch dependencies."""
    return HealthResponse(status="ok")


@router.get(
    "/health/ready",
    response_model=ReadyResponse,
    responses={503: {"model": ReadyResponse, "description": "의존성 장애"}},
)
def ready(response: Response, engine: Annotated[Engine, Depends(get_engine)]) -> ReadyResponse:
    """Dependencies are reachable. Returns 503 when the database is down."""
    try:
        ping(engine)
        db_state: Literal["ok", "fail"] = "ok"
    except SQLAlchemyError as exc:
        logger.warning("readiness check failed", extra={"check": "db", "error": type(exc).__name__})
        db_state = "fail"

    if db_state == "ok":
        return ReadyResponse(status="ok", checks={"db": "ok"})
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadyResponse(status="unavailable", checks={"db": "fail"})
