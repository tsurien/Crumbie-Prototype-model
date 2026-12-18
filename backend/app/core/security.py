"""Password hashing, tokens, the current-user dependency and the ownership helper.

Auth transport (DECISIONS.md D-03, S3-*):
- Browser: httpOnly cookies `access_token` (15 min) and `refresh_token` (14 days, path
  /api/v1/auth), plus a readable `csrf_token` cookie. Unsafe requests authenticated by cookie
  must send the same value in `X-CSRF-Token` (double submit).
- Swagger, curl, tests: `Authorization: Bearer <access_token>` (no CSRF needed).
Every request re-checks the session row, so logout and withdrawal take effect immediately.
"""

import hashlib
import hmac
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated, Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.models import utcnow

ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"
REFRESH_COOKIE_PATH = "/api/v1/auth"
JWT_ALGORITHM = "HS256"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})

logger = logging.getLogger(__name__)

# --- passwords --------------------------------------------------------------------

_hasher = PasswordHasher()  # Argon2id with library defaults (D-04)
# Verified against when the email is unknown, so response time does not reveal accounts.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


# --- opaque tokens ----------------------------------------------------------------------


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Tokens are stored only as SHA-256 hashes (they are random, so no salt is needed)."""
    return hashlib.sha256(token.encode()).hexdigest()


# --- access tokens (JWT) ------------------------------------------------------------------


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID, settings: Settings) -> str:
    now = utcnow()
    claims = {
        "sub": str(user_id),
        "sid": str(session_id),
        "typ": "access",
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_ttl_minutes),
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "sid", "exp", "typ"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AppError(401, "token_expired", "로그인이 만료됐어요. 다시 로그인해 주세요.") from exc
    except jwt.PyJWTError as exc:
        raise AppError(401, "unauthorized", "로그인이 필요해요.") from exc
    if claims.get("typ") != "access":
        raise AppError(401, "unauthorized", "로그인이 필요해요.")
    return claims


def _unauthorized() -> AppError:
    return AppError(401, "unauthorized", "로그인이 필요해요.")


# --- current user -------------------------------------------------------------------------

# Declares the Bearer scheme in OpenAPI so Swagger shows the "Authorize" button.
# auto_error=False: cookie-authenticated requests have no Authorization header.
bearer_scheme = HTTPBearer(
    auto_error=False,
    description="로그인·가입 응답의 access_token 값을 넣는다 (Bearer 접두어 없이).",
)


@dataclass(frozen=True)
class Principal:
    """The authenticated caller of this request."""

    user_id: uuid.UUID
    session_id: uuid.UUID


def _bearer_token(request: Request) -> str | None:
    """Token from `Authorization: Bearer <token>`.

    Tolerates two common copy-paste mistakes in Swagger: a doubled "Bearer " prefix and
    surrounding quotes.
    """
    header = request.headers.get("Authorization", "")
    scheme, _, value = header.strip().partition(" ")
    if scheme.lower() != "bearer":
        return None
    value = value.strip()
    if value.lower().startswith("bearer "):
        value = value[7:].strip()
    value = value.strip("\"'")
    return value or None


def _reject(reason: str, method: str) -> AppError:
    # Reason only; never the token, user id or email (NFR-031).
    logger.info("auth rejected", extra={"auth": {"reason": reason, "method": method}})
    return _unauthorized()


def check_csrf(request: Request) -> None:
    if request.method in SAFE_METHODS:
        return
    cookie = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get(CSRF_HEADER, "")
    if not cookie or not hmac.compare_digest(cookie, header):
        raise AppError(
            403, "csrf_failed", "요청을 확인할 수 없어요. 새로고침 후 다시 시도해 주세요."
        )


def get_principal(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    _bearer: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Principal:
    """FastAPI dependency: authenticate and make sure the session is still alive."""
    from app.auth.models import AuthSession, User, UserStatus  # avoid core -> domain import cycle

    token = _bearer_token(request)
    method = "bearer"
    if token is None:
        method = "cookie"
        token = request.cookies.get(ACCESS_COOKIE)
        if token is None:
            raise _reject("missing_token", "none")
        check_csrf(request)

    try:
        claims = decode_access_token(token, settings)
    except AppError as exc:
        reason = "token_expired" if exc.code == "token_expired" else "invalid_token"
        logger.info("auth rejected", extra={"auth": {"reason": reason, "method": method}})
        raise
    try:
        user_id = uuid.UUID(claims["sub"])
        session_id = uuid.UUID(claims["sid"])
    except ValueError as exc:
        raise _reject("bad_claims", method) from exc

    row = db.execute(
        select(AuthSession.revoked_at, AuthSession.expires_at, User.status, User.login_blocked_at)
        .join(User, User.id == AuthSession.user_id)
        .where(AuthSession.id == session_id, AuthSession.user_id == user_id)
    ).one_or_none()
    if row is None:
        raise _reject("session_not_found", method)
    if row.revoked_at is not None:
        raise _reject("session_revoked", method)
    if row.expires_at <= utcnow():
        raise _reject("session_expired", method)
    if row.status != UserStatus.ACTIVE or row.login_blocked_at is not None:
        raise _reject("user_inactive", method)
    return Principal(user_id=user_id, session_id=session_id)


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


# --- ownership ------------------------------------------------------------------------------


def get_owned_or_404[ModelT](
    db: Session, model: type[ModelT], resource_id: uuid.UUID, user_id: uuid.UUID
) -> ModelT:
    """Load a row that belongs to `user_id`, or raise 404 (D-19: never reveal other users' rows).

    Every domain must load user-owned resources through this (NFR-001, NFR-004).
    """
    obj = db.scalar(
        select(model).where(
            model.id == resource_id,  # type: ignore[attr-defined]
            model.user_id == user_id,  # type: ignore[attr-defined]
        )
    )
    if obj is None:
        raise AppError(404, "not_found", "찾을 수 없어요.")
    return obj
