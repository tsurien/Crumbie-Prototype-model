"""Accounts, login methods, sessions and notification-email verification (step 3).

See docs/prototype/DOMAIN_MODEL.md 2.1. Email is never a merge key between accounts
(planning doc 6.1.1): login identities are (provider, provider_user_id).
"""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, OwnedByUserMixin, TimestampMixin, UUIDPrimaryKeyMixin

EMAIL_MAX_LENGTH = 254


class UserStatus(StrEnum):
    ACTIVE = "active"
    DELETING = "deleting"  # withdrawal accepted, physical deletion pending (step 16)


class AuthProvider(StrEnum):
    PASSWORD = "password"  # noqa: S105 (provider name, not a secret)
    KAKAO = "kakao"
    GOOGLE = "google"


def _in(values: type[StrEnum], column: str) -> str:
    joined = ", ".join(f"'{member.value}'" for member in values)
    return f"{column} IN ({joined})"


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint(_in(UserStatus, "status"), name="status"),)

    # Lower-cased. Null for social-only accounts (step 15).
    login_email: Mapped[str | None] = mapped_column(
        String(EMAIL_MAX_LENGTH), unique=True, nullable=True
    )
    # Address for schedule reminders. Separate from login and never proof of ownership (FR-007).
    notification_email: Mapped[str | None] = mapped_column(String(EMAIL_MAX_LENGTH))
    notification_email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # First pet registration time. Kept after pet deletion to block re-registration (NFR-015).
    pet_registered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default=UserStatus.ACTIVE, server_default=UserStatus.ACTIVE
    )
    login_blocked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthIdentity(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByUserMixin, Base):
    __tablename__ = "auth_identities"
    __table_args__ = (
        CheckConstraint(_in(AuthProvider, "provider"), name="provider"),
        CheckConstraint(
            "(provider = 'password') = (password_hash IS NOT NULL)", name="password_hash"
        ),
        Index("uq_auth_identities_provider_user", "provider", "provider_user_id", unique=True),
        Index(
            "uq_auth_identities_one_password_per_user",
            "user_id",
            unique=True,
            postgresql_where=text("provider = 'password'"),
        ),
    )

    provider: Mapped[str] = mapped_column(String(20), nullable=False)
    # For provider=password this is the user id, so changing the login email keeps the link.
    provider_user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    # Reference only. Never used to link or merge accounts.
    email: Mapped[str | None] = mapped_column(String(EMAIL_MAX_LENGTH))


class AuthSession(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByUserMixin, Base):
    """One login. Access tokens carry the session id and are rejected once it is revoked."""

    __tablename__ = "auth_sessions"

    refresh_token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    # Previous refresh token of this session. Presenting it again means it was stolen.
    previous_refresh_token_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_reason: Mapped[str | None] = mapped_column(String(30))
    last_refreshed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmailVerification(UUIDPrimaryKeyMixin, TimestampMixin, OwnedByUserMixin, Base):
    __tablename__ = "email_verifications"

    email: Mapped[str] = mapped_column(String(EMAIL_MAX_LENGTH), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LoginFailure(TimestampMixin, Base):
    """Failed password logins per email (stored as a hash, no personal data). Q-15."""

    __tablename__ = "login_failures"

    email_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
