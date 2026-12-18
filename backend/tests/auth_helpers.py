"""Helpers shared by auth tests."""

from fastapi.testclient import TestClient

PASSWORD = "correct horse 1"
EMAIL = "Owner@Example.com"


def signup(client: TestClient, email: str = EMAIL, password: str = PASSWORD) -> dict:
    response = client.post(
        "/api/v1/auth/signup",
        json={"email": email, "password": password, "password_confirm": password},
    )
    assert response.status_code == 201, response.text
    return response.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def error_code(response) -> str:
    return response.json()["error"]["code"]
