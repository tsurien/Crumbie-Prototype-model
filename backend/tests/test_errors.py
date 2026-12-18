"""Every failure uses the same envelope and leaks no internals or input values."""

import pytest
from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.errors import AppError

SECRET_EMAIL = "owner@example.com"


class SignupForm(BaseModel):
    email: str
    password: str
    age: int


def _with_test_routes(app: FastAPI) -> FastAPI:
    router = APIRouter(prefix="/_test")

    @router.get("/boom")
    def boom() -> None:
        raise RuntimeError(f"db password=hunter2 for {SECRET_EMAIL}")

    @router.get("/conflict")
    def conflict() -> None:
        raise HTTPException(status_code=409, detail="이미 등록된 반려동물이 있어요.")

    @router.get("/app-error")
    def app_error() -> None:
        raise AppError(409, "pet_already_registered", "반려동물은 한 마리만 등록할 수 있어요.")

    @router.post("/signup")
    def signup(form: SignupForm) -> dict[str, str]:
        return {"ok": "yes"}

    app.include_router(router)
    return app


@pytest.fixture
def error_client(app: FastAPI) -> TestClient:
    return TestClient(_with_test_routes(app), raise_server_exceptions=False)


def _assert_envelope(body: dict, code: str) -> dict:
    assert set(body) == {"error"}
    error = body["error"]
    assert set(error) == {"code", "message", "details", "request_id"}
    assert error["code"] == code
    assert error["message"]
    assert error["request_id"]
    return error


def test_unknown_route_returns_not_found_envelope(error_client: TestClient) -> None:
    response = error_client.get("/no-such-path")
    assert response.status_code == 404
    error = _assert_envelope(response.json(), "not_found")
    assert error["message"] == "찾을 수 없어요."


def test_method_not_allowed_envelope(error_client: TestClient) -> None:
    response = error_client.post("/health")
    assert response.status_code == 405
    _assert_envelope(response.json(), "method_not_allowed")


def test_http_exception_keeps_korean_detail(error_client: TestClient) -> None:
    response = error_client.get("/_test/conflict")
    assert response.status_code == 409
    error = _assert_envelope(response.json(), "conflict")
    assert error["message"] == "이미 등록된 반려동물이 있어요."


def test_app_error_uses_its_own_code(error_client: TestClient) -> None:
    response = error_client.get("/_test/app-error")
    assert response.status_code == 409
    _assert_envelope(response.json(), "pet_already_registered")


def test_validation_error_lists_fields_without_input_values(error_client: TestClient) -> None:
    response = error_client.post(
        "/_test/signup",
        json={"email": SECRET_EMAIL, "password": "pw-should-not-echo", "age": "many"},
    )
    assert response.status_code == 422
    error = _assert_envelope(response.json(), "validation_error")
    assert [detail["field"] for detail in error["details"]] == ["age"]
    assert "pw-should-not-echo" not in response.text
    assert SECRET_EMAIL not in response.text
    assert "many" not in response.text


def test_unhandled_exception_hides_internals(error_client: TestClient) -> None:
    response = error_client.get("/_test/boom")
    assert response.status_code == 500
    error = _assert_envelope(response.json(), "internal_error")
    assert response.headers["X-Request-ID"] == error["request_id"]
    for leaked in ("RuntimeError", "Traceback", "hunter2", SECRET_EMAIL):
        assert leaked not in response.text


def test_unhandled_exception_log_is_redacted(
    error_client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    error_client.get("/_test/boom", headers={"X-Request-ID": "trace-12345678"})
    logs = capsys.readouterr().out
    assert "unhandled exception" in logs
    assert "trace-12345678" in logs
    assert "hunter2" not in logs
    assert SECRET_EMAIL not in logs
