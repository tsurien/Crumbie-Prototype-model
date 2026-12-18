"""Signup, login, sessions, logout, refresh rotation, CSRF and login lockout (step 3)."""

import uuid
from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.auth.models import AuthIdentity, AuthSession, LoginFailure, User
from app.core.config import Settings
from app.core.models import utcnow
from app.core.security import create_access_token
from tests.auth_helpers import EMAIL, PASSWORD, bearer, error_code, signup

# --- signup ------------------------------------------------------------------------------


def test_signup_creates_account_and_logs_in(client: TestClient, db_session: Session) -> None:
    body = signup(client)
    assert body["user"]["login_email"] == "owner@example.com"  # normalized
    assert body["user"]["has_password"] is True
    assert body["user"]["notification_email"] is None
    assert body["user"]["notification_email_verified"] is False
    assert body["token_type"] == "bearer"
    assert {"access_token", "refresh_token", "csrf_token"} <= set(client.cookies.keys())

    me = client.get("/api/v1/me", headers=bearer(body["access_token"]))
    assert me.status_code == 200
    assert me.json()["id"] == body["user"]["id"]


def test_signup_never_stores_plain_or_confirm_password(
    client: TestClient, db_session: Session, capsys: pytest.CaptureFixture[str]
) -> None:
    signup(client, password="unique-secret-77")
    identity = db_session.scalar(select(AuthIdentity))
    assert identity is not None
    assert identity.password_hash is not None
    assert identity.password_hash.startswith("$argon2id$")
    dump = (
        db_session.execute(
            text(
                "SELECT row_to_json(t)::text FROM auth_identities t UNION ALL "
                "SELECT row_to_json(u)::text FROM users u"
            )
        )
        .scalars()
        .all()
    )
    assert all("unique-secret-77" not in row for row in dump)
    assert "unique-secret-77" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("password", "confirm", "code", "field"),
    [
        ("abcdefgh1", "abcdefgh2", "password_mismatch", "password_confirm"),
        ("short1", "short1", "password_invalid", "password"),
        ("        ", "        ", "password_invalid", "password"),
        ("x" * 129, "x" * 129, "password_invalid", "password"),
        ("owner@example.com", "owner@example.com", "password_invalid", "password"),
    ],
)
def test_signup_rejects_bad_passwords(
    client: TestClient, password: str, confirm: str, code: str, field: str
) -> None:
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": EMAIL, "password": password, "password_confirm": confirm},
    )
    assert response.status_code == 422
    assert error_code(response) == code
    assert response.json()["error"]["details"][0]["field"] == field
    assert password not in response.text or password.strip() == ""


def test_signup_rejects_duplicate_email_case_insensitive(client: TestClient) -> None:
    signup(client)
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": "OWNER@example.COM", "password": PASSWORD, "password_confirm": PASSWORD},
    )
    assert response.status_code == 409
    assert error_code(response) == "email_already_registered"


def test_signup_rejects_invalid_email(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": "not-an-email", "password": PASSWORD, "password_confirm": PASSWORD},
    )
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "email"


# --- login / tokens -------------------------------------------------------------------------


def test_login_with_correct_password(client: TestClient) -> None:
    signup(client)
    client.cookies.clear()
    response = client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200
    assert (
        client.get("/api/v1/me", headers=bearer(response.json()["access_token"])).status_code == 200
    )


@pytest.mark.parametrize("email", [EMAIL, "nobody@example.com"])
def test_login_failure_does_not_reveal_whether_email_exists(client: TestClient, email: str) -> None:
    signup(client)
    response = client.post("/api/v1/auth/login", json={"email": email, "password": "wrong-pass-1"})
    assert response.status_code == 401
    assert error_code(response) == "invalid_credentials"
    assert response.json()["error"]["message"] == "이메일 또는 비밀번호가 맞지 않아요."


def test_requests_without_token_are_rejected(client: TestClient) -> None:
    client.cookies.clear()
    response = client.get("/api/v1/me")
    assert response.status_code == 401
    assert error_code(response) == "unauthorized"


def test_forged_token_is_rejected(client: TestClient, settings: Settings) -> None:
    body = signup(client)
    forged = jwt.encode(
        {
            "sub": body["user"]["id"],
            "sid": str(uuid.uuid4()),
            "typ": "access",
            "exp": utcnow() + timedelta(minutes=5),
        },
        "not-the-server-secret-but-long-enough-0123456789",
        algorithm="HS256",
    )
    assert client.get("/api/v1/me", headers=bearer(forged)).status_code == 401
    assert client.get("/api/v1/me", headers=bearer("garbage")).status_code == 401


def test_expired_token_is_rejected(
    client: TestClient, settings: Settings, db_session: Session
) -> None:
    body = signup(client)
    session_id = db_session.scalar(select(AuthSession.id))
    expired_settings = settings.model_copy(update={"access_token_ttl_minutes": -1})
    token = create_access_token(uuid.UUID(body["user"]["id"]), session_id, expired_settings)
    response = client.get("/api/v1/me", headers=bearer(token))
    assert response.status_code == 401
    assert error_code(response) == "token_expired"


def test_logout_blocks_reuse_of_access_and_refresh_tokens(client: TestClient) -> None:
    body = signup(client)
    token = body["access_token"]
    refresh_cookie = client.cookies.get("refresh_token")

    assert client.post("/api/v1/auth/logout", headers=bearer(token)).status_code == 204
    assert client.get("/api/v1/me", headers=bearer(token)).status_code == 401

    client.cookies.clear()
    response = client.post(
        "/api/v1/auth/refresh",
        headers={
            "X-CSRF-Token": "x" * 20,
            "Cookie": f"refresh_token={refresh_cookie}; csrf_token={'x' * 20}",
        },
    )
    assert response.status_code == 401


