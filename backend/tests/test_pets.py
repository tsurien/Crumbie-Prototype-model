"""Pet API: one per account, validation, ownership, no P2 fields (step 4)."""

import threading
import uuid
from datetime import date

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.core.errors import AppError
from app.core.timeutil import get_today
from app.pets import age, service
from app.pets.models import Pet
from app.pets.schemas import PetCreate
from tests.auth_helpers import bearer, error_code, signup

TODAY = date(2026, 12, 17)
CHOCO = {"name": "초코", "species": "dog", "age_value": 3, "age_unit": "year"}


@pytest.fixture(autouse=True)
def fixed_today(app: FastAPI) -> None:
    app.dependency_overrides[get_today] = lambda: TODAY


@pytest.fixture
def owner(client: TestClient) -> dict[str, str]:
    return bearer(signup(client)["access_token"])


def create(client: TestClient, headers: dict, **overrides: object):
    return client.post("/api/v1/pets", headers=headers, json={**CHOCO, **overrides})


# --- create / read ------------------------------------------------------------------------


def test_new_account_has_no_pet(client: TestClient, owner: dict) -> None:
    assert client.get("/api/v1/pets", headers=owner).json() == {"items": []}
    assert client.get("/api/v1/me", headers=owner).json()["pet_id"] is None


def test_register_pet(client: TestClient, owner: dict, db_session: Session) -> None:
    response = create(client, owner, birth_date="2023-04-02")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["name"] == "초코"
    assert body["age_reference_date"] == "2026-12-17"
    assert body["birth_date"] == "2023-04-02"
    assert body["display_age"] == {"value": 3, "unit": "year", "text": "3살"}
    assert body["profile_photo_url"] is None

    assert client.get("/api/v1/me", headers=owner).json()["pet_id"] == body["id"]
    assert client.get("/api/v1/pets", headers=owner).json()["items"][0]["id"] == body["id"]
    assert client.get(f"/api/v1/pets/{body['id']}", headers=owner).status_code == 200
    user = db_session.scalar(select(User))
    assert user is not None and user.pet_registered_at is not None  # NFR-015 history


def test_register_without_birth_date_in_months(client: TestClient, owner: dict) -> None:
    response = create(client, owner, age_value=4, age_unit="month")
    assert response.status_code == 201
    assert response.json()["display_age"]["text"] == "약 4개월"
    assert response.json()["birth_date"] is None


def test_age_months_complete_on_target_month_end() -> None:
    assert age.full_months_between(date(2026, 1, 31), date(2026, 2, 28)) == 1
    assert age.full_months_between(date(2026, 1, 31), date(2026, 3, 30)) == 1
    assert age.full_months_between(date(2026, 1, 31), date(2026, 3, 31)) == 2


def test_register_and_update_adoption_date(client: TestClient, owner: dict) -> None:
    response = create(client, owner, birth_date="2023-04-02", adoption_date="2024-01-10")
    assert response.status_code == 201
    body = response.json()
    assert body["adoption_date"] == "2024-01-10"
    updated = client.patch(f"/api/v1/pets/{body['id']}", headers=owner, json={"adoption_date": None})
    assert updated.json()["adoption_date"] is None


@pytest.mark.parametrize(
    ("birth", "adoption", "code"),
    [
        (None, "2026-12-18", "adoption_date_not_past"),
        ("2023-04-02", "2023-04-01", "adoption_before_birth"),
    ],
)
def test_invalid_adoption_date_is_rejected(
    client: TestClient, owner: dict, birth: str | None, adoption: str, code: str
) -> None:
    assert error_code(create(client, owner, birth_date=birth, adoption_date=adoption)) == code


def test_name_is_trimmed(client: TestClient, owner: dict) -> None:
    assert create(client, owner, name="  초코  ").json()["name"] == "초코"


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"name": ""}, "name"),
        ({"name": "   "}, "name"),
        ({"name": "가" * 21}, "name"),
        ({"species": "rabbit"}, "species"),
        ({"age_value": -1}, "age_value"),
        ({"age_unit": "week"}, "age_unit"),
        ({"age_value": 41, "age_unit": "year"}, None),
        ({"age_value": 481, "age_unit": "month"}, None),
    ],
)
def test_invalid_input_is_rejected(
    client: TestClient, owner: dict, overrides: dict, field: str | None
) -> None:
    response = create(client, owner, **overrides)
    assert response.status_code == 422
    if field:
        assert response.json()["error"]["details"][0]["field"] == field


