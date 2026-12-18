"""Account rules: signup, login, sessions, password and notification-email changes.

Requirements: FR-001, FR-002, FR-003, FR-007 (notification email), NFR-001, NFR-004, NFR-006,
planning doc 6.1.1. The password confirmation is compared and then dropped; it is never
stored or logged.
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.models import (
    AuthIdentity,
    AuthProvider,
    AuthSession,
    EmailVerification,
    LoginFailure,
    User,
    UserStatus,
)
from app.auth.schemas import Me
from app.core.config import Settings
from app.core.errors import AppError, ErrorDetail
from app.core.mail import EmailMessage, MailDeliveryError, Mailer
from app.core.models import utcnow
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    new_opaque_token,
    password_needs_rehash,
    verify_password,
)
from app.pets.service import pet_id_of


def _invalid_credentials() -> AppError:
    # Same answer for unknown email and wrong password (no account enumeration).
    return AppError(401, "invalid_credentials", "이메일 또는 비밀번호가 맞지 않아요.")


@dataclass(frozen=True)
class IssuedTokens:
    access_token: str
    refresh_token: str
    csrf_token: str
    expires_in: int
    session_id: uuid.UUID


# --- helpers ---------------------------------------------------------------------------


def normalize_email(email: str) -> str:
    return email.strip().lower()


def _field_error(field: str, code: str, message: str, status: int = 422) -> AppError:
    return AppError(status, code, message, [ErrorDetail(field=field, message=message, type=code)])


def validate_new_password(
    password: str, confirm: str, email: str | None, settings: Settings, field: str = "password"
) -> None:
    """Q-01: length only (no composition rules), not equal to the email, not blank."""
    if password != confirm:
        raise _field_error(
            f"{field}_confirm", "password_mismatch", "비밀번호 확인이 일치하지 않아요."
        )
    if not password.strip():
        raise _field_error(field, "password_invalid", "비밀번호를 입력해 주세요.")
    if not settings.password_min_length <= len(password) <= settings.password_max_length:
        raise _field_error(
            field,
            "password_invalid",
            f"비밀번호는 {settings.password_min_length}자 이상 "
            f"{settings.password_max_length}자 이하로 입력해 주세요.",
        )
    if email and password.strip().lower() == email.lower():
        raise _field_error(field, "password_invalid", "이메일과 같은 비밀번호는 쓸 수 없어요.")


def _password_identity(db: Session, user_id: uuid.UUID) -> AuthIdentity | None:
    return db.scalar(
        select(AuthIdentity).where(
            AuthIdentity.user_id == user_id, AuthIdentity.provider == AuthProvider.PASSWORD
        )
    )


def to_me(db: Session, user: User) -> Me:
    return Me(
        id=user.id,
        login_email=user.login_email,
        has_password=_password_identity(db, user.id) is not None,
        notification_email=user.notification_email,
        notification_email_verified=user.notification_email_verified_at is not None,
        pet_id=pet_id_of(db, user.id),
    )


def get_active_user(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None or user.status != UserStatus.ACTIVE:
        raise AppError(401, "unauthorized", "로그인이 필요해요.")
    return user


# --- sessions --------------------------------------------------------------------------------


def _issue_tokens(session: AuthSession, refresh_token: str, settings: Settings) -> IssuedTokens:
    return IssuedTokens(
        access_token=create_access_token(session.user_id, session.id, settings),
        refresh_token=refresh_token,
        csrf_token=new_opaque_token(),
        expires_in=settings.access_token_ttl_minutes * 60,
        session_id=session.id,
    )


def start_session(db: Session, user: User, settings: Settings) -> IssuedTokens:
    refresh_token = new_opaque_token()
    session = AuthSession(
        user_id=user.id,
        refresh_token_hash=hash_token(refresh_token),
        expires_at=utcnow() + timedelta(days=settings.refresh_token_ttl_days),
    )
    db.add(session)
    db.flush()
    return _issue_tokens(session, refresh_token, settings)


def refresh_session(db: Session, refresh_token: str | None, settings: Settings) -> IssuedTokens:
    """Rotate the refresh token. Reusing an old one revokes the session (token theft)."""
    if not refresh_token:
        raise AppError(401, "unauthorized", "로그인이 필요해요.")
    token_hash = hash_token(refresh_token)
    now = utcnow()

    session = db.scalar(
        select(AuthSession).where(AuthSession.refresh_token_hash == token_hash).with_for_update()
    )
    if session is None:
        reused = db.scalar(
            select(AuthSession).where(AuthSession.previous_refresh_token_hash == token_hash)
        )
        if reused is not None and reused.revoked_at is None:
            reused.revoked_at = now
            reused.revoked_reason = "refresh_reused"
            db.commit()
        raise AppError(401, "unauthorized", "로그인이 필요해요.")

    user = db.get(User, session.user_id)
    if (
        session.revoked_at is not None
        or session.expires_at <= now
        or user is None
        or user.status != UserStatus.ACTIVE
        or user.login_blocked_at is not None
    ):
        raise AppError(401, "unauthorized", "로그인이 필요해요.")

    new_refresh = new_opaque_token()
    session.previous_refresh_token_hash = session.refresh_token_hash
    session.refresh_token_hash = hash_token(new_refresh)
    session.last_refreshed_at = now
    db.flush()
    return _issue_tokens(session, new_refresh, settings)


def revoke_session(db: Session, session_id: uuid.UUID, reason: str = "logout") -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.id == session_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=utcnow(), revoked_reason=reason)
    )


def revoke_other_sessions(db: Session, user_id: uuid.UUID, keep: uuid.UUID) -> None:
    db.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.id != keep,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=utcnow(), revoked_reason="password_changed")
    )


# --- signup / login ------------------------------------------------------------------------------


def signup(
    db: Session, email: str, password: str, password_confirm: str, settings: Settings
) -> tuple[User, IssuedTokens]:
    email = normalize_email(email)
    validate_new_password(password, password_confirm, email, settings)
    if db.scalar(select(User.id).where(User.login_email == email)) is not None:
        raise _field_error("email", "email_already_registered", "이미 가입된 이메일이에요.", 409)

    user = User(login_email=email)
    db.add(user)
    db.flush()
    db.add(
        AuthIdentity(
            user_id=user.id,
            provider=AuthProvider.PASSWORD,
            provider_user_id=str(user.id),
            password_hash=hash_password(password),
            email=email,
        )
    )
    try:
        db.flush()
    except IntegrityError as exc:  # concurrent signup with the same email
        db.rollback()
        raise _field_error(
            "email", "email_already_registered", "이미 가입된 이메일이에요.", 409
        ) from exc
    tokens = start_session(db, user, settings)
    db.commit()
    return user, tokens


def _email_key(email: str) -> str:
    return hashlib.sha256(email.encode()).hexdigest()


def _check_not_locked(db: Session, key: str, now: datetime) -> None:
    failure = db.get(LoginFailure, key)
    if failure is not None and failure.locked_until is not None and failure.locked_until > now:
        raise AppError(
            429, "login_locked", "로그인 시도가 너무 많아요. 잠시 후 다시 시도해 주세요."
        )


def _record_failure(db: Session, key: str, now: datetime, settings: Settings) -> None:
    window = timedelta(minutes=settings.login_failure_window_minutes)
    failure = db.get(LoginFailure, key, with_for_update=True)
    if failure is None:
        failure = LoginFailure(email_hash=key, failed_count=0, window_started_at=now)
        db.add(failure)
    elif failure.window_started_at + window <= now:
        failure.failed_count = 0
        failure.window_started_at = now
        failure.locked_until = None
    failure.failed_count += 1
    if failure.failed_count >= settings.login_max_failures:
        failure.locked_until = now + timedelta(minutes=settings.login_lock_minutes)
    db.commit()


def login(db: Session, email: str, password: str, settings: Settings) -> tuple[User, IssuedTokens]:
    email = normalize_email(email)
    key = _email_key(email)
    now = utcnow()
    _check_not_locked(db, key, now)

    user = db.scalar(select(User).where(User.login_email == email))
    identity = _password_identity(db, user.id) if user is not None else None
    password_hash = identity.password_hash if identity is not None else None

    if not verify_password(password_hash, password) or user is None or identity is None:
        _record_failure(db, key, now, settings)
        raise _invalid_credentials()
    if user.status != UserStatus.ACTIVE or user.login_blocked_at is not None:
        raise _invalid_credentials()

    if password_needs_rehash(identity.password_hash or ""):
        identity.password_hash = hash_password(password)
    failure = db.get(LoginFailure, key)
    if failure is not None:
        db.delete(failure)
    tokens = start_session(db, user, settings)
    db.commit()
    return user, tokens


# --- account changes ----------------------------------------------------------------


def _require_current_password(db: Session, user: User, current_password: str) -> AuthIdentity:
    identity = _password_identity(db, user.id)
    if identity is None:
        raise AppError(409, "no_password_login", "비밀번호로 로그인하는 계정에서만 쓸 수 있어요.")
    if not verify_password(identity.password_hash, current_password):
        raise _field_error(
            "current_password", "wrong_password", "현재 비밀번호가 맞지 않아요.", 400
        )
    return identity


def change_password(
    db: Session,
    user: User,
    session_id: uuid.UUID,
    current_password: str,
    new_password: str,
    new_password_confirm: str,
    settings: Settings,
) -> None:
    identity = _require_current_password(db, user, current_password)
    validate_new_password(
        new_password, new_password_confirm, user.login_email, settings, field="new_password"
    )
    identity.password_hash = hash_password(new_password)
    revoke_other_sessions(db, user.id, keep=session_id)
    db.commit()


def change_login_email(db: Session, user: User, new_email: str, current_password: str) -> User:
    identity = _require_current_password(db, user, current_password)
    new_email = normalize_email(new_email)
    if new_email == user.login_email:
        return user
    if db.scalar(select(User.id).where(User.login_email == new_email)) is not None:
        raise _field_error(
            "new_email", "email_already_registered", "이미 가입된 이메일이에요.", 409
        )
    user.login_email = new_email
    identity.email = new_email
    db.commit()
    return user


def _verification_mail(to: str, token: str, settings: Settings) -> EmailMessage:
    link = f"{settings.frontend_base_url.rstrip('/')}/account/verify-email?token={token}"
    hours = settings.email_verification_ttl_hours
    # No pet, schedule or health details in mail bodies (NFR-025).
    text = (
        "크럼비 알림용 이메일 주소를 확인해 주세요.\n\n"
        f"아래 링크를 {hours}시간 안에 열면 확인이 끝나요.\n{link}\n\n"
        f"확인 코드: {token}\n\n"
        "직접 요청하지 않았다면 이 메일은 무시하세요. 이 주소로는 알림이 가지 않아요."
    )
    return EmailMessage(to=to, subject="[크럼비] 알림용 이메일 주소 확인", text=text)


def request_notification_email(
    db: Session, user: User, email: str, mailer: Mailer, settings: Settings
) -> User:
    """Store the address as unverified and send a one-time confirmation token (FR-007)."""
    email = normalize_email(email)
    now = utcnow()
    db.execute(
        update(EmailVerification)
        .where(EmailVerification.user_id == user.id, EmailVerification.used_at.is_(None))
        .values(used_at=now)  # invalidate earlier links
    )
    token = new_opaque_token()
    db.add(
        EmailVerification(
            user_id=user.id,
            email=email,
            token_hash=hash_token(token),
            expires_at=now + timedelta(hours=settings.email_verification_ttl_hours),
        )
    )
    user.notification_email = email
    user.notification_email_verified_at = None
    db.flush()
    try:
        mailer.send(_verification_mail(email, token, settings))
    except MailDeliveryError as exc:
        db.rollback()
        raise AppError(
            503, "mail_unavailable", "메일을 보내지 못했어요. 잠시 후 다시 시도해 주세요."
        ) from exc
    db.commit()
    return user


def verify_notification_email(db: Session, token: str) -> User:
    now = utcnow()
    verification = db.scalar(
        select(EmailVerification).where(EmailVerification.token_hash == hash_token(token))
    )
    invalid = AppError(400, "invalid_token", "확인 링크가 올바르지 않거나 만료됐어요.")
    if verification is None or verification.used_at is not None or verification.expires_at <= now:
        raise invalid
    user = db.get(User, verification.user_id)
    if user is None or user.notification_email != verification.email:
        raise invalid
    verification.used_at = now
    user.notification_email_verified_at = now
    db.commit()
    return user


def remove_notification_email(db: Session, user: User) -> User:
    user.notification_email = None
    user.notification_email_verified_at = None
    db.execute(
        update(EmailVerification)
        .where(EmailVerification.user_id == user.id, EmailVerification.used_at.is_(None))
        .values(used_at=utcnow())
    )
    db.commit()
    return user
