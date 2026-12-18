"""Diaries: draft approval, photo preservation, deletion, sharing and grounding."""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.budget import CircuitBreaker, InMemoryUsageStore
from app.ai.diary import DiaryGenerationLimitError, generate
from app.ai.errors import AIOutputError
from app.ai.llm import LLMClient
from app.ai.providers import FakeProvider
from app.care.models import DocStatus, TempDocument
from app.core.config import Settings
from app.diaries.models import Diary, DiaryPhoto
from app.diaries.service import process_one
from tests.auth_helpers import bearer, signup
from tests.chat_helpers import register_pet
from tests.photo_helpers import upload_one
from tests.test_photos import TODAY, make_activity, user_id_of


@pytest.fixture
def owner(client: TestClient) -> dict[str, str]:
    return bearer(signup(client)["access_token"])


@pytest.fixture
def pet_id(client: TestClient, owner: dict[str, str]) -> str:
    return register_pet(client, owner)


@pytest.fixture
def llm(settings: Settings) -> LLMClient:
    return LLMClient(
        FakeProvider(),
        settings,
        InMemoryUsageStore(),
        CircuitBreaker(100, 60),
        sleep=lambda _: None,
    )


def path(pet_id: str) -> str:
    return f"/api/v1/pets/{pet_id}/diaries"


def start(client: TestClient, owner: dict[str, str], pet_id: str, key: str | None = None, **extra):
    body = {"period_start": TODAY.isoformat(), "period_end": TODAY.isoformat(), **extra}
    return client.post(
        path(pet_id), headers={**owner, "Idempotency-Key": key or str(uuid.uuid4())}, json=body
    )


def draft(client: TestClient, owner: dict[str, str], pet_id: str, db: Session, llm: LLMClient):
    response = start(client, owner, pet_id)
    assert response.status_code == 202, response.text
    diary_id = response.json()["diary_id"]
    assert process_one(db, llm)
    result = client.get(f"{path(pet_id)}/{diary_id}", headers=owner)
    assert result.status_code == 200, result.text
    return result.json()


def test_draft_is_not_listed_and_only_confirmed_records_are_used(
    client: TestClient, owner: dict[str, str], pet_id: str, db_session: Session, llm: LLMClient
):
    user_id = user_id_of(client, owner)
    make_activity(db_session, pet_id, user_id)
    db_session.add(
        TempDocument(
            user_id=user_id,
            pet_id=uuid.UUID(pet_id),
            status=DocStatus.REVIEW,
            storage_key=None,
            mime_type="image/jpeg",
            draft={"secret": "승인되지 않은 진단"},
            masked_count=0,
            needs_confirmation=[],
            expires_at=datetime.now(UTC),
        )
    )
    db_session.commit()
    item = draft(client, owner, pet_id, db_session, llm)
    assert item["status"] == "draft"
    assert any(
        source["type"] == "activity"
        for paragraph in item["paragraphs"]
        for source in paragraph["sources"]
    )
    assert "승인되지 않은 진단" not in str(item["paragraphs"])
    assert client.get(path(pet_id), headers=owner).json()["items"] == []
    pending = client.get(path(pet_id) + "/pending", headers=owner).json()["items"]
    assert len(pending) == 1 and pending[0]["status"] == "draft"


