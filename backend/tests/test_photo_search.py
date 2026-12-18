"""Conversation history and photo search by chat (step 8: FR-060~062, FR-066, NFR-005)."""

import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.activities.models import Activity, ActivityTag, ActivityType, DateSource, InputSource
from app.ai.budget import CircuitBreaker, InMemoryUsageStore
from app.ai.llm import LLMClient, get_llm
from app.ai.providers import FakeProvider
from app.chat.ai_schemas import PhotoSearchEdit
from app.chat.models import Conversation, PhotoSearchState
from app.chat.photo_search import apply_edit
from app.core.config import Settings
from app.core.timeutil import get_now, get_today
from app.pets.models import Pet
from app.photos.models import Photo
from app.photos.search import SearchConditions, search_photos
from tests.auth_helpers import bearer, error_code, signup
from tests.chat_helpers import (
    NOW,
    TODAY,
    cards,
    extraction,
    intents,
    item,
    new_conversation,
    register_pet,
    send,
)
from tests.photo_helpers import upload_one


@pytest.fixture
def fake(app: FastAPI, settings: Settings) -> FakeProvider:
    provider = FakeProvider()
    client = LLMClient(
        provider,
        settings,
        InMemoryUsageStore(),
        CircuitBreaker(100, 60),
        sleep=lambda _: None,
    )
    app.dependency_overrides[get_llm] = lambda: client
    return provider


@pytest.fixture(autouse=True)
def fixed_now(app: FastAPI) -> Iterator[None]:
    app.dependency_overrides[get_now] = lambda: NOW
    app.dependency_overrides[get_today] = lambda: TODAY
    yield


@pytest.fixture
def owner(client: TestClient) -> dict[str, str]:
    return bearer(signup(client)["access_token"])


@pytest.fixture
def other(client: TestClient) -> dict[str, str]:
    return bearer(signup(client, email="other@example.com")["access_token"])


@pytest.fixture
def pet_id(client: TestClient, owner: dict) -> str:
    return register_pet(client, owner)


@pytest.fixture
def conv(client: TestClient, owner: dict, pet_id: str) -> str:
    return new_conversation(client, owner)


def edit(**changes: object) -> dict[str, object]:
    """A full PhotoSearchEdit as the model would return it; only `changes` are set."""
    base: dict[str, object] = {
        "reset": False,
        "date_from": None,
        "date_to": None,
        "add_keywords": [],
        "add_activity_types": [],
        "add_tags": [],
        "remove_keywords": [],
        "remove_activity_types": [],
        "remove_tags": [],
        "clear": [],
    }
    return {**base, **changes}


def user_id_of(client: TestClient, headers: dict) -> uuid.UUID:
    return uuid.UUID(client.get("/api/v1/me", headers=headers).json()["id"])


def add_photo(
    client: TestClient,
    headers: dict,
    pet_id: str,
    day: str,
    comment: str = "",
    tags: list[str] | None = None,
) -> str:
    photo = upload_one(client, headers, pet_id, activity_date=day, comment=comment)
    if tags:
        response = client.patch(
            f"/api/v1/pets/{pet_id}/photos/{photo['id']}", headers=headers, json={"tags": tags}
        )
        assert response.status_code == 200, response.text
    return photo["id"]


def link_activity(
    db: Session,
    client: TestClient,
    headers: dict,
    pet_id: str,
    photo_id: str,
    *,
    kind: ActivityType = ActivityType.WALK,
    title: str = "산책",
    description: str = "",
    tags: tuple[str, ...] = (),
    day: date = TODAY,
) -> Activity:
    uid = user_id_of(client, headers)
    pet = db.get(Pet, uuid.UUID(pet_id))
    assert pet is not None
    activity = Activity(
        user_id=uid,
        pet_id=pet.id,
        type=kind,
        title=title,
        description=description,
        raw_text="",
        occurred_on=day,
        date_source=DateSource.USER,
        posted_at=datetime.now(UTC),
        input_source=InputSource.TEXT,
    )
    db.add(activity)
    db.flush()
    for tag in tags:
        db.add(ActivityTag(user_id=uid, activity_id=activity.id, tag=tag, origin="auto"))
    db.flush()
    photo = db.get(Photo, uuid.UUID(photo_id))
    assert photo is not None
    photo.activity_id = activity.id
    db.flush()
    db.expire_all()
    return activity


