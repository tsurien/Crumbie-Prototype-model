"""Health records, medical documents and health PDF (step 9)."""

import json
import logging
import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.budget import CircuitBreaker, InMemoryUsageStore
from app.ai.llm import LLMClient, get_llm
from app.ai.ocr import FakeOCRProvider, OCRProvider
from app.ai.ocr_providers import get_ocr
from app.ai.providers import FakeProvider
from app.care import documents
from app.care.models import DocStatus, HealthNote, MedicalVisit, TempDocument, WeightMeasurement
from app.core.config import Settings
from app.core.storage import get_storage
from app.core.timeutil import get_now, get_today
from tests.auth_helpers import bearer, error_code, signup
from tests.chat_helpers import (
    NOW,
    TODAY,
    cards,
    extraction,
    intents,
    new_conversation,
    register_pet,
    send,
)
from tests.photo_helpers import make_image

SAMPLE = """크럼비 동물병원
진료일: 2026-12-10
보호자: 홍길동 연락처 010-1234-5678
주소: 서울특별시 양천구 신정로 123
몸무게: 4.2kg
검사 종류: 혈액검사
ALT: 45 U/L
소견: 특이 사항 없음
"""
DRAFT = {
    "visited_on": "2026-12-10",
    "hospital_name": "크럼비 동물병원",
    "kind": "test",
    "summary": "혈액검사 결과 특이 사항 없음",
    "items": [{"name": "ALT", "value": "45 U/L", "note": ""}],
    "weight_kg": 4.2,
}


@pytest.fixture
def fake(app: FastAPI, settings: Settings) -> FakeProvider:
    provider = FakeProvider()
    client = LLMClient(
        provider, settings, InMemoryUsageStore(), CircuitBreaker(100, 60), sleep=lambda _: None
    )
    app.dependency_overrides[get_llm] = lambda: client
    return provider


@pytest.fixture
def ocr(app: FastAPI) -> FakeOCRProvider:
    provider = FakeOCRProvider(text=SAMPLE, confidence=0.95)
    app.dependency_overrides[get_ocr] = lambda: provider
    return provider


@pytest.fixture(autouse=True)
def fixed_now(app: FastAPI) -> Iterator[None]:
    app.dependency_overrides[get_now] = lambda: NOW
    app.dependency_overrides[get_today] = lambda: TODAY
    yield


@pytest.fixture(autouse=True)
def clean_temp() -> Iterator[None]:
    root = Path(os.environ["STORAGE_LOCAL_PATH"]) / "temp"
    for path in root.rglob("*") if root.exists() else []:
        if path.is_file():
            path.unlink()
    yield


def temp_files() -> list[Path]:
    root = Path(os.environ["STORAGE_LOCAL_PATH"]) / "temp"
    return [p for p in root.rglob("*") if p.is_file()] if root.exists() else []


@pytest.fixture
def owner(client: TestClient) -> dict[str, str]:
    return bearer(signup(client)["access_token"])


@pytest.fixture
def other(client: TestClient) -> dict[str, str]:
    return bearer(signup(client, email="other@example.com")["access_token"])


@pytest.fixture
def pet_id(client: TestClient, owner: dict) -> str:
    return register_pet(client, owner)


def base(pet_id: str) -> str:
    return f"/api/v1/pets/{pet_id}"


def upload(client: TestClient, headers: dict, pet_id: str, key: str | None = None, data=None):
    return client.post(
        f"{base(pet_id)}/medical-documents",
        headers={**headers, "Idempotency-Key": key or str(uuid.uuid4())},
        files={"file": ("doc.jpg", data or make_image(), "image/jpeg")},
    )


# --- weights and notes ----------------------------------------------------------------------


