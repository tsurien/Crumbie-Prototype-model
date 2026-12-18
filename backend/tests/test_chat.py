"""Chatbot: intent routing, record auto-save, clarification, idempotency (step 6)."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.activities.models import Activity
from app.care.models import HealthNote, HealthProfile
from app.ai.budget import CircuitBreaker, InMemoryUsageStore
from app.ai.errors import TransientProviderError
from app.ai.llm import LLMClient, get_llm
from app.ai.providers import FakeProvider
from app.chat.models import Conversation, Message
from app.chat.schemas import MessageCreate
from app.core.config import Settings
from app.core.idempotency import IdempotencyKey, request_hash
from app.core.timeutil import get_now, get_today
from tests.auth_helpers import bearer, error_code, signup
from tests.chat_helpers import (
    NOW,
    TODAY,
    act,
    cards,
    extraction,
    intents,
    item,
    new_conversation,
    rag,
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
def pet_id(client: TestClient, owner: dict) -> str:
    return register_pet(client, owner)


@pytest.fixture
def conv(client: TestClient, owner: dict, pet_id: str) -> str:
    return new_conversation(client, owner)


def count(db: Session, model: type) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


# --- conversations ------------------------------------------------------------------------


def test_conversation_needs_a_pet(client: TestClient, owner: dict) -> None:
    response = client.post("/api/v1/conversations", headers=owner)
    assert response.status_code == 409
    assert error_code(response) == "pet_required"


def test_new_conversation_has_welcome(client: TestClient, owner: dict, pet_id: str) -> None:
    response = client.post("/api/v1/conversations", headers=owner)
    body = response.json()
    assert body["state"] == "idle"
    assert body["pet_id"] == pet_id
    assert body["pending_question"] is None
    assert body["welcome"]["examples"]


# --- record auto-save ---------------------------------------------------------------------


def test_clear_record_is_saved_with_kst_yesterday(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider
) -> None:
    fake.script(
        intents("record"),
        extraction(
            item(
                "walk",
                title="공원 산책",
                description="공원에서 30분 산책",
                date_expression="어제",
                time_expression="저녁",
                tags=["공원", "#공원"],
            )
        ),
    )
    response = send(client, owner, conv, "어제 저녁에 초코랑 공원에서 30분 산책했어")
    assert response.status_code == 200, response.text
    reply = response.json()
    assert reply["conversation"]["state"] == "idle"
    assert reply["conversation"]["title"] == "어제 저녁에 초코랑 공원에서 30분 산책했어"
    assert reply["user_message"]["intent"] == "record"
    (card,) = cards(reply)
    assert card["kind"] == "saved"
    assert card["fields"] == {
        "type": "walk",
        "title": "공원 산책",
        "occurred_on": "2026-12-16",
        "date_source": "user",
        "time_of_day": "evening",
        "tags": ["공원"],
    }
    assert {a["kind"] for a in card["actions"]} == {"open", "edit", "delete"}
    ref = card["refs"][0]
    assert ref["type"] == "activity"
    assert "12월 16일 저녁 산책 기록을 저장했어요." in reply["assistant_message"]["content"]

    activity = client.get(f"/api/v1/pets/{pet_id}/activities/{ref['id']}", headers=owner).json()
    assert activity["occurred_on"] == "2026-12-16"
    assert activity["time_of_day"] == "evening"
    assert activity["date_source"] == "user"
    assert activity["input_source"] == "text"
    assert activity["source_message_id"] == reply["user_message"]["id"]
    assert activity["posted_at"].startswith("2026-12-17T01:30")


def test_prompts_get_pet_name_and_masked_text(
    client: TestClient, owner: dict, conv: str, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction(item("walk")))
    send(client, owner, conv, "산책했어 내 번호 010-1234-5678")
    classify, extract = fake.calls
    assert classify.prompt_ref == "intent_classify@v2"
    assert extract.prompt_ref == "record_extract@v1"
    assert '"초코"' in extract.instructions
    for call in fake.calls:
        assert "010-1234-5678" not in call.input_text
        assert "<user_input>" in call.input_text


def test_no_date_uses_posting_date_and_no_time_of_day(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction(item("grooming", title="미용")))
    reply = send(client, owner, conv, "미용했어").json()
    fields = cards(reply)[0]["fields"]
    assert fields["occurred_on"] == "2026-12-17"
    assert fields["date_source"] == "posting_default"
    assert fields["time_of_day"] is None
    assert "날짜를 말하지 않아" in reply["assistant_message"]["content"]


def test_yesterday_is_resolved_in_seoul_after_utc_midnight(
    app: FastAPI, client: TestClient, owner: dict, conv: str, fake: FakeProvider
) -> None:
    # 2026-12-17 15:30 UTC = 2026-12-18 00:30 KST
    app.dependency_overrides[get_now] = lambda: datetime(2026, 12, 17, 15, 30, tzinfo=UTC)
    fake.script(intents("record"), extraction(item("walk", date_expression="어제")))
    fields = cards(send(client, owner, conv, "어제 산책했어").json())[0]["fields"]
    assert fields["occurred_on"] == "2026-12-17"


def test_clock_time_sets_occurred_at(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction(item("walk", clock_time="15:00")))
    ref = cards(send(client, owner, conv, "오후 3시에 산책").json())[0]["refs"][0]
    activity = client.get(f"/api/v1/pets/{pet_id}/activities/{ref['id']}", headers=owner).json()
    assert activity["time_of_day"] == "afternoon"
    assert activity["occurred_at"] == "2026-12-17T06:00:00Z"


def test_two_activities_in_one_message(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(
        intents("record"),
        extraction(
            item("vet", title="병원", time_expression="오전"),
            item("grooming", title="미용", time_expression="오후"),
        ),
    )
    reply = send(client, owner, conv, "오전에 병원 다녀오고 오후에 미용했어").json()
    assert [c["fields"]["type"] for c in cards(reply)] == ["vet", "grooming"]
    rows = db_session.scalars(select(Activity).order_by(Activity.item_index)).all()
    assert [(a.type, a.item_index) for a in rows] == [("vet", 0), ("grooming", 1)]


def test_neutering_statement_updates_profile_instead_of_becoming_a_health_note(
    client: TestClient, owner: dict, conv: str, pet_id: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(extraction())
    reply = send(client, owner, conv, "모카 중성화했어").json()
    assert cards(reply)[0]["title"] == "건강 프로필을 업데이트했어요"
    profile = client.get(f"/api/v1/pets/{pet_id}/health-profile", headers=owner).json()
    assert profile["neutered"] == "yes"
    assert count(db_session, HealthNote) == 0


def test_clear_negative_neutering_statement_updates_profile(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider
) -> None:
    fake.script(extraction())
    send(client, owner, conv, "중성화는 아직 안 했어")
    profile = client.get(f"/api/v1/pets/{pet_id}/health-profile", headers=owner).json()
    assert profile["neutered"] == "no"


def test_uncertain_neutering_question_does_not_change_profile(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider
) -> None:
    fake.script(intents("other"))
    send(client, owner, conv, "중성화했는지 모르겠어")
    profile = client.get(f"/api/v1/pets/{pet_id}/health-profile", headers=owner).json()
    assert profile["neutered"] is None


def test_health_statement_is_saved_as_health_note(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    note = {"kind": "symptom", "text": "기침", "date_expression": "어제"}
    fake.script(intents("record"), extraction(health=True), {"weights": [], "notes": [note]})
    reply = send(client, owner, conv, "어제부터 기침해").json()
    assert [c["kind"] for c in cards(reply)] == ["saved"]
    assert cards(reply)[0]["refs"][0]["type"] == "health_note"
    assert count(db_session, Activity) == 0


def test_health_extraction_failure_does_not_break_the_reply(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction(item("vet", title="병원"), health=True), *["x"] * 5)
    reply = send(client, owner, conv, "기침해서 병원 다녀왔어").json()
    assert [c["kind"] for c in cards(reply)] == ["saved", "failed"]
    assert count(db_session, Activity) == 1


def test_vet_visit_and_cough_saves_visit_and_notices_health(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    note = {"kind": "symptom", "text": "기침", "date_expression": None}
    fake.script(
        intents("record"),
        extraction(item("vet", title="병원"), health=True),
        {"weights": [], "notes": [note]},
    )
    reply = send(client, owner, conv, "기침해서 병원 다녀왔어").json()
    assert [c["kind"] for c in cards(reply)] == ["saved", "saved"]
    assert count(db_session, Activity) == 1


def test_nothing_to_record(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction())
    reply = send(client, owner, conv, "초코 최고").json()
    assert cards(reply)[0]["kind"] == "failed"
    assert count(db_session, Activity) == 0


# --- other intents ------------------------------------------------------------------------


def test_diary_chat_creates_job_and_links_draft(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    from app.diaries.models import Diary

    fake.script(intents("diary"))
    response = send(client, owner, conv, "오늘 다이어리 만들어줘")
    assert response.status_code == 200, response.text
    (card,) = cards(response.json())
    assert card["kind"] == "draft"
    assert card["refs"][0]["type"] == "diary"
    diary = db_session.get(Diary, uuid.UUID(card["refs"][0]["id"]))
    assert diary is not None and diary.status == "generating"
    assert diary.period_start == TODAY and diary.period_end == TODAY
    assert count(db_session, Activity) == 0


def test_offline_diary_request_does_not_create_an_activity(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    from app.ai.fake_rules import handle
    from app.diaries.models import Diary

    fake.handler = handle
    response = send(client, owner, conv, "지난주 산책 일지 만들어줘")
    assert response.status_code == 200, response.text
    assert response.json()["user_message"]["intent"] == "diary"
    assert cards(response.json())[0]["kind"] == "draft"
    assert count(db_session, Activity) == 0
    assert count(db_session, Diary) == 1


def test_diary_chat_requires_a_period(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    from app.diaries.models import Diary

    fake.script(intents("diary"))
    response = send(client, owner, conv, "다이어리 만들어줘")
    assert response.status_code == 200
    assert cards(response.json())[0]["kind"] == "notice"
    assert count(db_session, Diary) == 0


def test_out_of_scope_shows_examples(
    client: TestClient, owner: dict, conv: str, fake: FakeProvider
) -> None:
    fake.script(intents("other"))
    reply = send(client, owner, conv, "약 몇 mg 먹이면 돼?").json()
    (card,) = cards(reply)
    assert card["fields"]["examples"]
    assert "진단·처방" in card["body"]
    assert reply["assistant_message"]["content"] == ""


def test_record_and_question_in_one_message(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(intents("record", "food_question"), extraction(item("walk")), rag("포도", "asking"))
    reply = send(client, owner, conv, "산책했는데 포도 먹어도 돼?").json()
    assert [c["kind"] for c in cards(reply)] == ["saved", "answer"]
    assert reply["user_message"]["intent"] == "record,food_question"
    assert count(db_session, Activity) == 1


# --- clarification ------------------------------------------------------------------------


def test_unclear_type_is_asked_then_saved_by_button(
    client: TestClient, owner: dict, conv: str, pet_id: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(
        intents("record"), extraction(item("unclear", title="외출", date_expression="어제"))
    )
    reply = send(client, owner, conv, "어제 다녀왔어").json()
    assert reply["conversation"]["state"] == "awaiting_clarification"
    (question,) = cards(reply)
    assert question["kind"] == "question"
    assert reply["assistant_message"]["content"] == ""
    assert question["fields"]["asking"] == "type"
    assert {a["id"] for a in question["actions"]} == {
        "type:walk",
        "type:vet",
        "type:grooming",
        "type:other",
        "cancel",
    }
    assert count(db_session, Activity) == 0
    restored = client.get(f"/api/v1/conversations/{conv}", headers=owner).json()
    assert restored["pending_question"]["fields"]["asking"] == "type"

    calls = len(fake.calls)
    answer = act(client, owner, conv, "type:vet").json()
    assert len(fake.calls) == calls  # answering needs no AI call
    assert answer["user_message"]["content"] == "병원"
    assert answer["conversation"]["state"] == "idle"
    (saved,) = cards(answer)
    assert saved["fields"]["type"] == "vet"
    assert saved["fields"]["occurred_on"] == "2026-12-16"
    activity = db_session.scalar(select(Activity))
    assert activity is not None
    assert activity.source_message_id == uuid.UUID(reply["user_message"]["id"])
    assert activity.raw_text == "어제 다녀왔어"


def test_unclear_type_answered_with_text(
    client: TestClient, owner: dict, conv: str, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction(item("unclear")))
    send(client, owner, conv, "다녀왔어")
    answer = send(client, owner, conv, "미용실이었어").json()
    assert answer["user_message"]["intent"] == "clarification"
    assert cards(answer)[0]["fields"]["type"] == "grooming"
    assert len(fake.calls) == 2


def test_vague_date_is_asked_then_answered_with_text(
    client: TestClient, owner: dict, conv: str, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction(item("walk", date_expression="며칠 전")))
    question = cards(send(client, owner, conv, "며칠 전에 산책했어").json())[0]
    assert question["fields"]["asking"] == "date"
    assert "며칠 전" in question["body"]
    saved = cards(send(client, owner, conv, "12월 14일").json())[0]
    assert saved["fields"]["occurred_on"] == "2026-12-14"
    assert saved["fields"]["date_source"] == "user"


def test_future_date_is_asked_and_gives_up_after_two_bad_answers(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction(item("walk", date_expression="12월 20일")))
    question = cards(send(client, owner, conv, "12월 20일에 산책했어").json())[0]
    assert "아직 오지 않은 날" in question["body"]
    retry = send(client, owner, conv, "음 글쎄").json()
    assert retry["conversation"]["state"] == "awaiting_clarification"
    assert "이해하지 못했어요" in cards(retry)[0]["body"]
    final = send(client, owner, conv, "몰라").json()
    assert final["conversation"]["state"] == "idle"
    assert cards(final)[0]["kind"] == "failed"
    assert count(db_session, Activity) == 0


def test_future_answer_is_asked_again(
    client: TestClient, owner: dict, conv: str, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction(item("walk", date_expression="며칠 전")))
    send(client, owner, conv, "며칠 전에 산책")
    again = send(client, owner, conv, "내일").json()
    assert again["conversation"]["state"] == "awaiting_clarification"
    assert "아직 오지 않은 날" in cards(again)[0]["body"]


def test_cancel_drops_only_the_asked_item(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(
        intents("record"),
        extraction(item("unclear"), item("walk", date_expression="며칠 전")),
    )
    first = send(client, owner, conv, "다녀왔고 며칠 전엔 산책").json()
    assert cards(first)[0]["fields"]["asking"] == "type"
    second = act(client, owner, conv, "cancel").json()
    assert [c["kind"] for c in cards(second)] == ["notice", "question"]
    assert cards(second)[1]["fields"]["asking"] == "date"
    third = act(client, owner, conv, "date:yesterday").json()
    assert cards(third)[0]["fields"]["occurred_on"] == "2026-12-16"
    assert third["conversation"]["state"] == "idle"
    assert count(db_session, Activity) == 1


def test_ready_items_are_saved_before_asking(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction(item("walk"), item("unclear")))
    reply = send(client, owner, conv, "산책하고 다녀왔어").json()
    assert [c["kind"] for c in cards(reply)] == ["saved", "question"]
    assert count(db_session, Activity) == 1


def test_action_without_question(client: TestClient, owner: dict, conv: str) -> None:
    response = act(client, owner, conv, "type:walk")
    assert response.status_code == 409
    assert error_code(response) == "no_pending_question"


def test_unknown_action(client: TestClient, owner: dict, conv: str, fake: FakeProvider) -> None:
    fake.script(intents("record"), extraction(item("unclear")))
    send(client, owner, conv, "다녀왔어")
    response = act(client, owner, conv, "date:today")  # a type question is pending
    assert response.status_code == 400
    assert error_code(response) == "unknown_action"


# --- idempotency and failures ---------------------------------------------------------------


def test_same_key_twice_saves_once(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction(item("walk")))
    key = str(uuid.uuid4())
    first = send(client, owner, conv, "산책했어", key=key)
    second = send(client, owner, conv, "산책했어", key=key)
    assert first.status_code == second.status_code == 200
    assert second.headers.get("Idempotent-Replayed") == "true"
    assert first.json() == second.json()
    assert count(db_session, Activity) == 1
    assert count(db_session, Message) == 2
    assert len(fake.calls) == 2


def test_same_key_with_other_content_is_rejected(
    client: TestClient, owner: dict, conv: str, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction(item("walk")))
    key = str(uuid.uuid4())
    send(client, owner, conv, "산책했어", key=key)
    response = send(client, owner, conv, "미용했어", key=key)
    assert response.status_code == 409
    assert error_code(response) == "idempotency_key_reused"


def test_same_text_with_new_key_is_a_new_record(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(
        intents("record"), extraction(item("walk")), intents("record"), extraction(item("walk"))
    )
    send(client, owner, conv, "산책했어")
    send(client, owner, conv, "산책했어")
    assert count(db_session, Activity) == 2


@pytest.mark.parametrize("key", [None, "short", "has space key"])
def test_key_is_required_and_checked(
    client: TestClient, owner: dict, conv: str, key: str | None
) -> None:
    headers = dict(owner)
    if key is not None:
        headers["Idempotency-Key"] = key
    response = client.post(
        f"/api/v1/conversations/{conv}/messages", headers=headers, json={"content": "산책"}
    )
    assert response.status_code == 400
    assert error_code(response) in {"idempotency_key_required", "idempotency_key_invalid"}


def test_llm_outage_saves_nothing_and_same_key_can_retry(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(*[TransientProviderError("timeout")] * 3)
    key = str(uuid.uuid4())
    failed = send(client, owner, conv, "산책했어", key=key)
    assert failed.status_code == 503
    assert error_code(failed) == "ai_unavailable"
    assert count(db_session, Message) == 0
    assert count(db_session, Activity) == 0
    assert count(db_session, IdempotencyKey) == 0

    fake.script(intents("record"), extraction(item("walk")))
    retried = send(client, owner, conv, "산책했어", key=key)
    assert retried.status_code == 200
    assert count(db_session, Activity) == 1


def test_broken_extraction_output_saves_nothing(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(intents("record"), "not json", "{}", '{"items": "x"}')
    response = send(client, owner, conv, "산책했어")
    assert response.status_code == 502
    assert error_code(response) == "ai_output_invalid"
    assert count(db_session, Message) == 0


def test_action_replay_returns_first_reply(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction(item("unclear")))
    send(client, owner, conv, "다녀왔어")
    key = str(uuid.uuid4())
    first = act(client, owner, conv, "type:walk", key=key)
    second = act(client, owner, conv, "type:walk", key=key)
    assert second.status_code == 200
    assert second.headers.get("Idempotent-Replayed") == "true"
    assert first.json() == second.json()
    assert count(db_session, Activity) == 1


def test_stale_in_progress_key_can_be_reused(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    user_id = db_session.scalar(select(Conversation.user_id))
    db_session.add(
        IdempotencyKey(
            user_id=user_id,
            key="stuck-request-key",
            request_hash="x",
            expires_at=NOW + timedelta(hours=1),
            created_at=NOW - timedelta(minutes=10),
        )
    )
    db_session.flush()
    fake.script(intents("record"), extraction(item("walk")))
    assert send(client, owner, conv, "산책", key="stuck-request-key").status_code == 200


def test_in_progress_key_is_rejected(
    client: TestClient, owner: dict, conv: str, db_session: Session
) -> None:
    user_id = db_session.scalar(select(Conversation.user_id))
    db_session.add(
        IdempotencyKey(
            user_id=user_id,
            key="running-request",
            request_hash=request_hash(
                "message", conv, MessageCreate(content="산책").model_dump(mode="json")
            ),
            expires_at=NOW + timedelta(hours=1),
            created_at=NOW,
        )
    )
    db_session.flush()
    response = send(client, owner, conv, "산책", key="running-request")
    assert response.status_code == 409
    assert error_code(response) == "request_in_progress"


def test_unknown_document_attachment_is_404(client: TestClient, owner: dict, conv: str) -> None:
    document = send(client, owner, conv, "진단서", temp_document_id=str(uuid.uuid4()))
    assert document.status_code == 404


# --- ownership and history ------------------------------------------------------------------


def test_other_users_conversation_is_404(
    client: TestClient, owner: dict, conv: str, fake: FakeProvider
) -> None:
    other = bearer(signup(client, email="other@example.com")["access_token"])
    register_pet(client, other)
    assert client.get(f"/api/v1/conversations/{conv}", headers=other).status_code == 404
    assert client.get(f"/api/v1/conversations/{conv}/messages", headers=other).status_code == 404
    assert send(client, other, conv, "산책했어").status_code == 404
    assert act(client, other, conv, "cancel").status_code == 404
    assert fake.calls == []


def test_requires_login(client: TestClient, conv: str) -> None:
    client.cookies.clear()  # signup set auth cookies
    assert client.post("/api/v1/conversations").status_code == 401
    assert send(client, {}, conv, "산책").status_code == 401


def test_messages_newest_first_with_cursor(
    client: TestClient, owner: dict, conv: str, fake: FakeProvider
) -> None:
    for _ in range(3):
        fake.script(intents("other"))
        send(client, owner, conv, "안녕")
    page = client.get(f"/api/v1/conversations/{conv}/messages?limit=4", headers=owner).json()
    assert len(page["items"]) == 4
    assert page["items"][0]["role"] == "assistant"
    ids = [m["id"] for m in page["items"]]
    assert ids == sorted(ids, reverse=True)
    rest = client.get(
        f"/api/v1/conversations/{conv}/messages?limit=4&cursor={page['next_cursor']}",
        headers=owner,
    ).json()
    assert len(rest["items"]) == 2
    assert rest["next_cursor"] is None
    bad = client.get(f"/api/v1/conversations/{conv}/messages?cursor=@@", headers=owner)
    assert bad.status_code == 400


def test_deleting_conversation_keeps_activities(
    client: TestClient, owner: dict, conv: str, db_session: Session, fake: FakeProvider
) -> None:
    fake.script(intents("record"), extraction(item("walk")))
    send(client, owner, conv, "산책했어")
    db_session.execute(delete(Conversation))
    db_session.flush()
    db_session.expire_all()
    activity = db_session.scalar(select(Activity))
    assert activity is not None
    assert activity.source_message_id is None
    assert count(db_session, Message) == 0


# --- photos in chat (step 7, FR-016, FR-065) ------------------------------------------------


def test_photos_only_go_to_the_album_without_activity(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    photo = upload_one(client, owner, pet_id)
    response = send(client, owner, conv, "", photo_ids=[photo["id"]])
    assert response.status_code == 200, response.text
    reply = response.json()
    assert reply["user_message"]["photo_ids"] == [photo["id"]]
    assert reply["user_message"]["intent"] == "photo"
    card = cards(reply)[0]
    assert card["kind"] == "saved"
    assert [r["type"] for r in card["refs"]] == ["photo"]
    assert count(db_session, Activity) == 0
    assert fake.calls == []  # nothing to classify: no AI call, no cost
    assert reply["conversation"]["title"] == "사진"
    shown = client.get(f"/api/v1/pets/{pet_id}/photos/{photo['id']}", headers=owner).json()
    assert shown["activity_id"] is None and shown["comment"] == ""


def test_record_with_photo_links_photo_to_the_new_activity(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    photo = upload_one(client, owner, pet_id)
    fake.script(intents("record"))
    fake.script(extraction(item("walk", tags=["한강"], date_expression="어제")))
    text = "어제 한강에서 산책했어"
    response = send(client, owner, conv, text, photo_ids=[photo["id"]])
    reply = response.json()
    card = cards(reply)[0]
    assert card["kind"] == "saved"
    assert {r["type"] for r in card["refs"]} == {"activity", "photo"}
    assert card["fields"]["photo_ids"] == [photo["id"]]
    shown = client.get(f"/api/v1/pets/{pet_id}/photos/{photo['id']}", headers=owner).json()
    activity_id = next(r["id"] for r in card["refs"] if r["type"] == "activity")
    assert shown["activity_id"] == activity_id
    assert shown["activity_date"] == "2026-12-16"  # the activity day, not the upload day
    assert shown["comment"] == text  # the user's own words only
    assert shown["tags"] == ["한강"]
    detail = client.get(f"/api/v1/pets/{pet_id}/activities/{activity_id}", headers=owner).json()
    assert detail["photo_ids"] == [photo["id"]]
    assert count(db_session, Activity) == 1  # the photo did not add an activity


def test_photo_waits_for_the_answer_to_a_question(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider
) -> None:
    photo = upload_one(client, owner, pet_id)
    fake.script(intents("record"))
    fake.script(extraction(item("unclear", title="다녀옴")))
    asked = send(client, owner, conv, "다녀왔어", photo_ids=[photo["id"]]).json()
    assert asked["conversation"]["state"] == "awaiting_clarification"
    still = client.get(f"/api/v1/pets/{pet_id}/photos/{photo['id']}", headers=owner).json()
    assert still["activity_id"] is None
    answered = act(client, owner, conv, "type:vet").json()
    saved = cards(answered)[0]
    assert saved["kind"] == "saved"
    assert photo["id"] in [r["id"] for r in saved["refs"]]
    linked = client.get(f"/api/v1/pets/{pet_id}/photos/{photo['id']}", headers=owner).json()
    assert linked["activity"]["type"] == "vet"


def test_photo_only_message_keeps_the_open_question(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider
) -> None:
    fake.script(intents("record"))
    fake.script(extraction(item("unclear", title="다녀옴")))
    send(client, owner, conv, "다녀왔어")
    photo = upload_one(client, owner, pet_id)
    reply = send(client, owner, conv, "", photo_ids=[photo["id"]]).json()
    assert reply["conversation"]["state"] == "awaiting_clarification"
    assert [c["kind"] for c in cards(reply)] == ["saved", "question"]
    assert act(client, owner, conv, "type:walk").json()["conversation"]["state"] == "idle"


def test_text_without_record_still_comments_photo(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    photo = upload_one(client, owner, pet_id)
    fake.script(intents("other"))
    reply = send(client, owner, conv, "귀엽지", photo_ids=[photo["id"]]).json()
    assert reply["assistant_message"]["content"] == "사진 1장은 사진첩에 저장했어요."
    notice = next(c for c in cards(reply) if c["kind"] == "notice")
    assert "진단·처방" in notice["body"]
    shown = client.get(f"/api/v1/pets/{pet_id}/photos/{photo['id']}", headers=owner).json()
    assert shown["comment"] == "귀엽지" and shown["activity_id"] is None
    assert count(db_session, Activity) == 0


def test_only_my_own_photos_can_be_attached(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider
) -> None:
    client.cookies.clear()
    stranger = bearer(signup(client, email="stranger@example.com")["access_token"])
    stranger_pet = register_pet(client, stranger)
    theirs = upload_one(client, stranger, stranger_pet)
    response = send(client, owner, conv, "산책", photo_ids=[theirs["id"]])
    assert response.status_code == 404
    assert error_code(response) == "photo_not_found"
    missing = send(client, owner, conv, "산책", photo_ids=[str(uuid.uuid4())])
    assert error_code(missing) == "photo_not_found"
    assert fake.calls == []


def test_empty_message_needs_text_or_photo(client: TestClient, owner: dict, conv: str) -> None:
    response = send(client, owner, conv, "")
    assert response.status_code == 422


def test_photo_message_replay_is_idempotent(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    photo = upload_one(client, owner, pet_id)
    key = str(uuid.uuid4())
    first = send(client, owner, conv, "", photo_ids=[photo["id"]], key=key)
    second = send(client, owner, conv, "", photo_ids=[photo["id"]], key=key)
    assert second.headers["idempotent-replayed"] == "true"
    assert second.json() == first.json()
    assert count(db_session, Message) == 2  # one user message, one reply


def test_deleting_photo_keeps_the_message(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider
) -> None:
    photo = upload_one(client, owner, pet_id)
    send(client, owner, conv, "", photo_ids=[photo["id"]])
    client.delete(f"/api/v1/pets/{pet_id}/photos/{photo['id']}", headers=owner)
    history = client.get(f"/api/v1/conversations/{conv}/messages", headers=owner).json()
    user_message = next(m for m in history["items"] if m["role"] == "user")
    assert user_message["photo_ids"] == []  # the message stays, the deleted photo is gone


def test_time_followup_updates_previous_visit_without_creating_new_record(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    from app.schedules.models import Schedule

    fake.script(
        intents("record"), extraction(item("vet", title="병원", description="병원에 다녀왔어"))
    )
    first = send(client, owner, conv, "병원에 다녀왔어").json()
    activity_id = cards(first)[0]["refs"][0]["id"]
    followup = send(client, owner, conv, "11시반에 다녀왔어").json()
    assert followup["conversation"]["state"] == "awaiting_clarification"
    assert cards(followup)[0]["fields"]["asking"] == "activity_time"
    assert count(db_session, Activity) == 1
    assert count(db_session, Schedule) == 0
    restored = client.get(f"/api/v1/conversations/{conv}", headers=owner).json()
    assert restored["pending_question"]["fields"]["asking"] == "activity_time"
    final = send(client, owner, conv, "오전").json()
    assert final["conversation"]["state"] == "idle"
    assert count(db_session, Activity) == 1
    assert count(db_session, Schedule) == 0
    activity = client.get(f"/api/v1/pets/{pet_id}/activities/{activity_id}", headers=owner).json()
    assert activity["occurred_at"] == "2026-12-17T02:30:00Z"
    assert activity["time_of_day"] == "morning"


def test_time_followup_accepts_explicit_period_and_preserves_unrelated_activities(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    fake.script(intents("record"), extraction(item("vet", title="병원", description="병원 방문")))
    first = send(client, owner, conv, "병원에 다녀왔어").json()
    activity_id = cards(first)[0]["refs"][0]["id"]
    answer = send(client, owner, conv, "오전 9시 반에 다녀왔어").json()
    assert answer["conversation"]["state"] == "idle"
    assert count(db_session, Activity) == 1
    activity = client.get(f"/api/v1/pets/{pet_id}/activities/{activity_id}", headers=owner).json()
    assert activity["occurred_at"] == "2026-12-17T00:30:00Z"
    fake.script(intents("record"), extraction(item("walk", title="산책", description="산책")))
    send(client, owner, conv, "오후 3시에 산책했어")
    assert count(db_session, Activity) == 2


def test_time_followup_button_can_cancel_without_changing_record(
    client: TestClient, owner: dict, conv: str, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    fake.script(intents("record"), extraction(item("vet", title="병원", description="병원 방문")))
    first = send(client, owner, conv, "병원에 다녀왔어").json()
    activity_id = cards(first)[0]["refs"][0]["id"]
    send(client, owner, conv, "11시반에 다녀왔어")
    final = act(client, owner, conv, "cancel").json()
    assert final["conversation"]["state"] == "idle"
    assert count(db_session, Activity) == 1
    activity = client.get(f"/api/v1/pets/{pet_id}/activities/{activity_id}", headers=owner).json()
    assert activity["occurred_at"] is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [("중성화함", "yes"), ("중성화했어요", "yes"), ("중성화 안 했어", "no")],
)
def test_neutering_statement_updates_profile_without_saving_health_note(
    client: TestClient,
    owner: dict,
    conv: str,
    pet_id: str,
    db_session: Session,
    text: str,
    expected: str,
) -> None:
    response = send(client, owner, conv, text)
    assert response.status_code == 200, response.text
    reply = response.json()
    assert any(card["title"] == "건강 프로필을 업데이트했어요" for card in cards(reply))
    profile = client.get(f"/api/v1/pets/{pet_id}/health-profile", headers=owner).json()
    assert profile["neutered"] == expected
    assert count(db_session, HealthNote) == 0


def test_uncertain_neutering_statement_does_not_change_profile() -> None:
    from app.care.chat import is_neutering_only_statement, neutering_status

    assert neutering_status("중성화했는지 모르겠어") is None
    assert not is_neutering_only_statement("중성화했어? 확인해줘")
    assert not is_neutering_only_statement("중성화했는데 오늘 병원에 다녀왔어")