def test_refresh_rotates_token_and_detects_reuse(client: TestClient) -> None:
    signup(client)
    old_refresh = client.cookies.get("refresh_token")
    csrf = client.cookies.get("csrf_token")

    first = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf})
    assert first.status_code == 200
    new_refresh = client.cookies.get("refresh_token")
    assert new_refresh != old_refresh
    new_access = first.json()["access_token"]
    assert client.get("/api/v1/me", headers=bearer(new_access)).status_code == 200

    # Replaying the old refresh token = theft. The whole session is revoked.
    csrf = client.cookies.get("csrf_token")
    client.cookies.clear()
    replay = client.post(
        "/api/v1/auth/refresh",
        headers={
            "X-CSRF-Token": csrf,
            "Cookie": f"refresh_token={old_refresh}; csrf_token={csrf}",
        },
    )
    assert replay.status_code == 401
    assert client.get("/api/v1/me", headers=bearer(new_access)).status_code == 401


def test_withdrawn_or_blocked_user_token_stops_working(
    client: TestClient, db_session: Session
) -> None:
    body = signup(client)
    user = db_session.get(User, uuid.UUID(body["user"]["id"]))
    assert user is not None
    user.login_blocked_at = utcnow()
    db_session.flush()
    assert client.get("/api/v1/me", headers=bearer(body["access_token"])).status_code == 401


# --- CSRF (cookie auth) -------------------------------------------------------------------------


def test_cookie_auth_allows_safe_requests_without_csrf(client: TestClient) -> None:
    signup(client)
    assert client.get("/api/v1/me").status_code == 200


def test_cookie_auth_requires_csrf_header_for_unsafe_requests(client: TestClient) -> None:
    signup(client)
    missing = client.post("/api/v1/auth/logout")
    assert missing.status_code == 403
    assert error_code(missing) == "csrf_failed"
    wrong = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "nope"})
    assert wrong.status_code == 403
    ok = client.post(
        "/api/v1/auth/logout", headers={"X-CSRF-Token": client.cookies.get("csrf_token")}
    )
    assert ok.status_code == 204


def test_auth_cookies_are_http_only(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": EMAIL, "password": PASSWORD, "password_confirm": PASSWORD},
    )
    cookies = {c.split("=", 1)[0]: c for c in response.headers.get_list("set-cookie")}
    assert "HttpOnly" in cookies["access_token"]
    assert "HttpOnly" in cookies["refresh_token"]
    assert "Path=/api/v1/auth" in cookies["refresh_token"]
    assert "HttpOnly" not in cookies["csrf_token"]
    assert all("SameSite=lax" in c for c in cookies.values())


# --- lockout -----------------------------------------------------------------------------------


def test_login_locks_after_repeated_failures_then_unlocks(
    client: TestClient, db_session: Session, settings: Settings
) -> None:
    signup(client)
    for _ in range(settings.login_max_failures):
        response = client.post("/api/v1/auth/login", json={"email": EMAIL, "password": "nope-nope"})
        assert response.status_code == 401

    locked = client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert locked.status_code == 429
    assert error_code(locked) == "login_locked"

    failure = db_session.scalar(select(LoginFailure))
    assert failure is not None
    assert "@" not in failure.email_hash  # stored as a hash, no personal data
    failure.locked_until = utcnow() - timedelta(seconds=1)
    db_session.flush()

    unlocked = client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert unlocked.status_code == 200
    assert db_session.scalar(select(LoginFailure)) is None  # reset on success


def test_failures_outside_window_do_not_accumulate(
    client: TestClient, db_session: Session, settings: Settings
) -> None:
    signup(client)
    for _ in range(settings.login_max_failures - 1):
        client.post("/api/v1/auth/login", json={"email": EMAIL, "password": "nope-nope"})
    failure = db_session.scalar(select(LoginFailure))
    assert failure is not None
    failure.window_started_at = utcnow() - timedelta(
        minutes=settings.login_failure_window_minutes + 1
    )
    db_session.flush()

    client.post("/api/v1/auth/login", json={"email": EMAIL, "password": "nope-nope"})
    response = client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    assert response.status_code == 200


# --- copy-paste tolerance and rejection logging ------------------------------------------


@pytest.mark.parametrize("template", ["Bearer Bearer {t}", 'Bearer "{t}"', "bearer  {t} "])
def test_bearer_header_tolerates_common_paste_mistakes(client: TestClient, template: str) -> None:
    token = signup(client)["access_token"]
    client.cookies.clear()
    response = client.get("/api/v1/me", headers={"Authorization": template.format(t=token)})
    assert response.status_code == 200


@pytest.mark.parametrize(
    ("headers", "reason"),
    [
        ({}, "missing_token"),
        ({"Authorization": "Bearer not-a-jwt"}, "invalid_token"),
    ],
)
def test_rejection_reason_is_logged_without_token(
    client: TestClient, capsys: pytest.CaptureFixture[str], headers: dict, reason: str
) -> None:
    client.cookies.clear()
    assert client.get("/api/v1/me", headers=headers).status_code == 401
    logs = capsys.readouterr().out
    assert f'"reason": "{reason}"' in logs
    assert "not-a-jwt" not in logs


def test_revoked_session_reason_is_logged(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    token = signup(client)["access_token"]
    client.post("/api/v1/auth/logout", headers=bearer(token))
    capsys.readouterr()
    assert client.get("/api/v1/me", headers=bearer(token)).status_code == 401
    assert '"reason": "session_revoked"' in capsys.readouterr().out