def test_weight_crud_and_history(client: TestClient, owner: dict, pet_id: str) -> None:
    for day, kg in (("2026-12-01", "4.0"), ("2026-12-10", "4.2")):
        r = client.post(
            f"{base(pet_id)}/weights", headers=owner, json={"measured_on": day, "weight_kg": kg}
        )
        assert r.status_code == 201, r.text
        assert r.json()["source"] == "manual"
    today_row = client.post(f"{base(pet_id)}/weights", headers=owner, json={"weight_kg": "4.25"})
    assert today_row.json()["measured_on"] == TODAY.isoformat()
    page = client.get(f"{base(pet_id)}/weights?limit=2", headers=owner).json()
    assert [w["weight_kg"] for w in page["items"]] == ["4.25", "4.20"]
    nxt = client.get(f"{base(pet_id)}/weights?limit=2&cursor={page['next_cursor']}", headers=owner)
    assert [w["measured_on"] for w in nxt.json()["items"]] == ["2026-12-01"]
    only = client.get(f"{base(pet_id)}/weights?from=2026-12-05&to=2026-12-12", headers=owner)
    assert len(only.json()["items"]) == 1
    wid = page["items"][0]["id"]
    patched = client.patch(
        f"{base(pet_id)}/weights/{wid}", headers=owner, json={"weight_kg": "4.3"}
    )
    assert patched.json()["weight_kg"] == "4.30"
    assert client.delete(f"{base(pet_id)}/weights/{wid}", headers=owner).status_code == 204


@pytest.mark.parametrize("kg", ["0", "-1", "151", "abc"])
def test_weight_rejects_bad_values(client: TestClient, owner: dict, pet_id: str, kg: str) -> None:
    r = client.post(f"{base(pet_id)}/weights", headers=owner, json={"weight_kg": kg})
    assert r.status_code == 422


def test_weight_future_date_rejected(client: TestClient, owner: dict, pet_id: str) -> None:
    r = client.post(
        f"{base(pet_id)}/weights",
        headers=owner,
        json={"measured_on": "2026-12-18", "weight_kg": "4"},
    )
    assert r.status_code == 422
    assert error_code(r) == "future_date"


def test_notes_crud_and_filter(client: TestClient, owner: dict, pet_id: str) -> None:
    for kind, text in (("symptom", "기침"), ("medication", "영양제")):
        r = client.post(
            f"{base(pet_id)}/health-notes", headers=owner, json={"kind": kind, "text": text}
        )
        assert r.status_code == 201, r.text
    only = client.get(f"{base(pet_id)}/health-notes?kind=medication", headers=owner).json()
    assert [n["text"] for n in only["items"]] == ["영양제"]
    nid = only["items"][0]["id"]
    patched = client.patch(f"{base(pet_id)}/health-notes/{nid}", headers=owner, json={"text": "약"})
    assert patched.json()["text"] == "약"
    assert client.delete(f"{base(pet_id)}/health-notes/{nid}", headers=owner).status_code == 204
    assert len(client.get(f"{base(pet_id)}/health-notes", headers=owner).json()["items"]) == 1


def test_other_users_cannot_see_or_touch(
    client: TestClient, owner: dict, other: dict, pet_id: str
) -> None:
    wid = client.post(f"{base(pet_id)}/weights", headers=owner, json={"weight_kg": "4"}).json()[
        "id"
    ]
    assert client.get(f"{base(pet_id)}/weights", headers=other).status_code == 404
    assert client.delete(f"{base(pet_id)}/weights/{wid}", headers=other).status_code == 404
    assert client.get(f"{base(pet_id)}/medical-visits", headers=other).status_code == 404
    assert client.get(f"{base(pet_id)}/health/export.pdf", headers=other).status_code == 404
    client.cookies.clear()
    assert client.get(f"{base(pet_id)}/weights").status_code == 401


# --- medical documents ----------------------------------------------------------------------


def test_upload_review_approve_saves_visit_and_deletes_original(
    client: TestClient,
    owner: dict,
    pet_id: str,
    fake: FakeProvider,
    ocr: OCRProvider,
    db_session: Session,
) -> None:
    fake.script(DRAFT)
    r = upload(client, owner, pet_id)
    assert r.status_code == 202, r.text
    doc = r.json()
    assert doc["status"] == "review"
    assert doc["masking"]["masked_count"] >= 2
    assert doc["draft"]["hospital_name"] == "크럼비 동물병원"
    assert temp_files() == []  # original is gone once the draft exists
    # Nothing is saved before approval (FR-030).
    assert db_session.scalars(select(MedicalVisit)).first() is None
    assert db_session.scalars(select(WeightMeasurement)).first() is None
    # Only masked text went to the AI.
    sent = fake.calls[0].input_text
    assert "010-1234-5678" not in sent and "신정로 123" not in sent
    approve = client.post(
        f"{base(pet_id)}/medical-documents/{doc['id']}/approve",
        headers={**owner, "Idempotency-Key": "ap-1-key-0001"},
        json={"fields": {**DRAFT, "summary": "수정한 요약"}},
    )
    assert approve.status_code == 200, approve.text
    assert approve.json()["status"] == "approved"
    visit = db_session.scalars(select(MedicalVisit)).one()
    assert visit.summary == "수정한 요약"
    weight = db_session.scalars(select(WeightMeasurement)).one()
    assert (weight.source, weight.medical_visit_id) == ("document", visit.id)
    assert approve.json()["visit_id"] == str(visit.id)
    again = client.post(
        f"{base(pet_id)}/medical-documents/{doc['id']}/approve",
        headers={**owner, "Idempotency-Key": "ap-1-key-0001"},
        json={"fields": {**DRAFT, "summary": "수정한 요약"}},
    )
    assert again.headers["Idempotent-Replayed"] == "true"
    assert len(db_session.scalars(select(MedicalVisit)).all()) == 1
    listed = client.get(f"{base(pet_id)}/medical-visits", headers=owner).json()["items"]
    assert listed[0]["items"][0]["name"] == "ALT"


