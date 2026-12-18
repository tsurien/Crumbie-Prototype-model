"""Activity API: read, edit, delete, list filters, ownership (step 6, FR-024~027)."""

import uuid
from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.activities import service
from app.activities.models import Activity, ActivityType, DateSource
from app.core.errors import AppError
from app.core.timeutil import get_now, get_today
from app.pets.models import Pet
from tests.auth_helpers import bearer, error_code, signup
from tests.chat_helpers import NOW, TODAY, register_pet


@pytest.fixture(autouse=True)
def fixed_now(app: FastAPI) -> Iterator[None]:
    app.dependency_overrides[get_now] = lambda: NOW
    app.dependency_overrides[get_today] = lambda: TODAY
    yield


@pytest.fixture
def owner(client: TestClient) -> dict[str, str]:
    return bearer(signup(client)["access_token"])


@pytest.fixture
def pet_id(client: TestClient, owner: dict) -> str:
    return register_pet(client, owner)


def add(
    db: Session,
    pet_id: str,
    type_: ActivityType = ActivityType.WALK,
    on: date = TODAY,
    tags: list[str] | None = None,
) -> Activity:
    pet = uuid.UUID(pet_id)
    user_id = db.scalar(select(Pet.user_id).where(Pet.id == pet))
    activity = service.create_activity(
        db,
        service.NewActivity(
            user_id=user_id,
            pet_id=pet,
            type=type_,
            occurred_on=on,
            date_source=DateSource.USER,
            posted_at=NOW,
            tags=tags or [],
        ),
        TODAY,
    )
    db.flush()
    return activity


def url(pet_id: str, activity_id: object = "") -> str:
    base = f"/api/v1/pets/{pet_id}/activities"
    return f"{base}/{activity_id}" if activity_id else base


def test_create_rejects_future_date(db_session: Session, pet_id: str) -> None:
    with pytest.raises(AppError) as exc:
        add(db_session, pet_id, on=TODAY + timedelta(days=1))
    assert exc.value.code == "activity_date_in_future"


def test_default_title_and_clean_tags(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    activity = add(db_session, pet_id, tags=["#공원", " 공원 ", "첫눈", "x" * 30])
    body = client.get(url(pet_id, activity.id), headers=owner).json()
    assert body["title"] == "산책"
    assert body["tags"] == ["공원", "첫눈"]
    assert body["photo_ids"] == []


def test_update_fields(client: TestClient, owner: dict, pet_id: str, db_session: Session) -> None:
    activity = add(db_session, pet_id, tags=["공원"])
    activity.date_source = DateSource.POSTING_DEFAULT
    db_session.flush()
    response = client.patch(
        url(pet_id, activity.id),
        headers=owner,
        json={
            "type": "grooming",
            "title": "미용실",
            "occurred_on": "2026-12-10",
            "time_of_day": "morning",
            "tags": ["미용실", "공원"],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["type"] == "grooming"
    assert body["occurred_on"] == "2026-12-10"
    assert body["date_source"] == "user"
    assert body["time_of_day"] == "morning"
    assert set(body["tags"]) == {"미용실", "공원"}
    origins = {t.tag: t.origin for t in db_session.get(Activity, activity.id).tags}
    assert origins == {"공원": "auto", "미용실": "manual"}

    cleared = client.patch(url(pet_id, activity.id), headers=owner, json={"time_of_day": None})
    assert cleared.json()["time_of_day"] is None


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        ({"occurred_on": "2026-12-18"}, 422),
        ({"title": ""}, 422),
        ({"type": None}, 422),
        ({"type": "nap"}, 422),
    ],
)
def test_update_validation(
    client: TestClient, owner: dict, pet_id: str, db_session: Session, payload: dict, status: int
) -> None:
    activity = add(db_session, pet_id)
    assert client.patch(url(pet_id, activity.id), headers=owner, json=payload).status_code == status


def test_delete(client: TestClient, owner: dict, pet_id: str, db_session: Session) -> None:
    activity = add(db_session, pet_id, tags=["공원"])
    assert client.delete(url(pet_id, activity.id), headers=owner).status_code == 204
    assert client.get(url(pet_id, activity.id), headers=owner).status_code == 404


def test_list_filters_and_cursor(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    for days in range(5):
        add(db_session, pet_id, ActivityType.WALK, TODAY - timedelta(days=days))
    add(db_session, pet_id, ActivityType.VET, TODAY - timedelta(days=1))

    page = client.get(url(pet_id) + "?limit=4", headers=owner).json()
    assert len(page["items"]) == 4
    days = [i["occurred_on"] for i in page["items"]]
    assert days == sorted(days, reverse=True)
    rest = client.get(url(pet_id) + f"?limit=4&cursor={page['next_cursor']}", headers=owner).json()
    assert len(rest["items"]) == 2
    assert rest["next_cursor"] is None
    all_ids = {i["id"] for i in page["items"] + rest["items"]}
    assert len(all_ids) == 6

    vets = client.get(url(pet_id) + "?type=vet", headers=owner).json()["items"]
    assert [v["type"] for v in vets] == ["vet"]
    ranged = client.get(url(pet_id) + "?from=2026-12-15&to=2026-12-16", headers=owner).json()
    assert {i["occurred_on"] for i in ranged["items"]} == {"2026-12-15", "2026-12-16"}
    bad = client.get(url(pet_id) + "?from=2026-12-16&to=2026-12-15", headers=owner)
    assert error_code(bad) == "invalid_date_range"
    assert client.get(url(pet_id) + "?cursor=bad", headers=owner).status_code == 400


def test_other_user_gets_404(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    activity = add(db_session, pet_id)
    other = bearer(signup(client, email="other@example.com")["access_token"])
    other_pet = register_pet(client, other)
    assert client.get(url(pet_id), headers=other).status_code == 404
    assert client.get(url(pet_id, activity.id), headers=other).status_code == 404
    assert client.get(url(other_pet, activity.id), headers=other).status_code == 404
    assert client.patch(url(pet_id, activity.id), headers=other, json={}).status_code == 404
    assert client.delete(url(pet_id, activity.id), headers=other).status_code == 404
    assert db_session.get(Activity, activity.id) is not None


def test_activities_deleted_with_user(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    from app.auth.models import User

    activity_id = add(db_session, pet_id, tags=["공원"]).id
    db_session.delete(db_session.scalar(select(User)))
    db_session.flush()
    db_session.expire_all()
    assert db_session.get(Activity, activity_id) is None
