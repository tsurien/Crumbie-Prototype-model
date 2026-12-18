"""Account settings: password, login email, notification email, ownership (step 3)."""

import re
import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import AuthSession, EmailVerification, User
from app.core.errors import AppError
from app.core.mail import MemoryMailer
from app.core.models import utcnow
from app.core.security import get_owned_or_404
from tests.auth_helpers import EMAIL, PASSWORD, bearer, error_code, signup


@pytest.fixture
def owner(client: TestClient) -> dict:
    return signup(client)


def auth(owner: dict) -> dict[str, str]:
    return bearer(owner["access_token"])


# --- password ------------------------------------------------------------------------------


def test_change_password_requires_current_password(client: TestClient, owner: dict) -> None:
    response = client.put(
        "/api/v1/me/password",
        headers=auth(owner),
        json={
            "current_password": "wrong",
            "new_password": "new-pass-123",
            "new_password_confirm": "new-pass-123",
        },
    )
    assert response.status_code == 400
    assert error_code(response) == "wrong_password"


def test_change_password_checks_confirmation(client: TestClient, owner: dict) -> None:
    response = client.put(
        "/api/v1/me/password",
        headers=auth(owner),
        json={
            "current_password": PASSWORD,
            "new_password": "new-pass-123",
            "new_password_confirm": "new-pass-124",
        },
    )
    assert response.status_code == 422
    assert error_code(response) == "password_mismatch"


def test_change_password_logs_out_other_sessions(client: TestClient, owner: dict) -> None:
    other = client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD}).json()

    response = client.put(
        "/api/v1/me/password",
        headers=auth(owner),
        json={
            "current_password": PASSWORD,
            "new_password": "new-pass-123",
            "new_password_confirm": "new-pass-123",
        },
    )
    assert response.status_code == 204
    assert client.get("/api/v1/me", headers=auth(owner)).status_code == 200  # this device stays
    assert client.get("/api/v1/me", headers=bearer(other["access_token"])).status_code == 401

    old = client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD})
    new = client.post("/api/v1/auth/login", json={"email": EMAIL, "password": "new-pass-123"})
    assert old.status_code == 401
    assert new.status_code == 200


# --- login email ---------------------------------------------------------------------------------


def test_change_login_email(client: TestClient, owner: dict) -> None:
    response = client.put(
        "/api/v1/me/login-email",
        headers=auth(owner),
        json={"new_email": "New@Example.com", "current_password": PASSWORD},
    )
    assert response.status_code == 200
    assert response.json()["login_email"] == "new@example.com"
    login = client.post(
        "/api/v1/auth/login", json={"email": "new@example.com", "password": PASSWORD}
    )
    assert login.status_code == 200


def test_change_login_email_rejects_taken_address(client: TestClient, owner: dict) -> None:
    signup(client, email="taken@example.com")
    response = client.put(
        "/api/v1/me/login-email",
        headers=auth(owner),
        json={"new_email": "taken@example.com", "current_password": PASSWORD},
    )
    assert response.status_code == 409


# --- notification email --------------------------------------------------------------------------


def _token_from(mailer: MemoryMailer) -> str:
    match = re.search(r"확인 코드: (\S+)", mailer.outbox[-1].text)
    assert match
    return match.group(1)


def test_notification_email_flow(client: TestClient, owner: dict, mailer: MemoryMailer) -> None:
    response = client.put(
        "/api/v1/me/notification-email", headers=auth(owner), json={"email": "Alerts@Example.com"}
    )
    assert response.status_code == 200
    assert response.json() == {"email": "alerts@example.com", "verified": False}

    message = mailer.outbox[-1]
    assert message.to == "alerts@example.com"
    assert "/account/verify-email?token=" in message.text
    assert "초코" not in message.text  # no pet or schedule details in mail (NFR-025)

    verify = client.post(
        "/api/v1/me/notification-email/verify", json={"token": _token_from(mailer)}
    )
    assert verify.status_code == 200
    assert verify.json() == {"email": "alerts@example.com", "verified": True}
    me = client.get("/api/v1/me", headers=auth(owner)).json()
    assert me["notification_email_verified"] is True
    assert me["login_email"] == "owner@example.com"  # login identity untouched (6.1.1)


