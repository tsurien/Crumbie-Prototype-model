import re

import pytest
from fastapi.testclient import TestClient


def test_generates_request_id_when_missing(client: TestClient) -> None:
    response = client.get("/health")
    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["X-Request-ID"])


def test_echoes_valid_incoming_request_id(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "frontend-req-0001"})
    assert response.headers["X-Request-ID"] == "frontend-req-0001"


@pytest.mark.parametrize(
    "bad", ["short", "has space inside!!", "x" * 200, "<script>alert</script>"]
)
def test_replaces_malformed_incoming_request_id(client: TestClient, bad: str) -> None:
    response = client.get("/health", headers={"X-Request-ID": bad})
    assert response.headers["X-Request-ID"] != bad
    assert re.fullmatch(r"[0-9a-f]{32}", response.headers["X-Request-ID"])


def test_error_body_and_header_share_request_id(client: TestClient) -> None:
    response = client.get("/missing", headers={"X-Request-ID": "trace-abcdef12"})
    assert response.headers["X-Request-ID"] == "trace-abcdef12"
    assert response.json()["error"]["request_id"] == "trace-abcdef12"


def test_access_log_carries_request_id(
    client: TestClient, capsys: pytest.CaptureFixture[str]
) -> None:
    client.get("/health?email=someone@example.com", headers={"X-Request-ID": "trace-logline1"})
    lines = [line for line in capsys.readouterr().out.splitlines() if "trace-logline1" in line]
    assert lines, "access log line with the request ID was not written"
    assert '"path": "/health"' in lines[-1]
    assert "someone@example.com" not in lines[-1]
