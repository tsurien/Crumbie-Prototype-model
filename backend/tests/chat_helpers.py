"""Helpers for chatbot and activity tests (step 6)."""

import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi.testclient import TestClient

# 2026-12-17 10:30 KST (Thursday)
NOW = datetime(2026, 12, 17, 1, 30, tzinfo=UTC)
TODAY = date(2026, 12, 17)
CHOCO = {"name": "초코", "species": "dog", "age_value": 3, "age_unit": "year"}


def intents(*names: str) -> dict[str, Any]:
    return {"intents": list(names)}


def item(
    type_: str = "walk",
    *,
    title: str = "산책",
    description: str = "공원 산책",
    date_expression: str | None = None,
    time_expression: str | None = None,
    clock_time: str | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "type": type_,
        "title": title,
        "description": description,
        "date_expression": date_expression,
        "time_expression": time_expression,
        "clock_time": clock_time,
        "tags": tags or [],
    }


def extraction(*items: dict[str, Any], health: bool = False) -> dict[str, Any]:
    return {"items": list(items), "health_mentioned": health}


def rag(
    subject: str | None,
    status: str = "asking",
    *,
    diagnosis: bool = False,
) -> dict[str, Any]:
    return {"subject": subject, "status": status, "asks_diagnosis_or_prescription": diagnosis}


def register_pet(client: TestClient, headers: dict[str, str]) -> str:
    response = client.post("/api/v1/pets", headers=headers, json=CHOCO)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def new_conversation(client: TestClient, headers: dict[str, str]) -> str:
    response = client.post("/api/v1/conversations", headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def send(
    client: TestClient,
    headers: dict[str, str],
    conversation_id: str,
    content: str,
    key: str | None = None,
    **extra: Any,
):
    return client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers={**headers, "Idempotency-Key": key or str(uuid.uuid4())},
        json={"content": content, **extra},
    )


def act(
    client: TestClient,
    headers: dict[str, str],
    conversation_id: str,
    action_id: str,
    key: str | None = None,
):
    return client.post(
        f"/api/v1/conversations/{conversation_id}/actions",
        headers={**headers, "Idempotency-Key": key or str(uuid.uuid4())},
        json={"action_id": action_id},
    )


def cards(reply: dict[str, Any]) -> list[dict[str, Any]]:
    return reply["assistant_message"]["cards"]