def test_reject_deletes_everything_and_saves_nothing(
    client: TestClient,
    owner: dict,
    pet_id: str,
    fake: FakeProvider,
    ocr: OCRProvider,
    db_session: Session,
) -> None:
    fake.script(DRAFT)
    doc = upload(client, owner, pet_id).json()
    r = client.post(f"{base(pet_id)}/medical-documents/{doc['id']}/cancel", headers=owner)
    assert r.status_code == 204
    shown = client.get(f"{base(pet_id)}/medical-documents/{doc['id']}", headers=owner).json()
    assert shown["status"] == "rejected" and shown["draft"] is None
    assert db_session.scalars(select(MedicalVisit)).first() is None
    assert temp_files() == []
    approve = client.post(
        f"{base(pet_id)}/medical-documents/{doc['id']}/approve",
        headers={**owner, "Idempotency-Key": "ap-2-key-0001"},
        json={"fields": DRAFT},
    )
    assert approve.status_code == 409


def test_ocr_failure_marks_failed_and_deletes_original(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, app: FastAPI
) -> None:
    class Broken:
        def read(self, image: bytes, mime_type: str):
            raise RuntimeError("boom")

    app.dependency_overrides[get_ocr] = lambda: Broken()
    r = upload(client, owner, pet_id)
    assert r.status_code == 202
    assert (r.json()["status"], r.json()["error_code"]) == ("failed", "ocr_failed")
    assert temp_files() == []
    assert fake.calls == []  # nothing was sent out


def test_extraction_failure_marks_failed(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, ocr: OCRProvider
) -> None:
    fake.script(*(["not json"] * 5))
    r = upload(client, owner, pet_id)
    assert (r.json()["status"], r.json()["error_code"]) == ("failed", "extraction_failed")
    assert temp_files() == []


def test_low_confidence_holds_until_user_agrees(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, app: FastAPI
) -> None:
    app.dependency_overrides[get_ocr] = lambda: FakeOCRProvider(text=SAMPLE, confidence=0.3)
    fake.script(DRAFT)
    doc = upload(client, owner, pet_id).json()
    assert doc["status"] == "needs_confirmation"
    assert doc["masking"]["needs_confirmation"] == ["low_confidence"]
    assert fake.calls == []  # held: nothing left the server (Q-12)
    assert len(temp_files()) == 1
    ok = client.post(
        f"{base(pet_id)}/medical-documents/{doc['id']}/confirm-masking",
        headers=owner,
        json={"proceed": True},
    )
    assert ok.json()["status"] == "review"
    assert len(fake.calls) == 1
    assert temp_files() == []


def test_long_number_left_after_masking_holds_and_decline_cancels(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, app: FastAPI
) -> None:
    text = SAMPLE + "접수번호 1234 5678 9012\n"
    app.dependency_overrides[get_ocr] = lambda: FakeOCRProvider(text=text, confidence=0.95)
    doc = upload(client, owner, pet_id).json()
    assert doc["masking"]["needs_confirmation"] == ["possible_identifier"]
    no = client.post(
        f"{base(pet_id)}/medical-documents/{doc['id']}/confirm-masking",
        headers=owner,
        json={"proceed": False},
    )
    assert no.json()["status"] == "rejected"
    assert fake.calls == [] and temp_files() == []