def test_approval_keeps_independent_image_after_photo_deletion_and_removes_diary(
    client: TestClient,
    owner: dict[str, str],
    pet_id: str,
    db_session: Session,
    llm: LLMClient,
    settings: Settings,
):
    user_id = user_id_of(client, owner)
    make_activity(db_session, pet_id, user_id)
    photo = upload_one(client, owner, pet_id, comment="산책 사진")
    item = draft(client, owner, pet_id, db_session, llm)
    assert photo["id"] in [c["id"] for c in item["candidates"]]
    url = f"{path(pet_id)}/{item['id']}"
    payload = {"title": "우리의 하루", "paragraphs": item["paragraphs"], "photo_ids": [photo["id"]]}
    key = str(uuid.uuid4())
    saved = client.post(url + "/approve", headers={**owner, "Idempotency-Key": key}, json=payload)
    assert saved.status_code == 200, saved.text
    repeated = client.post(
        url + "/approve", headers={**owner, "Idempotency-Key": key}, json=payload
    )
    assert repeated.status_code == 200 and repeated.headers["Idempotent-Replayed"] == "true"
    assert len(client.get(path(pet_id), headers=owner).json()["items"]) == 1
    assert client.get(path(pet_id) + "/pending", headers=owner).json()["items"] == []
    copy = saved.json()["photos"][0]
    assert (
        client.delete(f"/api/v1/pets/{pet_id}/photos/{photo['id']}", headers=owner).status_code
        == 204
    )
    assert client.get(copy["url"]).status_code == 200
    pdf = client.get(url + "/export.pdf", headers=owner)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert b"/Subtype /Image" in pdf.content
    copied = db_session.scalar(select(DiaryPhoto))
    assert copied.source_photo_id is None
    saved_key = copied.storage_key
    assert (Path(settings.storage_local_path) / saved_key).exists()
    assert client.delete(url, headers=owner).status_code == 204
    assert client.get(url, headers=owner).status_code == 404
    assert client.get(path(pet_id), headers=owner).json()["items"] == []
    assert not (Path(settings.storage_local_path) / saved_key).exists()


def test_share_is_scoped_revocable_and_deleted_with_diary(
    client: TestClient, owner: dict[str, str], pet_id: str, db_session: Session, llm: LLMClient
):
    make_activity(db_session, pet_id, user_id_of(client, owner))
    photo = upload_one(client, owner, pet_id, comment="사진 설명")
    item = draft(client, owner, pet_id, db_session, llm)
    url = f"{path(pet_id)}/{item['id']}"
    body = {"include_title": True, "include_body": True, "photo_ids": []}
    assert client.post(url + "/share-links", headers=owner, json=body).status_code == 409
    approved = client.post(
        url + "/approve",
        headers={**owner, "Idempotency-Key": str(uuid.uuid4())},
        json={"title": "제목 비공개", "paragraphs": item["paragraphs"], "photo_ids": [photo["id"]]},
    ).json()
    body["photo_ids"] = [approved["photos"][0]["id"]]
    link = client.post(url + "/share-links", headers=owner, json=body).json()
    token = link["url"].rsplit("/", 1)[1]
    public = client.get(f"/api/v1/public/diary-shares/{token}")
    assert public.status_code == 200
    assert public.json()["title"] == "제목 비공개"
    assert public.json()["paragraphs"]
    image_url = public.json()["photo_urls"][0]
    assert client.get(image_url).status_code == 200
    assert client.delete(url + "/share-links/" + link["id"], headers=owner).status_code == 204
    assert client.get(f"/api/v1/public/diary-shares/{token}").status_code == 404
    assert client.get(image_url).status_code == 404
    second = client.post(url + "/share-links", headers=owner, json=body).json()
    second_token = second["url"].rsplit("/", 1)[1]
    second_page = f"/api/v1/public/diary-shares/{second_token}"
    second_image = client.get(second_page).json()["photo_urls"][0]
    assert client.delete(url, headers=owner).status_code == 204
    assert client.get(second_page).status_code == 404
    assert client.get(second_image).status_code == 404
    assert (
        client.get(f"/api/v1/pets/{pet_id}/photos/{photo['id']}", headers=owner).status_code == 200
    )


def test_saved_diary_is_snapshot_and_editable(
    client: TestClient, owner: dict[str, str], pet_id: str, db_session: Session, llm: LLMClient
):
    activity = make_activity(db_session, pet_id, user_id_of(client, owner))
    item = draft(client, owner, pet_id, db_session, llm)
    url = f"{path(pet_id)}/{item['id']}"
    saved = client.post(
        url + "/approve",
        headers={**owner, "Idempotency-Key": str(uuid.uuid4())},
        json={"title": "처음 제목", "paragraphs": item["paragraphs"], "photo_ids": []},
    )
    assert saved.status_code == 200
    original = saved.json()["paragraphs"]
    activity.title = "바뀐 활동"
    db_session.commit()
    assert client.get(url, headers=owner).json()["paragraphs"] == original
    new_item = draft(client, owner, pet_id, db_session, llm)
    assert any("바뀐 활동" in paragraph["text"] for paragraph in new_item["paragraphs"])
    edited = client.patch(
        url,
        headers=owner,
        json={"title": "새 제목", "paragraphs": [{"text": "직접 수정한 내용", "sources": []}]},
    )
    assert edited.status_code == 200
    assert client.get(url, headers=owner).json()["title"] == "새 제목"
    assert client.get(url, headers=owner).json()["paragraphs"][0]["text"] == "직접 수정한 내용"
    assert client.patch(url, headers=owner, json={"title": "   "}).status_code == 422