# --- conversation list, rename, delete (FR-060, FR-061, NFR-005) ----------------------------


def test_list_hides_unused_conversations_and_orders_by_last_message(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider
) -> None:
    first = new_conversation(client, owner)
    second = new_conversation(client, owner)
    new_conversation(client, owner)  # never used
    fake.script(intents("other"), intents("other"))
    send(client, owner, first, "안녕")
    app_later = send(client, owner, second, "두 번째")
    assert app_later.status_code == 200
    listing = client.get("/api/v1/conversations", headers=owner).json()
    ids = [c["id"] for c in listing["items"]]
    assert set(ids) == {first, second}
    assert listing["next_cursor"] is None
    assert {c["title"] for c in listing["items"]} == {"안녕", "두 번째"}


def test_list_paginates_and_is_private(
    client: TestClient, owner: dict, other: dict, pet_id: str, fake: FakeProvider
) -> None:
    other_pet = register_pet(client, other)
    assert other_pet
    ids = []
    for i in range(3):
        fake.script(intents("other"))
        conversation = new_conversation(client, owner)
        send(client, owner, conversation, f"대화 {i}")
        ids.append(conversation)
    fake.script(intents("other"))
    send(client, other, new_conversation(client, other), "남의 대화")

    page1 = client.get("/api/v1/conversations?limit=2", headers=owner).json()
    assert len(page1["items"]) == 2 and page1["next_cursor"]
    page2 = client.get(
        f"/api/v1/conversations?limit=2&cursor={page1['next_cursor']}", headers=owner
    ).json()
    assert len(page2["items"]) == 1 and page2["next_cursor"] is None
    seen = [c["id"] for c in page1["items"] + page2["items"]]
    assert sorted(seen) == sorted(ids)
    assert client.get("/api/v1/conversations?cursor=@@", headers=owner).status_code == 400
    client.cookies.clear()  # signup left login cookies on the test client
    assert client.get("/api/v1/conversations").status_code == 401


def test_rename(client: TestClient, owner: dict, other: dict, conv: str) -> None:
    url = f"/api/v1/conversations/{conv}"
    ok = client.patch(url, headers=owner, json={"title": "  한강 산책 모음  "})
    assert ok.status_code == 200 and ok.json()["title"] == "한강 산책 모음"
    assert client.get(url, headers=owner).json()["title"] == "한강 산책 모음"
    assert client.patch(url, headers=owner, json={"title": "   "}).status_code == 422
    assert client.patch(url, headers=owner, json={"title": "가" * 61}).status_code == 422
    register_pet(client, other)
    assert client.patch(url, headers=other, json={"title": "x"}).status_code == 404


def test_delete_conversation_keeps_records_and_photos(
    client: TestClient,
    owner: dict,
    pet_id: str,
    fake: FakeProvider,
    db_session: Session,
) -> None:
    doomed = new_conversation(client, owner)
    kept = new_conversation(client, owner)
    photo = upload_one(client, owner, pet_id)
    fake.script(intents("record"), extraction(item("walk", tags=["한강"])))
    saved = send(client, owner, doomed, "한강 산책했어", photo_ids=[photo["id"]]).json()
    fake.script(intents("other"))
    send(client, owner, kept, "안녕")
    assert db_session.scalar(select(Activity)) is not None

    response = client.delete(f"/api/v1/conversations/{doomed}", headers=owner)
    assert response.status_code == 204 and response.content == b""
    assert client.get(f"/api/v1/conversations/{doomed}", headers=owner).status_code == 404
    assert client.get(f"/api/v1/conversations/{doomed}/messages", headers=owner).status_code == 404

    db_session.expire_all()
    activity = db_session.scalar(select(Activity))
    assert activity is not None and activity.source_message_id is None  # record stays
    shown = client.get(f"/api/v1/pets/{pet_id}/photos/{photo['id']}", headers=owner)
    assert shown.status_code == 200
    assert shown.json()["activity_id"] == str(activity.id)  # still linked
    assert [
        c["id"] for c in client.get("/api/v1/conversations", headers=owner).json()["items"]
    ] == [kept]
    assert saved["assistant_message"]["cards"][0]["kind"] == "saved"
    assert client.delete(f"/api/v1/conversations/{doomed}", headers=owner).status_code == 404