def test_expired_documents_are_cleaned_up(
    client: TestClient,
    owner: dict,
    pet_id: str,
    fake: FakeProvider,
    app: FastAPI,
    db_session: Session,
) -> None:
    app.dependency_overrides[get_ocr] = lambda: FakeOCRProvider(text=SAMPLE, confidence=0.3)
    doc = upload(client, owner, pet_id).json()
    assert len(temp_files()) == 1
    later = NOW + timedelta(hours=2)
    assert documents.cleanup_expired(db_session, get_storage(), later) == 1
    row = db_session.get(TempDocument, uuid.UUID(doc["id"]))
    assert (row.status, row.storage_key, row.draft) == (DocStatus.EXPIRED, None, None)
    assert temp_files() == []
    # updated_at comes from the database clock, not the overridden request clock.
    purge = max(later, row.updated_at) + documents.PURGE_AFTER + timedelta(seconds=1)
    documents.cleanup_expired(db_session, get_storage(), purge)
    assert db_session.get(TempDocument, uuid.UUID(doc["id"])) is None


def test_duplicate_visit_needs_acknowledgement(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, ocr: OCRProvider
) -> None:
    fake.script(DRAFT, DRAFT)
    first = upload(client, owner, pet_id).json()
    body = {"fields": DRAFT}
    ok = client.post(
        f"{base(pet_id)}/medical-documents/{first['id']}/approve",
        headers={**owner, "Idempotency-Key": "d1-key-0001"},
        json=body,
    )
    assert ok.status_code == 200
    second = upload(client, owner, pet_id).json()
    assert len(second["duplicates"]) == 1
    url = f"{base(pet_id)}/medical-documents/{second['id']}/approve"
    blocked = client.post(url, headers={**owner, "Idempotency-Key": "d2-key-0001"}, json=body)
    assert (blocked.status_code, error_code(blocked)) == (409, "duplicate_visit")
    forced = client.post(
        url,
        headers={**owner, "Idempotency-Key": "d3-key-0001"},
        json={**body, "acknowledge_duplicate": True},
    )
    assert forced.status_code == 200


def test_approve_needs_a_date(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, ocr: OCRProvider
) -> None:
    fake.script({**DRAFT, "visited_on": None})
    doc = upload(client, owner, pet_id).json()
    assert doc["draft"]["visited_on"] is None
    r = client.post(
        f"{base(pet_id)}/medical-documents/{doc['id']}/approve",
        headers={**owner, "Idempotency-Key": "nd-key-0001"},
        json={"fields": {**DRAFT, "visited_on": None}},
    )
    assert (r.status_code, error_code(r)) == (422, "date_required")


def test_future_date_in_draft_is_dropped(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, ocr: OCRProvider
) -> None:
    fake.script({**DRAFT, "visited_on": "2027-01-01"})
    assert upload(client, owner, pet_id).json()["draft"]["visited_on"] is None


def test_upload_validation_and_idempotency(
    client: TestClient,
    owner: dict,
    pet_id: str,
    fake: FakeProvider,
    ocr: OCRProvider,
    db_session: Session,
) -> None:
    bad = client.post(
        f"{base(pet_id)}/medical-documents",
        headers={**owner, "Idempotency-Key": "x1-key-0001"},
        files={"file": ("a.txt", b"hello", "text/plain")},
    )
    assert (bad.status_code, error_code(bad)) == (415, "unsupported_file_type")
    no_key = client.post(
        f"{base(pet_id)}/medical-documents",
        headers=owner,
        files={"file": ("a.jpg", make_image(), "image/jpeg")},
    )
    assert no_key.status_code == 400
    fake.script(DRAFT)
    data = make_image()
    first = upload(client, owner, pet_id, key="same-key-0001", data=data)
    replay = upload(client, owner, pet_id, key="same-key-0001", data=data)
    assert replay.headers["Idempotent-Replayed"] == "true"
    assert replay.json()["id"] == first.json()["id"]
    assert len(db_session.scalars(select(TempDocument)).all()) == 1


def test_other_user_cannot_read_document(
    client: TestClient, owner: dict, other: dict, pet_id: str, fake: FakeProvider, ocr: OCRProvider
) -> None:
    fake.script(DRAFT)
    doc = upload(client, owner, pet_id).json()
    r = client.get(f"{base(pet_id)}/medical-documents/{doc['id']}", headers=other)
    assert r.status_code == 404