def test_large_request_requires_confirmation_and_other_user_cannot_access(
    client: TestClient, owner: dict[str, str], pet_id: str, db_session: Session, llm: LLMClient
):
    user_id = user_id_of(client, owner)
    for _ in range(51):
        make_activity(db_session, pet_id, user_id)
    db_session.commit()
    result = start(client, owner, pet_id)
    assert result.json()["status"] == "range_confirm" and result.json()["record_count"] == 51
    assert db_session.scalar(select(func.count()).select_from(Diary)) == 0
    accepted = start(client, owner, pet_id, confirm_large_range=True)
    assert accepted.json()["status"] == "generating"
    client.cookies.clear()
    other = bearer(signup(client, email="other@example.com")["access_token"])
    assert (
        client.get(f"{path(pet_id)}/{accepted.json()['diary_id']}", headers=other).status_code
        == 404
    )


def test_grounding_rejects_unverified_sentence(settings: Settings):
    provider = FakeProvider().script(
        {"paragraphs": [{"text": "근거 없는 사실", "source_keys": ["0"]}]},
        {"items": [{"index": 0, "supported": False}]},
    )
    llm = LLMClient(
        provider, settings, InMemoryUsageStore(), CircuitBreaker(100, 60), sleep=lambda _: None
    )
    sources = [
        {"type": "activity", "id": str(uuid.uuid4()), "date": TODAY.isoformat(), "text": "산책"}
    ]
    with pytest.raises(AIOutputError):
        generate(llm, sources, "")


def test_offline_long_range_does_not_silently_drop_facts(llm: LLMClient):
    sources = [
        {"type": "activity", "id": str(uuid.uuid4()), "date": TODAY.isoformat(), "text": "산책"}
        for _ in range(101)
    ]
    with pytest.raises(DiaryGenerationLimitError):
        generate(llm, sources, "")


def test_draft_can_use_other_owned_photo_from_period_but_not_outside_it(
    client: TestClient, owner: dict[str, str], pet_id: str, db_session: Session, llm: LLMClient
):
    make_activity(db_session, pet_id, user_id_of(client, owner))
    photos = [upload_one(client, owner, pet_id, comment=f"사진 {index}") for index in range(4)]
    outside = upload_one(
        client, owner, pet_id, activity_date=(TODAY - timedelta(days=1)).isoformat()
    )
    item = draft(client, owner, pet_id, db_session, llm)
    suggested = {photo["id"] for photo in item["candidates"]}
    other_photo = next(photo for photo in photos if photo["id"] not in suggested)
    original_photo = next(photo for photo in photos if photo["id"] in suggested)
    url = f"{path(pet_id)}/{item['id']}/approve"

    def headers():
        return {**owner, "Idempotency-Key": str(uuid.uuid4())}

    body = {"title": "우리의 하루", "paragraphs": item["paragraphs"], "photo_ids": [outside["id"]]}
    assert client.post(url, headers=headers(), json=body).status_code == 409
    client.cookies.clear()
    other_owner = bearer(signup(client, email="other-photo@example.com")["access_token"])
    other_pet = register_pet(client, other_owner)
    foreign = upload_one(client, other_owner, other_pet)
    body["photo_ids"] = [foreign["id"]]
    assert client.post(url, headers=headers(), json=body).status_code == 409
    body["photo_ids"] = [photo["id"] for photo in photos[:3]]
    assert client.post(url, headers=headers(), json=body).status_code == 422
    body["photo_ids"] = [other_photo["id"], original_photo["id"]]
    saved = client.post(url, headers=headers(), json=body)
    assert saved.status_code == 200, saved.text
    assert len(saved.json()["photos"]) == 2
    assert all(client.get(photo["url"]).status_code == 200 for photo in saved.json()["photos"])