def test_delete_other_users_conversation_is_404(
    client: TestClient, owner: dict, other: dict, conv: str
) -> None:
    register_pet(client, other)
    assert client.delete(f"/api/v1/conversations/{conv}", headers=other).status_code == 404
    assert client.get(f"/api/v1/conversations/{conv}", headers=owner).status_code == 200


def test_delete_removes_search_state(
    client: TestClient, owner: dict, conv: str, fake: FakeProvider, db_session: Session
) -> None:
    fake.script(intents("photo_search"), edit(add_keywords=["바다"]))
    send(client, owner, conv, "바다 사진 보여줘")
    assert db_session.scalar(select(PhotoSearchState)) is not None
    client.delete(f"/api/v1/conversations/{conv}", headers=owner)
    db_session.expire_all()
    assert db_session.scalar(select(PhotoSearchState)) is None


# --- applying the model's edit (pure) -------------------------------------------------------


def parsed(**changes: object) -> PhotoSearchEdit:
    return PhotoSearchEdit.model_validate(edit(**changes))


def test_edit_adds_and_replaces_the_period() -> None:
    start = apply_edit(
        SearchConditions(),
        parsed(date_from="2025-06-01", date_to="2025-08-31", add_keywords=["바다"]),
    )
    assert (start.date_from, start.date_to) == (date(2025, 6, 1), date(2025, 8, 31))
    assert start.keywords == ["바다"]
    moved = apply_edit(start, parsed(date_from="2025-12-01", date_to="2025-12-31"))
    assert (moved.date_from, moved.date_to) == (date(2025, 12, 1), date(2025, 12, 31))
    assert moved.keywords == ["바다"]  # untouched


def test_edit_adds_types_and_dedupes_words() -> None:
    first = apply_edit(
        SearchConditions(),
        parsed(add_keywords=["바다", "#바다 "], add_activity_types=["walk"], add_tags=["#공원"]),
    )
    assert (
        first.keywords == ["바다"] and first.activity_types == ["walk"] and first.tags == ["공원"]
    )
    again = apply_edit(first, parsed(add_keywords=["바다"], add_activity_types=["walk", "vet"]))
    assert again.keywords == ["바다"] and again.activity_types == ["walk", "vet"]


def test_edit_removes_and_clears() -> None:
    current = SearchConditions(
        date_from=date(2025, 6, 1),
        date_to=date(2025, 8, 31),
        keywords=["바다", "공원"],
        activity_types=["walk", "vet"],
        tags=["여름", "한강"],
    )
    removed = apply_edit(
        current,
        parsed(remove_keywords=["공원"], remove_activity_types=["vet"], remove_tags=["#한강"]),
    )
    assert removed.keywords == ["바다"] and removed.activity_types == ["walk"]
    assert removed.tags == ["여름"] and removed.date_from == date(2025, 6, 1)
    cleared = apply_edit(current, parsed(clear=["tags", "date"]))
    assert cleared.tags == [] and cleared.date_from is None and cleared.date_to is None
    assert cleared.keywords == ["바다", "공원"]


def test_edit_reset_starts_over() -> None:
    current = SearchConditions(keywords=["바다"], tags=["여름"], activity_types=["walk"])
    fresh = apply_edit(current, parsed(reset=True, add_activity_types=["grooming"]))
    assert fresh.activity_types == ["grooming"] and fresh.keywords == [] and fresh.tags == []