@pytest.mark.parametrize("missing", ["name", "species", "age_value", "age_unit"])
def test_required_fields(client: TestClient, owner: dict, missing: str) -> None:
    payload = {k: v for k, v in CHOCO.items() if k != missing}
    response = client.post("/api/v1/pets", headers=owner, json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == missing


def test_birth_date_in_future_is_rejected(client: TestClient, owner: dict) -> None:
    response = create(client, owner, birth_date="2026-12-18")
    assert response.status_code == 422
    assert error_code(response) == "birth_date_in_future"


def test_birth_date_must_match_entered_age(client: TestClient, owner: dict) -> None:
    response = create(client, owner, age_value=7, birth_date="2023-04-02")
    assert response.status_code == 422
    assert error_code(response) == "age_birth_mismatch"
    assert "3살" in response.json()["error"]["message"]


# --- one pet per account -----------------------------------------------------------------------


def test_second_pet_is_rejected(client: TestClient, owner: dict) -> None:
    assert create(client, owner).status_code == 201
    second = create(client, owner, name="두부", species="cat")
    assert second.status_code == 409
    assert error_code(second) == "pet_already_registered"


def test_registration_closed_after_pet_removed(
    client: TestClient, owner: dict, db_session: Session
) -> None:
    create(client, owner)
    # P2 permanent deletion is not an API yet; simulate it to check the history rule.
    db_session.execute(delete(Pet))
    db_session.flush()
    response = create(client, owner, name="두부")
    assert response.status_code == 409
    assert error_code(response) == "pet_registration_closed"


def test_concurrent_registrations_create_only_one(db_engine: Engine) -> None:
    """Two simultaneous requests for the same account: exactly one succeeds (real commits)."""
    with Session(db_engine) as setup:
        user = User(login_email=f"race-{uuid.uuid4().hex[:8]}@example.com")
        setup.add(user)
        setup.commit()
        user_id = user.id

    barrier = threading.Barrier(2)
    results: list[str] = []

    def register(name: str) -> None:
        with Session(db_engine) as session:
            barrier.wait()
            try:
                service.create_pet(
                    session,
                    user_id,
                    PetCreate(name=name, species="dog", age_value=1, age_unit="year"),
                    TODAY,
                )
                results.append("created")
            except AppError as exc:
                results.append(exc.code)

    threads = [threading.Thread(target=register, args=(n,)) for n in ("하나", "둘")]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        assert sorted(results) == ["created", "pet_already_registered"]
        with Session(db_engine) as check:
            count = check.scalar(
                select(func.count()).select_from(Pet).where(Pet.user_id == user_id)
            )
            assert count == 1
    finally:
        with Session(db_engine) as cleanup:
            cleanup.execute(delete(User).where(User.id == user_id))  # cascades to the pet
            cleanup.commit()


# --- update ---------------------------------------------------------------------------------


def test_update_name_keeps_age_reference_date(
    client: TestClient, owner: dict, app: FastAPI
) -> None:
    pet = create(client, owner, age_value=3, age_unit="month").json()
    app.dependency_overrides[get_today] = lambda: date(2027, 2, 17)
    response = client.patch(f"/api/v1/pets/{pet['id']}", headers=owner, json={"name": "초코볼"})
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "초코볼"
    assert body["age_reference_date"] == "2026-12-17"
    assert body["display_age"]["text"] == "약 5개월"  # 3 + 2 months elapsed


def test_update_age_resets_reference_date(client: TestClient, owner: dict, app: FastAPI) -> None:
    pet = create(client, owner).json()
    app.dependency_overrides[get_today] = lambda: date(2027, 1, 5)
    body = client.patch(
        f"/api/v1/pets/{pet['id']}", headers=owner, json={"age_value": 8, "age_unit": "month"}
    ).json()
    assert body["age_reference_date"] == "2027-01-05"
    assert body["display_age"]["text"] == "8개월"


def test_update_can_set_and_remove_birth_date(client: TestClient, owner: dict) -> None:
    pet = create(client, owner).json()
    url = f"/api/v1/pets/{pet['id']}"
    assert client.patch(url, headers=owner, json={"birth_date": "2023-06-01"}).status_code == 200
    mismatch = client.patch(url, headers=owner, json={"birth_date": "2016-01-01"})
    assert mismatch.status_code == 422
    removed = client.patch(url, headers=owner, json={"birth_date": None}).json()
    assert removed["birth_date"] is None


def test_update_validation(client: TestClient, owner: dict) -> None:
    pet = create(client, owner).json()
    url = f"/api/v1/pets/{pet['id']}"
    assert client.patch(url, headers=owner, json={"age_value": 2}).status_code == 422
    assert client.patch(url, headers=owner, json={"name": None}).status_code == 422
    assert client.patch(url, headers=owner, json={"species": "cat"}).json()["species"] == "cat"


# --- ownership and P2 fields ------------------------------------------------------------------


def test_other_users_pet_is_not_found(client: TestClient, owner: dict) -> None:
    pet = create(client, owner).json()
    intruder = bearer(signup(client, email="intruder@example.com")["access_token"])
    url = f"/api/v1/pets/{pet['id']}"
    for response in (
        client.get(url, headers=intruder),
        client.patch(url, headers=intruder, json={"name": "남의 개"}),
    ):
        assert response.status_code == 404
        assert error_code(response) == "not_found"
    assert client.get("/api/v1/pets", headers=intruder).json() == {"items": []}
    assert client.get(url, headers=owner).json()["name"] == "초코"


def test_unknown_pet_is_not_found(client: TestClient, owner: dict) -> None:
    assert client.get(f"/api/v1/pets/{uuid.uuid4()}", headers=owner).status_code == 404


def test_requires_login(client: TestClient) -> None:
    client.cookies.clear()
    assert client.get("/api/v1/pets").status_code == 401
    assert client.post("/api/v1/pets", json=CHOCO).status_code == 401


def test_p2_features_are_not_exposed(client: TestClient, owner: dict) -> None:
    pet = create(client, owner).json()
    assert "status" not in pet
    assert client.delete(f"/api/v1/pets/{pet['id']}", headers=owner).status_code == 405
    patched = client.patch(
        f"/api/v1/pets/{pet['id']}", headers=owner, json={"status": "deceased"}
    ).json()
    assert "status" not in patched  # unknown field ignored, status stays "living"
    paths = client.get("/openapi.json").json()["paths"]
    assert "delete" not in paths["/api/v1/pets/{pet_id}"]


def test_deleting_user_deletes_pet(client: TestClient, owner: dict, db_session: Session) -> None:
    create(client, owner)
    db_session.execute(delete(User))
    db_session.flush()
    assert db_session.scalar(select(func.count()).select_from(Pet)) == 0
