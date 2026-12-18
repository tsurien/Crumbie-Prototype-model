from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine

from app.core.db import get_engine


def test_ready_ok_when_database_is_up(client: TestClient, db_engine: Engine) -> None:
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"db": "ok"}}


def test_ready_fails_but_liveness_survives_when_database_is_down(
    app: FastAPI, client: TestClient
) -> None:
    # Port 1 refuses connections immediately.
    broken = create_engine(
        "postgresql+psycopg://nobody:nothing@127.0.0.1:1/none",
        connect_args={"connect_timeout": 1},
    )
    app.dependency_overrides[get_engine] = lambda: broken
    try:
        ready = client.get("/health/ready")
        live = client.get("/health")
    finally:
        app.dependency_overrides.clear()
        broken.dispose()

    assert ready.status_code == 503
    assert ready.json() == {"status": "unavailable", "checks": {"db": "fail"}}
    assert live.status_code == 200