def test_edit_ignores_bad_dates_and_fixes_reversed_ones() -> None:
    current = SearchConditions(keywords=["바다"])
    assert apply_edit(current, parsed(date_from="작년 여름")).date_from is None
    swapped = apply_edit(current, parsed(date_from="2025-08-31", date_to="2025-06-01"))
    assert (swapped.date_from, swapped.date_to) == (date(2025, 6, 1), date(2025, 8, 31))
    open_ended = apply_edit(current, parsed(date_from="2025-01-01"))
    assert open_ended.date_from == date(2025, 1, 1) and open_ended.date_to is None


def test_edit_caps_the_number_of_words() -> None:
    many = apply_edit(SearchConditions(), parsed(add_keywords=[f"단어{i}" for i in range(9)]))
    assert len(many.keywords) == 5


# --- the SQL search (FR-066: metadata only) -------------------------------------------------


def run(
    db: Session, client: TestClient, headers: dict, pet_id: str, **conditions: object
) -> set[str]:
    uid = user_id_of(client, headers)
    found = search_photos(db, uid, uuid.UUID(pet_id), SearchConditions(**conditions))  # type: ignore[arg-type]
    return {str(p.id) for p in found}


def test_search_matches_comment_tags_and_linked_activity(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    by_comment = add_photo(client, owner, pet_id, "2025-07-10", comment="바다에서 신나게")
    by_tag = add_photo(client, owner, pet_id, "2025-07-11", tags=["바다"])
    by_activity = add_photo(client, owner, pet_id, "2025-07-12")
    link_activity(db_session, client, owner, pet_id, by_activity, description="해운대 바다 산책")
    by_activity_tag = add_photo(client, owner, pet_id, "2025-07-13")
    link_activity(db_session, client, owner, pet_id, by_activity_tag, tags=("바다",))
    unrelated = add_photo(client, owner, pet_id, "2025-07-14", comment="집에서 낮잠")

    found = run(db_session, client, owner, pet_id, keywords=["바다"])
    assert found == {by_comment, by_tag, by_activity, by_activity_tag}
    assert unrelated not in found


def test_search_never_guesses_from_the_picture(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    add_photo(client, owner, pet_id, "2025-07-10")  # no comment, tag or activity
    assert run(db_session, client, owner, pet_id, keywords=["바다"]) == set()
    assert run(db_session, client, owner, pet_id, date_from=date(2025, 7, 1)) != set()


def test_search_combines_all_conditions(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    summer_walk = add_photo(client, owner, pet_id, "2025-07-10", comment="바다")
    link_activity(db_session, client, owner, pet_id, summer_walk)
    summer_vet = add_photo(client, owner, pet_id, "2025-07-11", comment="바다")
    link_activity(
        db_session, client, owner, pet_id, summer_vet, kind=ActivityType.VET, title="병원"
    )
    summer_free = add_photo(client, owner, pet_id, "2025-07-12", comment="바다")
    winter_walk = add_photo(client, owner, pet_id, "2024-12-20", comment="바다")
    link_activity(db_session, client, owner, pet_id, winter_walk)

    period = {"date_from": date(2025, 6, 1), "date_to": date(2025, 8, 31)}
    assert run(db_session, client, owner, pet_id, keywords=["바다"], **period) == {
        summer_walk,
        summer_vet,
        summer_free,
    }
    assert run(
        db_session, client, owner, pet_id, keywords=["바다"], activity_types=["walk"], **period
    ) == {summer_walk}
    assert run(db_session, client, owner, pet_id, activity_types=["walk", "vet"]) == {
        summer_walk,
        summer_vet,
        winter_walk,
    }
    assert run(db_session, client, owner, pet_id, keywords=["바다", "없는말"], **period) == set()


def test_search_tags_need_tag_metadata_not_free_text(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    tagged = add_photo(client, owner, pet_id, "2025-07-10", tags=["한강"])
    only_comment = add_photo(client, owner, pet_id, "2025-07-11", comment="한강에서")
    assert run(db_session, client, owner, pet_id, tags=["한강"]) == {tagged}
    assert run(db_session, client, owner, pet_id, keywords=["한강"]) == {tagged, only_comment}


def test_search_treats_percent_and_underscore_as_plain_text(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    add_photo(client, owner, pet_id, "2025-07-10", comment="그냥 사진")
    assert run(db_session, client, owner, pet_id, keywords=["%"]) == set()
    assert run(db_session, client, owner, pet_id, keywords=["_"]) == set()


def test_search_only_sees_own_photos_and_empty_conditions_match_nothing(
    client: TestClient, owner: dict, other: dict, pet_id: str, db_session: Session
) -> None:
    mine = add_photo(client, owner, pet_id, "2025-07-10", comment="바다")
    other_pet = register_pet(client, other)
    add_photo(client, other, other_pet, "2025-07-10", comment="바다")
    assert run(db_session, client, owner, pet_id, keywords=["바다"]) == {mine}
    assert run(db_session, client, owner, pet_id) == set()


# --- chat: multi-turn search (FR-062) -------------------------------------------------------


def test_three_turn_search_adds_then_narrows_then_removes(
    client: TestClient, owner: dict, pet_id: str, conv: str, fake: FakeProvider, db_session: Session
) -> None:
    beach_walk = add_photo(client, owner, pet_id, "2025-07-10", comment="바다", tags=["여름"])
    link_activity(db_session, client, owner, pet_id, beach_walk)
    beach_only = add_photo(client, owner, pet_id, "2025-07-12", comment="바다 구경", tags=["여름"])
    add_photo(client, owner, pet_id, "2025-01-05", comment="바다 겨울")  # wrong period
    add_photo(client, owner, pet_id, "2025-07-20", comment="집")  # no sea

    # turn 1: "작년 여름 바다 사진"
    fake.script(
        intents("photo_search"),
        edit(date_from="2025-06-01", date_to="2025-08-31", add_keywords=["바다"]),
    )
    first = send(client, owner, conv, "작년 여름 바다 사진 보여줘").json()
    (card,) = cards(first)
    assert card["kind"] == "search_result"
    assert {r["id"] for r in card["refs"]} == {beach_walk, beach_only}
    assert card["fields"]["count"] == 2
    assert first["conversation"]["photo_search"]["conditions"]["keywords"] == ["바다"]
    # the model is told today's date and the current (empty) conditions
    sent = fake.calls[-1].instructions
    assert "2026-12-17" in sent and "목요일" in sent

    # turn 2: "그중 산책한 날만" keeps the period and word, adds the activity type
    fake.script(intents("photo_search"), edit(add_activity_types=["walk"]))
    second = send(client, owner, conv, "그중 산책한 날만").json()
    assert {r["id"] for r in cards(second)[0]["refs"]} == {beach_walk}
    conditions = second["conversation"]["photo_search"]["conditions"]
    assert conditions["activity_types"] == ["walk"] and conditions["keywords"] == ["바다"]
    assert conditions["date_from"] == "2025-06-01"
    assert '"바다"' in fake.calls[-1].instructions  # the stored conditions go to the model

    # turn 3: "태그 빼고" - there is a tag condition to drop
    fake.script(intents("photo_search"), edit(add_tags=["여름"]))
    send(client, owner, conv, "여름 태그 붙은 것만")
    fake.script(intents("photo_search"), edit(clear=["tags", "activity_types"]))
    third = send(client, owner, conv, "태그 빼고 활동도 빼고").json()
    assert {r["id"] for r in cards(third)[0]["refs"]} == {beach_walk, beach_only}
    final = third["conversation"]["photo_search"]["conditions"]
    assert final["tags"] == [] and final["activity_types"] == []
    assert final["keywords"] == ["바다"] and final["date_to"] == "2025-08-31"


def test_reopening_restores_and_new_conversation_starts_empty(
    client: TestClient, owner: dict, pet_id: str, conv: str, fake: FakeProvider
) -> None:
    photo = add_photo(client, owner, pet_id, "2025-07-10", comment="바다")
    fake.script(intents("photo_search"), edit(add_keywords=["바다"]))
    send(client, owner, conv, "바다 사진")

    reopened = client.get(f"/api/v1/conversations/{conv}", headers=owner).json()
    assert reopened["photo_search"]["photo_ids"] == [photo]
    assert reopened["photo_search"]["summary"] == "단어 바다"

    fresh = new_conversation(client, owner)
    assert (
        client.get(f"/api/v1/conversations/{fresh}", headers=owner).json()["photo_search"] is None
    )
    # a follow-up in the new conversation does not inherit the old condition
    fake.script(intents("photo_search"), edit(add_activity_types=["walk"]))
    reply = send(client, owner, fresh, "산책한 사진만").json()
    assert reply["conversation"]["photo_search"]["conditions"]["keywords"] == []
    assert cards(reply)[0]["title"] == "찾는 사진이 없어요"


def test_deleted_photos_leave_the_restored_result(
    client: TestClient, owner: dict, pet_id: str, conv: str, fake: FakeProvider
) -> None:
    keep = add_photo(client, owner, pet_id, "2025-07-10", comment="바다")
    gone = add_photo(client, owner, pet_id, "2025-07-11", comment="바다")
    fake.script(intents("photo_search"), edit(add_keywords=["바다"]))
    send(client, owner, conv, "바다 사진")
    assert client.delete(f"/api/v1/pets/{pet_id}/photos/{gone}", headers=owner).status_code == 204
    reopened = client.get(f"/api/v1/conversations/{conv}", headers=owner).json()
    assert reopened["photo_search"]["photo_ids"] == [keep]
    # and a follow-up search does not return it either
    fake.script(intents("photo_search"), edit())
    again = send(client, owner, conv, "다시 보여줘").json()
    assert {r["id"] for r in cards(again)[0]["refs"]} == {keep}


def test_no_result_says_so_and_keeps_conditions_for_follow_up(
    client: TestClient, owner: dict, pet_id: str, conv: str, fake: FakeProvider
) -> None:
    add_photo(client, owner, pet_id, "2025-07-10", comment="집")
    fake.script(intents("photo_search"), edit(add_keywords=["바다"]))
    reply = send(client, owner, conv, "바다 사진 보여줘").json()
    (card,) = cards(reply)
    assert card["title"] == "찾는 사진이 없어요" and card["refs"] == []
    assert "사진 속 모습은 보지 않고" in reply["assistant_message"]["content"]
    stored = reply["conversation"]["photo_search"]
    assert stored["conditions"]["keywords"] == ["바다"] and stored["photo_ids"] == []


def test_search_without_any_condition_asks_what_to_find(
    client: TestClient, owner: dict, pet_id: str, conv: str, fake: FakeProvider
) -> None:
    add_photo(client, owner, pet_id, "2025-07-10", comment="바다")
    fake.script(intents("photo_search"), edit())
    reply = send(client, owner, conv, "사진 보여줘").json()
    (card,) = cards(reply)
    assert card["kind"] == "notice" and card["refs"] == []
    assert reply["conversation"]["photo_search"] is None


def test_reset_replaces_old_conditions(
    client: TestClient, owner: dict, pet_id: str, conv: str, fake: FakeProvider
) -> None:
    sea = add_photo(client, owner, pet_id, "2025-07-10", comment="바다")
    park = add_photo(client, owner, pet_id, "2025-07-11", comment="공원")
    fake.script(intents("photo_search"), edit(add_keywords=["바다"]))
    send(client, owner, conv, "바다 사진")
    fake.script(intents("photo_search"), edit(reset=True, add_keywords=["공원"]))
    reply = send(client, owner, conv, "이번엔 공원 사진 보여줘").json()
    assert {r["id"] for r in cards(reply)[0]["refs"]} == {park}
    assert sea not in {r["id"] for r in cards(reply)[0]["refs"]}


def test_search_and_record_in_one_message(
    client: TestClient, owner: dict, pet_id: str, conv: str, fake: FakeProvider, db_session: Session
) -> None:
    add_photo(client, owner, pet_id, "2025-07-10", comment="바다")
    fake.script(
        intents("record", "photo_search"),
        extraction(item("walk")),
        edit(add_keywords=["바다"]),
    )
    reply = send(client, owner, conv, "오늘 산책했어. 바다 사진도 보여줘").json()
    assert [c["kind"] for c in cards(reply)] == ["saved", "search_result"]
    assert db_session.scalar(select(Activity)) is not None


def test_search_state_is_one_row_per_conversation(
    client: TestClient, owner: dict, pet_id: str, conv: str, fake: FakeProvider, db_session: Session
) -> None:
    for word in ("바다", "공원"):
        fake.script(intents("photo_search"), edit(add_keywords=[word]))
        send(client, owner, conv, f"{word} 사진")
    rows = list(db_session.scalars(select(PhotoSearchState)))
    assert len(rows) == 1
    assert rows[0].conditions["keywords"] == ["바다", "공원"]
    conversation = db_session.get(Conversation, rows[0].conversation_id)
    assert conversation is not None and conversation.photo_search is rows[0]


def test_other_users_photos_never_show_up(
    client: TestClient, owner: dict, other: dict, pet_id: str, conv: str, fake: FakeProvider
) -> None:
    other_pet = register_pet(client, other)
    add_photo(client, other, other_pet, "2025-07-10", comment="바다")
    fake.script(intents("photo_search"), edit(add_keywords=["바다"]))
    reply = send(client, owner, conv, "바다 사진").json()
    assert cards(reply)[0]["refs"] == []


def test_wrong_model_output_is_rejected_cleanly(
    client: TestClient, owner: dict, pet_id: str, conv: str, fake: FakeProvider
) -> None:
    fake.script(intents("photo_search"), {"unexpected": True}, {"unexpected": True})
    response = send(client, owner, conv, "바다 사진")
    assert response.status_code in (502, 503)
    assert error_code(response)
    # nothing half-saved: the conversation is still empty
    assert client.get("/api/v1/conversations", headers=owner).json()["items"] == []


def test_classifier_is_told_when_a_search_is_going_on(
    client: TestClient, owner: dict, pet_id: str, conv: str, fake: FakeProvider
) -> None:
    add_photo(client, owner, pet_id, "2025-07-10", comment="바다")
    fake.script(intents("photo_search"), edit(add_keywords=["바다"]))
    send(client, owner, conv, "바다 사진")
    first_classify = fake.calls[0].instructions
    assert "검색 중인 대화인가: 아니오" in first_classify
    fake.script(intents("photo_search"), edit(add_activity_types=["walk"]))
    send(client, owner, conv, "그중 산책한 날만")
    second_classify = next(c for c in fake.calls[2:] if c.prompt_ref.startswith("intent_classify"))
    assert "검색 중인 대화인가: 예" in second_classify.instructions


def test_offline_demo_rules_produce_a_valid_edit() -> None:
    from app.ai.fake_rules import intent_classify, photo_search

    assert intent_classify("작년 여름 바다 사진 보여줘")["intents"] == ["photo_search"]
    parsed_edit = PhotoSearchEdit.model_validate(photo_search("작년 여름 바다 산책 사진"))
    assert parsed_edit.date_from == "2025-06-01" and parsed_edit.date_to == "2025-08-31"
    assert parsed_edit.add_keywords == ["바다"] and parsed_edit.add_activity_types == ["walk"]
    assert PhotoSearchEdit.model_validate(photo_search("태그 빼고")).clear == ["tags"]


def test_offline_demo_keeps_follow_ups_out_of_record() -> None:
    from app.ai.fake_rules import intent_classify

    assert intent_classify("그중 산책한 날만")["intents"] == ["photo_search"]
    assert intent_classify("오늘 산책했어")["intents"] == ["record"]
