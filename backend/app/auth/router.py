"""/api/v1/auth (signup, login, logout, refresh) and /api/v1/me (account settings)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.auth import service
from app.auth.models import User
from app.auth.schemas import (
    AuthResponse,
    ChangeLoginEmailRequest,
    ChangePasswordRequest,
    LoginRequest,
    Me,
    NotificationEmailRequest,
    NotificationEmailStatus,
    SignupRequest,
    TokenResponse,
    VerifyEmailRequest,
)
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.core.errors import ERROR_RESPONSES, ErrorResponse
from app.core.mail import Mailer, get_mailer
from app.core.security import (
    ACCESS_COOKIE,
    CSRF_COOKIE,
    REFRESH_COOKIE,
    REFRESH_COOKIE_PATH,
    CurrentPrincipal,
    check_csrf,
)

DbSession = Annotated[Session, Depends(get_db)]
AppSettings = Annotated[Settings, Depends(get_settings)]

AUTH_ERRORS = {**ERROR_RESPONSES, 401: {"model": ErrorResponse, "description": "인증 실패"}}

router = APIRouter(prefix="/api/v1/auth", tags=["auth"], responses=ERROR_RESPONSES)
me_router = APIRouter(prefix="/api/v1/me", tags=["me"], responses=AUTH_ERRORS)


def _set_auth_cookies(response: Response, tokens: service.IssuedTokens, settings: Settings) -> None:
    common = {"secure": settings.cookie_secure, "samesite": "lax"}
    refresh_age = settings.refresh_token_ttl_days * 24 * 3600
    response.set_cookie(
        ACCESS_COOKIE, tokens.access_token, max_age=tokens.expires_in, httponly=True, **common
    )
    response.set_cookie(
        REFRESH_COOKIE,
        tokens.refresh_token,
        max_age=refresh_age,
        httponly=True,
        path=REFRESH_COOKIE_PATH,
        **common,
    )
    # Readable by the frontend so it can echo it in X-CSRF-Token.
    response.set_cookie(
        CSRF_COOKIE, tokens.csrf_token, max_age=refresh_age, httponly=False, **common
    )


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(ACCESS_COOKIE)
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH)
    response.delete_cookie(CSRF_COOKIE)


def _auth_response(
    db: Session, user: User, tokens: service.IssuedTokens, response: Response, settings: Settings
) -> AuthResponse:
    _set_auth_cookies(response, tokens, settings)
    return AuthResponse(
        user=service.to_me(db, user), access_token=tokens.access_token, expires_in=tokens.expires_in
    )


# --- /auth ------------------------------------------------------------------------------


@router.post(
    "/signup",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse, "description": "이미 가입된 이메일"}},
)
def signup(
    body: SignupRequest, response: Response, db: DbSession, settings: AppSettings
) -> AuthResponse:
    """이메일·비밀번호 회원가입 (FR-001, NFR-006). 가입 후 바로 로그인 상태가 된다."""
    user, tokens = service.signup(db, body.email, body.password, body.password_confirm, settings)
    return _auth_response(db, user, tokens, response, settings)


@router.post(
    "/login",
    response_model=AuthResponse,
    responses={
        401: {"model": ErrorResponse, "description": "이메일 또는 비밀번호 불일치"},
        429: {"model": ErrorResponse, "description": "로그인 실패가 많아 잠김"},
    },
)
def login(
    body: LoginRequest, response: Response, db: DbSession, settings: AppSettings
) -> AuthResponse:
    """이메일·비밀번호 로그인 (FR-002). 같은 이메일로 10분 안에 5번 틀리면 10분간 잠긴다."""
    user, tokens = service.login(db, body.email, body.password, settings)
    return _auth_response(db, user, tokens, response, settings)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, responses=AUTH_ERRORS)
def logout(principal: CurrentPrincipal, db: DbSession) -> Response:
    """현재 세션을 끝낸다. 이 세션의 액세스·리프레시 토큰은 즉시 쓸 수 없다."""
    service.revoke_session(db, principal.session_id)
    db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_auth_cookies(response)
    return response


@router.post("/refresh", response_model=TokenResponse, responses=AUTH_ERRORS)
def refresh(
    request: Request, response: Response, db: DbSession, settings: AppSettings
) -> TokenResponse:
    """리프레시 쿠키로 새 토큰을 받는다. 리프레시 토큰은 매번 바뀐다."""
    check_csrf(request)
    tokens = service.refresh_session(db, request.cookies.get(REFRESH_COOKIE), settings)
    db.commit()
    _set_auth_cookies(response, tokens, settings)
    return TokenResponse(access_token=tokens.access_token, expires_in=tokens.expires_in)


# --- /me ----------------------------------------------------------------------------------


@me_router.get("", response_model=Me)
def get_me(principal: CurrentPrincipal, db: DbSession) -> Me:
    """내 계정 정보 (FR-003)."""
    return service.to_me(db, service.get_active_user(db, principal.user_id))


@me_router.put(
    "/login-email",
    response_model=Me,
    responses={409: {"model": ErrorResponse, "description": "이미 가입된 이메일"}},
)
def change_login_email(
    body: ChangeLoginEmailRequest, principal: CurrentPrincipal, db: DbSession
) -> Me:
    """로그인 이메일 변경. 현재 비밀번호를 다시 확인한다 (NFR-003). 인증 메일은 보내지 않는다."""
    user = service.get_active_user(db, principal.user_id)
    user = service.change_login_email(db, user, body.new_email, body.current_password)
    return service.to_me(db, user)


@me_router.put("/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    body: ChangePasswordRequest, principal: CurrentPrincipal, db: DbSession, settings: AppSettings
) -> Response:
    """비밀번호 변경. 비밀번호 로그인 수단이 있는 계정만 가능하고, 다른 기기의 로그인은 끊긴다."""
    user = service.get_active_user(db, principal.user_id)
    service.change_password(
        db,
        user,
        principal.session_id,
        body.current_password,
        body.new_password,
        body.new_password_confirm,
        settings,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@me_router.put(
    "/notification-email",
    response_model=NotificationEmailStatus,
    responses={503: {"model": ErrorResponse, "description": "메일 발송 실패"}},
)
def set_notification_email(
    body: NotificationEmailRequest,
    principal: CurrentPrincipal,
    db: DbSession,
    settings: AppSettings,
    mailer: Annotated[Mailer, Depends(get_mailer)],
) -> NotificationEmailStatus:
    """알림용 이메일 등록·변경 (FR-007).

    확인 메일을 보내고, 확인 전에는 이메일 알림을 보내지 않는다.
    """
    user = service.get_active_user(db, principal.user_id)
    user = service.request_notification_email(db, user, body.email, mailer, settings)
    return NotificationEmailStatus(email=user.notification_email, verified=False)


@me_router.post(
    "/notification-email/verify",
    response_model=NotificationEmailStatus,
    responses={400: {"model": ErrorResponse, "description": "잘못되거나 만료된 확인 코드"}},
)
def verify_notification_email(body: VerifyEmailRequest, db: DbSession) -> NotificationEmailStatus:
    """메일로 받은 확인 코드로 알림용 이메일을 확인한다. 로그인 없이도 호출할 수 있다."""
    user = service.verify_notification_email(db, body.token)
    return NotificationEmailStatus(email=user.notification_email, verified=True)


@me_router.delete("/notification-email", status_code=status.HTTP_204_NO_CONTENT)
def remove_notification_email(principal: CurrentPrincipal, db: DbSession) -> Response:
    """알림용 이메일 해제. 이후 이메일 알림을 보내지 않는다 (NFR-025)."""
    user = service.get_active_user(db, principal.user_id)
    service.remove_notification_email(db, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