def test_no_document_text_in_logs(
    client: TestClient,
    owner: dict,
    pet_id: str,
    fake: FakeProvider,
    ocr: OCRProvider,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake.script(DRAFT)
    with caplog.at_level(logging.DEBUG):
        upload(client, owner, pet_id)
    logged = " ".join(
        f"{r.getMessage()} {json.dumps(r.__dict__, default=str)}" for r in caplog.records
    )
    for secret in ("홍길동", "010-1234-5678", "신정로", "ALT: 45"):
        assert secret not in logged


def test_visit_delete_keeps_weight(
    client: TestClient,
    owner: dict,
    pet_id: str,
    fake: FakeProvider,
    ocr: OCRProvider,
    db_session: Session,
) -> None:
    fake.script(DRAFT)
    doc = upload(client, owner, pet_id).json()
    approved = client.post(
        f"{base(pet_id)}/medical-documents/{doc['id']}/approve",
        headers={**owner, "Idempotency-Key": "v1-key-0001"},
        json={"fields": DRAFT},
    ).json()
    vid = approved["visit_id"]
    patched = client.patch(
        f"{base(pet_id)}/medical-visits/{vid}", headers=owner, json={"hospital_name": "다른병원"}
    )
    assert patched.json()["hospital_name"] == "다른병원"
    assert client.delete(f"{base(pet_id)}/medical-visits/{vid}", headers=owner).status_code == 204
    weight = db_session.scalars(select(WeightMeasurement)).one()
    assert weight.medical_visit_id is None


# --- chat -----------------------------------------------------------------------------------


def health(weights=(), notes=()) -> dict:
    return {"weights": list(weights), "notes": list(notes)}


def w(value: float, unit: str = "kg", date_expression: str | None = None) -> dict:
    return {"value": value, "unit": unit, "date_expression": date_expression}


def n(kind: str, text: str, date_expression: str | None = None) -> dict:
    return {"kind": kind, "text": text, "date_expression": date_expression}


def chat_with(client, owner, fake, text, *outputs):
    conv = new_conversation(client, owner)
    fake.script(intents("record"), extraction(health=True), *outputs)
    return send(client, owner, conv, text)


def test_chat_saves_weight_and_symptom(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    r = chat_with(
        client,
        owner,
        fake,
        "오늘 몸무게 4.2kg이고 어제부터 기침해",
        health([w(4.2, "kg", "오늘")], [n("symptom", "기침", "어제")]),
    )
    assert r.status_code == 200, r.text
    reply = r.json()
    assert [c["kind"] for c in cards(reply)] == ["saved", "saved"]
    assert "동물병원" in reply["assistant_message"]["content"]
    assert db_session.scalars(select(WeightMeasurement)).one().weight_kg == Decimal("4.2")
    note = db_session.scalars(select(HealthNote)).one()
    assert (note.kind, note.noted_on) == ("symptom", TODAY - timedelta(days=1))


def test_chat_weight_without_unit_asks_and_saves_nothing(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    r = chat_with(client, owner, fake, "몸무게 4.2", health([w(4.2, "none")]))
    assert cards(r.json())[0]["kind"] == "failed"
    assert db_session.scalars(select(WeightMeasurement)).first() is None


def test_chat_grams_are_converted(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    chat_with(client, owner, fake, "몸무게 4200g", health([w(4200, "g")]))
    assert str(db_session.scalars(select(WeightMeasurement)).one().weight_kg) == "4.20"


def test_chat_unclear_date_is_not_saved(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    r = chat_with(client, owner, fake, "며칠 전 몸무게 4kg", health([w(4, "kg", "며칠 전")]))
    assert cards(r.json())[0]["kind"] == "failed"
    assert db_session.scalars(select(WeightMeasurement)).first() is None


def test_chat_document_attachment_points_to_review_and_saves_nothing(
    client: TestClient,
    owner: dict,
    pet_id: str,
    fake: FakeProvider,
    ocr: OCRProvider,
    db_session: Session,
) -> None:
    fake.script(DRAFT)
    doc = upload(client, owner, pet_id).json()
    conv = new_conversation(client, owner)
    r = client.post(
        f"/api/v1/conversations/{conv}/messages",
        headers={**owner, "Idempotency-Key": "chat-doc"},
        json={"content": "", "temp_document_id": doc["id"]},
    )
    assert r.status_code == 200, r.text
    card = cards(r.json())[0]
    assert card["kind"] == "draft"
    assert card["refs"][0] == {"type": "medical_document", "id": doc["id"], "date": None}
    assert db_session.scalars(select(MedicalVisit)).first() is None


def test_chat_document_intent_without_file_explains(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider
) -> None:
    conv = new_conversation(client, owner)
    fake.script(intents("document"))
    r = send(client, owner, conv, "진단서 정리해줘")
    assert cards(r.json())[0]["title"] == "문서 사진을 올려 주세요"


def test_other_users_document_cannot_be_attached(
    client: TestClient, owner: dict, other: dict, pet_id: str, fake: FakeProvider, ocr: OCRProvider
) -> None:
    fake.script(DRAFT)
    doc = upload(client, owner, pet_id).json()
    register_pet(client, other)
    conv = new_conversation(client, other)
    r = client.post(
        f"/api/v1/conversations/{conv}/messages",
        headers={**other, "Idempotency-Key": "steal-key-0001"},
        json={"content": "", "temp_document_id": doc["id"]},
    )
    assert r.status_code == 404


# --- PDF ------------------------------------------------------------------------------------


def _pdf_text(data: bytes) -> str | None:
    import shutil
    import subprocess

    tool = shutil.which("pdftotext")
    if tool is None:
        return None
    return subprocess.run(  # noqa: S603
        [tool, "-", "-"], input=data, capture_output=True, check=True
    ).stdout.decode()


def test_pdf_export_with_korean_text(client: TestClient, owner: dict, pet_id: str) -> None:
    for day, kg in (("2026-12-01", "4.0"), ("2026-12-10", "4.2")):
        client.post(
            f"{base(pet_id)}/weights", headers=owner, json={"measured_on": day, "weight_kg": kg}
        )
    client.post(
        f"{base(pet_id)}/health-notes", headers=owner, json={"kind": "symptom", "text": "기침"}
    )
    r = client.get(f"{base(pet_id)}/health/export.pdf?from=2026-11-01&to=2026-12-17", headers=owner)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")
    text = _pdf_text(r.content)
    if text is not None:  # needs poppler's pdftotext; skipped where it is missing
        assert "기침" in text and "건강 기록" in text


def test_pdf_range_limits(client: TestClient, owner: dict, pet_id: str) -> None:
    long = client.get(
        f"{base(pet_id)}/health/export.pdf?from=2020-01-01&to=2026-12-17", headers=owner
    )
    assert (long.status_code, error_code(long)) == (422, "range_too_long")
    back = client.get(
        f"{base(pet_id)}/health/export.pdf?from=2026-12-10&to=2026-12-01", headers=owner
    )
    assert error_code(back) == "invalid_range"


def test_jobs_run_once_does_not_fail(db_session: Session) -> None:
    assert documents.cleanup_expired(db_session, get_storage(), datetime.now(UTC)) >= 0


def test_health_profile_not_recorded_round_trip_and_ownership(
    client: TestClient, owner: dict, other: dict, pet_id: str
) -> None:
    url = f"{base(pet_id)}/health-profile"
    empty = {"neutered": None, "allergies": None, "conditions": None}
    assert client.get(url, headers=owner).json() == empty
    body = {"neutered": "yes", "allergies": "none", "conditions": None}
    assert client.put(url, headers=owner, json=body).json() == body
    assert client.get(url, headers=owner).json() == body
    assert client.put(url, headers=owner, json={"neutered": "maybe"}).status_code == 422
    assert client.put(url, headers=owner, json={"allergies": ""}).status_code == 422
    assert client.get(url, headers=other).status_code == 404
    assert client.put(url, headers=other, json=body).status_code == 404


def test_same_day_weight_overwrites_for_manual_edit_and_chat(client, db_session) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy import func, select

    from app.care.models import WeightMeasurement

    headers = bearer(signup(client)["access_token"])
    pet = register_pet(client, headers)
    url = f"/api/v1/pets/{pet}/weights"
    first = client.post(url, headers=headers, json={"weight_kg": "4.2"}).json()
    second = client.post(url, headers=headers, json={"weight_kg": "7.2"}).json()
    assert second["id"] == first["id"] and second["weight_kg"] in ("7.2", 7.2, "7.20")
    count = db_session.scalar(select(func.count()).select_from(WeightMeasurement))
    assert count == 1
