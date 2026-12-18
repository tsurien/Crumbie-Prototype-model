"""Request and response models for /api/v1/auth and /api/v1/me (the API contract)."""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

# Lengths are checked again in the service against settings; these bound request sizes.
PasswordField = Field(min_length=1, max_length=1024)


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = PasswordField
    password_confirm: str = PasswordField


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = PasswordField


class Me(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    login_email: str | None
    has_password: bool
    notification_email: str | None
    notification_email_verified: bool
    pet_id: uuid.UUID | None = None  # the account's pet (0..1 in P0~P2)


class AuthResponse(BaseModel):
    user: Me
    # Same token as the httpOnly cookie. For Swagger/curl; the web app should rely on cookies.
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int = Field(description="액세스 토큰 유효 시간(초)")


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int


class ChangeLoginEmailRequest(BaseModel):
    new_email: EmailStr
    current_password: str = PasswordField


class ChangePasswordRequest(BaseModel):
    current_password: str = PasswordField
    new_password: str = PasswordField
    new_password_confirm: str = PasswordField


class NotificationEmailRequest(BaseModel):
    email: EmailStr


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class NotificationEmailStatus(BaseModel):
    email: str | None
    verified: bool