def test_verification_token_is_single_use(
    client: TestClient, owner: dict, mailer: MemoryMailer
) -> None:
    client.put(
        "/api/v1/me/notification-email", headers=auth(owner), json={"email": "a@example.com"}
    )
    token = _token_from(mailer)
    assert (
        client.post("/api/v1/me/notification-email/verify", json={"token": token}).status_code
        == 200
    )
    again = client.post("/api/v1/me/notification-email/verify", json={"token": token})
    assert again.status_code == 400
    assert error_code(again) == "invalid_token"


def test_new_request_invalidates_old_link(
    client: TestClient, owner: dict, mailer: MemoryMailer
) -> None:
    client.put(
        "/api/v1/me/notification-email", headers=auth(owner), json={"email": "a@example.com"}
    )
    first = _token_from(mailer)
    client.put(
        "/api/v1/me/notification-email", headers=auth(owner), json={"email": "b@example.com"}
    )
    assert (
        client.post("/api/v1/me/notification-email/verify", json={"token": first}).status_code
        == 400
    )


def test_expired_verification_token(
    client: TestClient, owner: dict, mailer: MemoryMailer, db_session: Session
) -> None:
    client.put(
        "/api/v1/me/notification-email", headers=auth(owner), json={"email": "a@example.com"}
    )
    verification = db_session.scalar(select(EmailVerification))
    assert verification is not None
    verification.expires_at = utcnow() - timedelta(seconds=1)
    db_session.flush()
    response = client.post(
        "/api/v1/me/notification-email/verify", json={"token": _token_from(mailer)}
    )
    assert response.status_code == 400


def test_remove_notification_email(client: TestClient, owner: dict) -> None:
    client.put(
        "/api/v1/me/notification-email", headers=auth(owner), json={"email": "a@example.com"}
    )
    assert client.delete("/api/v1/me/notification-email", headers=auth(owner)).status_code == 204
    me = client.get("/api/v1/me", headers=auth(owner)).json()
    assert me["notification_email"] is None
    assert me["notification_email_verified"] is False


def test_mail_failure_does_not_save_unconfirmed_address(
    client: TestClient, owner: dict, mailer: MemoryMailer, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.mail import MailDeliveryError

    def broken(message: object) -> None:
        raise MailDeliveryError("ConnectionRefusedError")

    monkeypatch.setattr(mailer, "send", broken)
    response = client.put(
        "/api/v1/me/notification-email", headers=auth(owner), json={"email": "a@example.com"}
    )
    assert response.status_code == 503
    assert error_code(response) == "mail_unavailable"
    assert client.get("/api/v1/me", headers=auth(owner)).json()["notification_email"] is None


# --- ownership (NFR-001, D-19) ------------------------------------------------------------------


def test_users_only_see_their_own_account(client: TestClient, owner: dict) -> None:
    other = signup(client, email="other@example.com")
    assert client.get("/api/v1/me", headers=auth(owner)).json()["id"] == owner["user"]["id"]
    assert (
        client.get("/api/v1/me", headers=bearer(other["access_token"])).json()["id"]
        == (other["user"]["id"])
    )


def test_get_owned_or_404_hides_other_users_rows(client: TestClient, db_session: Session) -> None:
    owner = signup(client)
    intruder = signup(client, email="intruder@example.com")
    owner_id = uuid.UUID(owner["user"]["id"])
    intruder_id = uuid.UUID(intruder["user"]["id"])
    owner_session = db_session.scalar(select(AuthSession).where(AuthSession.user_id == owner_id))
    assert owner_session is not None

    assert get_owned_or_404(db_session, AuthSession, owner_session.id, owner_id) is owner_session
    with pytest.raises(AppError) as caught:
        get_owned_or_404(db_session, AuthSession, owner_session.id, intruder_id)
    assert caught.value.status_code == 404  # same as "does not exist"
    with pytest.raises(AppError) as missing:
        get_owned_or_404(db_session, AuthSession, uuid.uuid4(), intruder_id)
    assert missing.value.status_code == 404


def test_deleting_user_removes_auth_rows(client: TestClient, db_session: Session) -> None:
    owner = signup(client)
    client.put(
        "/api/v1/me/notification-email",
        headers=bearer(owner["access_token"]),
        json={"email": "a@example.com"},
    )
    user = db_session.get(User, uuid.UUID(owner["user"]["id"]))
    db_session.delete(user)
    db_session.flush()
    for model in (AuthSession, EmailVerification):
        assert db_session.scalar(select(model)) is None
