"""Schedules, calendar, stats and chat scheduling (step 12)."""

import uuid
from collections.abc import Iterator
from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.activities.models import Activity, DateSource, InputSource
from app.ai.budget import CircuitBreaker, InMemoryUsageStore
from app.ai.llm import LLMClient, get_llm
from app.ai.providers import FakeProvider
from app.care.models import MedicalVisit
from app.core.config import Settings
from app.core.timeutil import get_now, get_today
from app.schedules import rules
from app.schedules.models import Schedule, ScheduleOccurrence
from tests.auth_helpers import bearer, error_code, signup
from tests.chat_helpers import NOW, TODAY, cards, intents, new_conversation, register_pet, send

KST = "+09:00"


@pytest.fixture
def fake(app: FastAPI, settings: Settings) -> FakeProvider:
    provider = FakeProvider()
    client = LLMClient(
        provider, settings, InMemoryUsageStore(), CircuitBreaker(100, 60), sleep=lambda _: None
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


def base(pet_id: str) -> str:
    return f"/api/v1/pets/{pet_id}"


def make(client: TestClient, owner: dict, pet_id: str, **body: object):
    payload = {"title": "병원", "type": "vet", "starts_at": f"2026-12-19T15:00:00{KST}"}
    return client.post(
        f"{base(pet_id)}/schedules",
        headers={**owner, "Idempotency-Key": str(uuid.uuid4())},
        json={**payload, **body},
    )


def calendar(client: TestClient, owner: dict, pet_id: str, month: str) -> list[dict]:
    r = client.get(f"{base(pet_id)}/calendar?month={month}", headers=owner)
    assert r.status_code == 200, r.text
    return r.json()["days"]


def occurrences(client: TestClient, owner: dict, pet_id: str, month: str) -> list[dict]:
    return [o for d in calendar(client, owner, pet_id, month) for o in d["occurrences"]]


def add_activity(db: Session, pet_id: str, kind: str, day: date) -> Activity:
    pet = uuid.UUID(pet_id)
    from app.pets.models import Pet

    user_id = db.scalar(select(Pet.user_id).where(Pet.id == pet))
    row = Activity(
        user_id=user_id,
        pet_id=pet,
        type=kind,
        title=kind,
        occurred_on=day,
        date_source=DateSource.USER,
        posted_at=NOW,
        input_source=InputSource.TEXT,
    )
    db.add(row)
    db.flush()
    return row


# --- repeat rules ---------------------------------------------------------------------------


def days(rrule: str | None, start: datetime, until: datetime) -> list[str]:
    return [m.date().isoformat() for m in rules.occurrences(rrule, start, start, until)]


def test_monthly_on_the_31st_uses_last_day_of_short_months() -> None:
    got = days("FREQ=MONTHLY", datetime(2026, 1, 31, 9), datetime(2026, 6, 30, 23))
    assert got == [
        "2026-01-31",
        "2026-02-28",
        "2026-03-31",
        "2026-04-30",
        "2026-05-31",
        "2026-06-30",
    ]


def test_monthly_30th_and_leap_february() -> None:
    got = days("FREQ=MONTHLY", datetime(2027, 12, 30, 9), datetime(2028, 3, 31, 23))
    assert got == ["2027-12-30", "2028-01-30", "2028-02-29", "2028-03-30"]


def test_yearly_feb_29_falls_on_feb_28_in_common_years() -> None:
    got = days("FREQ=YEARLY", datetime(2024, 2, 29, 9), datetime(2028, 12, 31, 0))
    assert got == ["2024-02-29", "2025-02-28", "2026-02-28", "2027-02-28", "2028-02-29"]


def test_weekly_byday_interval_count_and_until() -> None:
    start = datetime(2026, 12, 5, 10)  # Saturday
    end = datetime(2027, 3, 1)
    assert days("FREQ=WEEKLY;BYDAY=SA", start, end)[:3] == [
        "2026-12-05",
        "2026-12-12",
        "2026-12-19",
    ]
    assert days("FREQ=WEEKLY;INTERVAL=2;BYDAY=SA", start, end)[:3] == [
        "2026-12-05", "2026-12-19", "2027-01-02",
    ]  # fmt: skip
    assert len(days("FREQ=DAILY;COUNT=4", start, end)) == 4
    assert days("FREQ=DAILY;UNTIL=20261207", start, end) == [
        "2026-12-05",
        "2026-12-06",
        "2026-12-07",
    ]


BAD_RULES = [
    "",
    "FREQ=HOURLY",
    "FREQ=WEEKLY;BYHOUR=3",
    "FREQ=DAILY;INTERVAL=0",
    "FREQ=DAILY;COUNT=2;UNTIL=20261231",
    "FREQ=DAILY;BYDAY=MO",
    "FREQ=WEEKLY;BYDAY=XX",
    "FREQ=DAILY;COUNT=99999",
    "nonsense",
]


@pytest.mark.parametrize("rule", BAD_RULES)
def test_invalid_rules_are_rejected(rule: str) -> None:
    with pytest.raises(Exception) as exc:
        rules.parse(rule)
    assert getattr(exc.value, "code", "") == "invalid_rrule"


def test_describe_in_korean() -> None:
    sat = datetime(2026, 12, 5, 10)
    assert rules.describe("FREQ=WEEKLY;BYDAY=SA", sat) == "매주 토요일"
    assert rules.describe("FREQ=MONTHLY", datetime(2026, 12, 10, 20)) == "매월 10일"
    assert rules.describe("FREQ=WEEKLY;INTERVAL=2;BYDAY=MO,WE", sat) == "2주마다 월·수요일"
    assert rules.describe(None, sat) is None


# --- schedules ------------------------------------------------------------------------------


def test_create_single_schedule_appears_in_calendar(
    client: TestClient, owner: dict, pet_id: str
) -> None:
    r = make(client, owner, pet_id)
    assert r.status_code == 201, r.text
    assert r.json()["rrule"] is None
    occ = occurrences(client, owner, pet_id, "2026-12")
    assert [(o["local_date"], o["title"], o["status"]) for o in occ] == [
        ("2026-12-19", "병원", "planned")
    ]
    assert occurrences(client, owner, pet_id, "2027-01") == []


def test_create_is_idempotent(client: TestClient, owner: dict, pet_id: str) -> None:
    headers = {**owner, "Idempotency-Key": "schedule-key-1"}
    body = {"title": "병원", "type": "vet", "starts_at": f"2026-12-19T15:00:00{KST}"}
    first = client.post(f"{base(pet_id)}/schedules", headers=headers, json=body)
    again = client.post(f"{base(pet_id)}/schedules", headers=headers, json=body)
    assert again.headers["Idempotent-Replayed"] == "true"
    assert again.json()["id"] == first.json()["id"]
    assert len(occurrences(client, owner, pet_id, "2026-12")) == 1
    missing = client.post(f"{base(pet_id)}/schedules", headers=owner, json=body)
    assert missing.status_code == 400


def test_recurring_schedule_fills_rolling_window_then_extends(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    r = make(client, owner, pet_id, title="산책 모임", type="walk",
             starts_at=f"2026-12-19T10:00:00{KST}", rrule="FREQ=WEEKLY;BYDAY=SA")  # fmt: skip
    assert r.json()["rrule_text"] == "매주 토요일"
    sid = uuid.UUID(r.json()["id"])
    count = db_session.scalar(
        select(func.count())
        .select_from(ScheduleOccurrence)
        .where(ScheduleOccurrence.schedule_id == sid)
    )
    last = db_session.scalar(select(func.max(ScheduleOccurrence.starts_at)))
    assert count == 13 and last.date() <= TODAY + timedelta(days=90)  # 90-day rolling window
    far = occurrences(client, owner, pet_id, "2027-06")  # beyond the window: generated on demand
    assert [o["local_date"] for o in far][:2] == ["2027-06-05", "2027-06-12"]
    assert len({o["id"] for o in far}) == len(far)
    again = occurrences(client, owner, pet_id, "2027-06")  # reading twice never duplicates
    assert len(again) == len(far)


def test_calendar_merges_past_activities_and_occurrences(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    add_activity(db_session, pet_id, "walk", date(2026, 12, 3))
    make(client, owner, pet_id, starts_at=f"2026-12-03T15:00:00{KST}")
    make(
        client, owner, pet_id, title="미용", type="grooming", starts_at=f"2026-12-31T23:30:00{KST}"
    )
    result = calendar(client, owner, pet_id, "2026-12")
    by_day = {d["date"]: d for d in result}
    assert (
        len(by_day["2026-12-03"]["activities"]) == 1
        and len(by_day["2026-12-03"]["occurrences"]) == 1
    )
    assert by_day["2026-12-31"]["occurrences"][0]["title"] == "미용"  # last day, late evening KST
    assert [d["date"] for d in result] == sorted(by_day)
    assert calendar(client, owner, pet_id, "2027-01") == []


def test_calendar_validates_month_and_owner(
    client: TestClient, owner: dict, other: dict, pet_id: str
) -> None:
    assert client.get(f"{base(pet_id)}/calendar?month=2026-13", headers=owner).status_code == 422
    assert client.get(f"{base(pet_id)}/calendar?month=bad", headers=owner).status_code == 422
    assert client.get(f"{base(pet_id)}/calendar?month=2026-12", headers=other).status_code == 404


def test_all_day_schedule(client: TestClient, owner: dict, pet_id: str) -> None:
    r = make(client, owner, pet_id, all_day=True, starts_at=f"2026-12-20T18:00:00{KST}")
    assert r.json()["all_day"] is True
    occ = occurrences(client, owner, pet_id, "2026-12")[0]
    assert (occ["local_date"], occ["all_day"]) == ("2026-12-20", True)


def test_invalid_rrule_via_api(client: TestClient, owner: dict, pet_id: str) -> None:
    r = make(client, owner, pet_id, rrule="FREQ=HOURLY")
    assert (r.status_code, error_code(r)) == (422, "invalid_rrule")


def test_delete_series_removes_occurrences_but_keeps_activities(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    activity = add_activity(db_session, pet_id, "vet", date(2026, 12, 19))
    sid = make(client, owner, pet_id, rrule="FREQ=WEEKLY").json()["id"]
    occ = occurrences(client, owner, pet_id, "2026-12")[0]
    client.put(
        f"{base(pet_id)}/occurrences/{occ['id']}/status", headers=owner, json={"status": "done"}
    )
    client.put(f"{base(pet_id)}/occurrences/{occ['id']}/activity", headers=owner,
               json={"activity_id": str(activity.id)})  # fmt: skip
    assert client.delete(f"{base(pet_id)}/schedules/{sid}", headers=owner).status_code == 204
    assert occurrences(client, owner, pet_id, "2026-12") == []
    assert db_session.scalar(select(func.count()).select_from(ScheduleOccurrence)) == 0
    assert db_session.get(Activity, activity.id) is not None
    assert client.get(f"{base(pet_id)}/schedules/{sid}", headers=owner).status_code == 404


def test_other_user_cannot_touch_schedule(
    client: TestClient, owner: dict, other: dict, pet_id: str
) -> None:
    sid = make(client, owner, pet_id).json()["id"]
    occ = occurrences(client, owner, pet_id, "2026-12")[0]["id"]
    for call in (
        client.get(f"{base(pet_id)}/schedules/{sid}", headers=other),
        client.delete(f"{base(pet_id)}/schedules/{sid}", headers=other),
        client.put(
            f"{base(pet_id)}/occurrences/{occ}/status", headers=other, json={"status": "done"}
        ),
    ):
        assert call.status_code == 404


def test_patch_series_regenerates_planned_but_keeps_done(
    client: TestClient, owner: dict, pet_id: str
) -> None:
    sid = make(
        client, owner, pet_id, starts_at=f"2026-12-19T15:00:00{KST}", rrule="FREQ=WEEKLY"
    ).json()["id"]
    first = occurrences(client, owner, pet_id, "2026-12")[0]
    client.put(
        f"{base(pet_id)}/occurrences/{first['id']}/status", headers=owner, json={"status": "done"}
    )
    r = client.patch(f"{base(pet_id)}/schedules/{sid}", headers=owner,
                     json={"rrule": "FREQ=WEEKLY;INTERVAL=2", "title": "새 제목"})  # fmt: skip
    assert r.status_code == 200 and r.json()["rrule_text"] == "2주마다 토요일"
    first_day = occurrences(client, owner, pet_id, "2026-12")
    assert [(o["local_date"], o["status"]) for o in first_day] == [("2026-12-19", "done")]
    jan = [o["local_date"] for o in occurrences(client, owner, pet_id, "2027-01")]
    assert jan[:2] == ["2027-01-02", "2027-01-16"]
    plain = client.patch(
        f"{base(pet_id)}/schedules/{sid}", headers=owner, json={"clear_rrule": True}
    )
    assert plain.json()["rrule"] is None


# --- occurrences ----------------------------------------------------------------------------


def test_done_does_not_create_activity_or_change_stats(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    make(client, owner, pet_id, starts_at=f"2026-12-15T11:00:00{KST}")
    occ = occurrences(client, owner, pet_id, "2026-12")[0]
    before = client.get(f"{base(pet_id)}/stats?period=week&date=2026-12-15", headers=owner).json()
    r = client.put(
        f"{base(pet_id)}/occurrences/{occ['id']}/status", headers=owner, json={"status": "done"}
    )
    assert r.json()["status"] == "done"
    after = client.get(f"{base(pet_id)}/stats?period=week&date=2026-12-15", headers=owner).json()
    assert before == after and after["has_records"] is False
    assert db_session.scalar(select(func.count()).select_from(Activity)) == 0
    back = client.put(
        f"{base(pet_id)}/occurrences/{occ['id']}/status", headers=owner, json={"status": "planned"}
    )
    assert back.json()["status"] == "planned"


def test_link_and_unlink_activity(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    activity = add_activity(db_session, pet_id, "vet", date(2026, 12, 15))
    make(client, owner, pet_id, starts_at=f"2026-12-15T11:00:00{KST}")
    occ = occurrences(client, owner, pet_id, "2026-12")[0]
    url = f"{base(pet_id)}/occurrences/{occ['id']}/activity"
    body = {"activity_id": str(activity.id)}
    early = client.put(url, headers=owner, json=body)
    assert (early.status_code, error_code(early)) == (409, "occurrence_not_done")
    client.put(
        f"{base(pet_id)}/occurrences/{occ['id']}/status", headers=owner, json={"status": "done"}
    )
    assert client.put(url, headers=owner, json=body).json()["activity_id"] == str(activity.id)
    assert (
        client.put(url, headers=owner, json={"activity_id": str(uuid.uuid4())}).status_code == 404
    )
    assert client.delete(url, headers=owner).json()["activity_id"] is None
    client.put(url, headers=owner, json=body)
    db_session.delete(activity)
    db_session.flush()
    month = occurrences(client, owner, pet_id, "2026-12")
    again = next(o for o in month if o["id"] == occ["id"])
    assert (again["status"], again["activity_id"]) == ("done", None)  # status survives (SET NULL)


def test_edit_one_occurrence_only(client: TestClient, owner: dict, pet_id: str) -> None:
    make(client, owner, pet_id, title="산책 모임", type="walk",
         starts_at=f"2026-12-19T10:00:00{KST}", rrule="FREQ=WEEKLY")  # fmt: skip
    occ = occurrences(client, owner, pet_id, "2026-12")
    target = occ[1]
    edit = {"scope": "this", "starts_at": f"2026-12-27T14:00:00{KST}", "title": "특별 산책"}
    r = client.patch(f"{base(pet_id)}/occurrences/{target['id']}", headers=owner, json=edit)
    assert r.status_code == 200 and r.json()["local_date"] == "2026-12-27"
    now = occurrences(client, owner, pet_id, "2026-12")
    assert len(now) == len(occ)
    edited = next(o for o in now if o["id"] == target["id"])
    assert edited["title"] == "특별 산책"
    assert next(o for o in now if o["id"] == occ[0]["id"])["title"] == "산책 모임"
    empty = client.patch(f"{base(pet_id)}/occurrences/{target['id']}", headers=owner, json={})
    assert error_code(empty) == "nothing_to_change"


def test_edit_this_and_following_splits_the_series(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    sid = make(client, owner, pet_id, title="산책 모임", type="walk",
               starts_at=f"2026-12-19T10:00:00{KST}", rrule="FREQ=WEEKLY").json()["id"]  # fmt: skip
    occ = occurrences(client, owner, pet_id, "2026-12")
    second = occ[1]  # 2026-12-26
    edit = {"scope": "this_and_following", "starts_at": f"2026-12-26T18:00:00{KST}"}
    r = client.patch(f"{base(pet_id)}/occurrences/{second['id']}", headers=owner, json=edit)
    assert r.status_code == 200, r.text
    assert r.json()["schedule_id"] != sid
    new_sid = r.json()["schedule_id"]
    now = occurrences(client, owner, pet_id, "2026-12")
    by_schedule = {}
    for o in now:
        by_schedule.setdefault(o["schedule_id"], []).append(
            o["starts_at"][11:16] + "|" + o["local_date"]
        )
    assert by_schedule[sid] == ["01:00|2026-12-19"]  # 10:00 KST in UTC, only the first one remains
    assert by_schedule[new_sid][0].endswith("2026-12-26") and by_schedule[new_sid][0].startswith(
        "09:00"
    )
    old = client.get(f"{base(pet_id)}/schedules/{sid}", headers=owner).json()
    assert "UNTIL=" in old["rrule"]
    assert (
        "UNTIL"
        not in client.get(f"{base(pet_id)}/schedules/{new_sid}", headers=owner).json()["rrule"]
    )


def test_split_of_counted_series_keeps_total_count(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    sid = make(
        client, owner, pet_id, starts_at=f"2026-12-19T10:00:00{KST}", rrule="FREQ=WEEKLY;COUNT=4"
    ).json()["id"]
    occ = occurrences(client, owner, pet_id, "2027-01")
    third = occurrences(client, owner, pet_id, "2026-12") + occ
    assert len(third) == 4
    target = third[2]  # 2027-01-02
    r = client.patch(f"{base(pet_id)}/occurrences/{target['id']}", headers=owner,
                     json={"scope": "this_and_following", "title": "이름 변경"})  # fmt: skip
    new_sid = r.json()["schedule_id"]
    assert (
        "COUNT=2"
        in client.get(f"{base(pet_id)}/schedules/{new_sid}", headers=owner).json()["rrule"]
    )
    total = len(occurrences(client, owner, pet_id, "2026-12")) + len(
        occurrences(client, owner, pet_id, "2027-01")
    )
    assert total == 4
    assert client.get(f"{base(pet_id)}/schedules/{sid}", headers=owner).status_code == 200


def test_split_from_first_occurrence_replaces_the_old_series(
    client: TestClient, owner: dict, pet_id: str
) -> None:
    sid = make(client, owner, pet_id, rrule="FREQ=WEEKLY").json()["id"]
    first = occurrences(client, owner, pet_id, "2026-12")[0]
    r = client.patch(f"{base(pet_id)}/occurrences/{first['id']}", headers=owner,
                     json={"scope": "this_and_following", "title": "처음부터"})  # fmt: skip
    assert r.status_code == 200
    assert client.get(f"{base(pet_id)}/schedules/{sid}", headers=owner).status_code == 404
    assert {o["title"] for o in occurrences(client, owner, pet_id, "2026-12")} == {"처음부터"}


def test_cannot_split_a_finished_occurrence(client: TestClient, owner: dict, pet_id: str) -> None:
    make(client, owner, pet_id, rrule="FREQ=WEEKLY")
    first = occurrences(client, owner, pet_id, "2026-12")[0]
    client.put(
        f"{base(pet_id)}/occurrences/{first['id']}/status", headers=owner, json={"status": "done"}
    )
    r = client.patch(f"{base(pet_id)}/occurrences/{first['id']}", headers=owner,
                     json={"scope": "this_and_following", "title": "x"})  # fmt: skip
    assert (r.status_code, error_code(r)) == (409, "occurrence_not_planned")


# --- stats ----------------------------------------------------------------------------------


def stats(client: TestClient, owner: dict, pet_id: str, query: str) -> dict:
    r = client.get(f"{base(pet_id)}/stats?{query}", headers=owner)
    assert r.status_code == 200, r.text
    return r.json()


def test_stats_no_records_is_not_zero(client: TestClient, owner: dict, pet_id: str) -> None:
    s = stats(client, owner, pet_id, "period=week")
    assert s["has_records"] is False
    assert s["counts"] == {"walk": 0, "vet": 0, "grooming": 0}
    assert (s["range"]["start"], s["range"]["end"]) == ("2026-12-14", "2026-12-20")  # Monday start
    assert s["days_without_records"] == 4  # Mon..Thu (today is Thursday)


def test_stats_counts_only_three_types(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    for kind, day in [
        ("walk", 14),
        ("walk", 14),
        ("walk", 16),
        ("vet", 15),
        ("grooming", 17),
        ("other", 17),
    ]:
        add_activity(db_session, pet_id, kind, date(2026, 12, day))
    add_activity(db_session, pet_id, "walk", date(2026, 12, 13))  # Sunday of the previous week
    s = stats(client, owner, pet_id, "period=week&date=2026-12-17")
    assert s["counts"] == {"walk": 3, "vet": 1, "grooming": 1}
    assert s["has_records"] is True
    assert s["days_without_records"] == 0  # Mon 14 .. Thu 17 all have a record
    month = stats(client, owner, pet_id, "period=month&date=2026-12-17")
    assert month["counts"]["walk"] == 4 and month["range"]["end"] == "2026-12-31"


def test_stats_ignore_visits_photos_and_schedules(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    from app.pets.models import Pet

    pet = db_session.get(Pet, uuid.UUID(pet_id))
    db_session.add(MedicalVisit(user_id=pet.user_id, pet_id=pet.id, visited_on=date(2026, 12, 15),
                                kind="consultation", approved_at=NOW))  # fmt: skip
    make(client, owner, pet_id, starts_at=f"2026-12-15T11:00:00{KST}")
    occ = occurrences(client, owner, pet_id, "2026-12")[0]
    client.put(
        f"{base(pet_id)}/occurrences/{occ['id']}/status", headers=owner, json={"status": "done"}
    )
    s = stats(client, owner, pet_id, "period=week&date=2026-12-15")
    assert s["has_records"] is False and s["counts"] == {"walk": 0, "vet": 0, "grooming": 0}


def test_stats_trend_weeks(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    for day in (date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 7), date(2026, 11, 20)):
        add_activity(db_session, pet_id, "walk", day)
    add_activity(db_session, pet_id, "vet", date(2026, 12, 15))
    r = client.get(f"{base(pet_id)}/stats/trend?type=walk&weeks=5", headers=owner)
    got = [(p["week_start"], p["count"]) for p in r.json()]
    assert got == [
        ("2026-11-16", 1),
        ("2026-11-23", 0),
        ("2026-11-30", 0),
        ("2026-12-07", 1),
        ("2026-12-14", 2),
    ]
    assert client.get(f"{base(pet_id)}/stats/trend?type=other", headers=owner).status_code == 422


def test_stats_requires_owner(client: TestClient, owner: dict, other: dict, pet_id: str) -> None:
    assert client.get(f"{base(pet_id)}/stats", headers=other).status_code == 404
    assert client.get(f"{base(pet_id)}/stats/trend", headers=other).status_code == 404


# --- chat -----------------------------------------------------------------------------------


def item(**changes: object) -> dict:
    base_item = {
        "title": "병원 예약",
        "type": "vet",
        "date_expression": "다음 주 화요일",
        "clock_time": "15:00",
        "repeat_freq": "none",
        "repeat_interval": 1,
        "repeat_weekdays": [],
    }
    return {"items": [{**base_item, **changes}]}


def say(client: TestClient, owner: dict, fake: FakeProvider, text: str, output: dict) -> dict:
    conv = new_conversation(client, owner)
    fake.script(intents("schedule"), output)
    r = send(client, owner, conv, text)
    assert r.status_code == 200, r.text
    return r.json()


def test_chat_creates_schedule_without_activity(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    reply = say(client, owner, fake, "다음 주 화요일 오후 3시 병원 예약", item())
    card = cards(reply)[0]
    assert (card["kind"], card["title"]) == ("saved", "일정을 등록했어요")
    assert "12월 22일 오후 3시" in card["body"]
    assert card["refs"][0]["type"] == "schedule"
    occ = occurrences(client, owner, pet_id, "2026-12")
    assert [(o["local_date"], o["all_day"]) for o in occ] == [("2026-12-22", False)]
    assert db_session.scalar(select(func.count()).select_from(Activity)) == 0
    assert db_session.scalar(select(func.count()).select_from(Schedule)) == 1


def test_chat_weekly_repeat_starts_on_next_matching_day(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider
) -> None:
    weekly = item(
        type="walk",
        title="산책",
        date_expression=None,
        clock_time=None,
        repeat_freq="weekly",
        repeat_weekdays=["SA"],
    )
    reply = say(client, owner, fake, "매주 토요일 산책", weekly)
    assert "매주 토요일 반복" in cards(reply)[0]["body"]
    occ = occurrences(client, owner, pet_id, "2026-12")
    assert [o["local_date"] for o in occ][:2] == ["2026-12-19", "2026-12-26"]
    assert all(o["all_day"] for o in occ)


def test_chat_without_a_date_asks_and_saves_nothing(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    reply = say(client, owner, fake, "병원 예약 잡아줘", item(date_expression=None))
    assert cards(reply)[0]["kind"] == "failed"
    assert db_session.scalar(select(func.count()).select_from(Schedule)) == 0


def test_chat_past_date_is_not_saved(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider, db_session: Session
) -> None:
    reply = say(client, owner, fake, "어제 병원 예약", item(date_expression="어제"))
    assert cards(reply)[0]["kind"] == "failed"
    assert db_session.scalar(select(func.count()).select_from(Schedule)) == 0


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("내일", date(2026, 12, 18)),
        ("화요일", date(2026, 12, 22)),  # bare weekday = the next one
        ("목요일", date(2026, 12, 24)),  # today is Thursday: next week, not today
        ("다음 주 월요일", date(2026, 12, 21)),
        ("12월 25일", date(2026, 12, 25)),
        ("1월 5일", date(2027, 1, 5)),  # already passed this year: next year
        ("2026-12-30", date(2026, 12, 30)),
        ("어제", None),
        ("언젠가", None),
    ],
)
def test_resolve_future_dates(expression: str, expected: date | None) -> None:
    from app.schedules.chat import resolve_future

    assert resolve_future(expression, TODAY) == expected


def test_chat_extraction_failure_is_a_failed_card(
    client: TestClient, owner: dict, pet_id: str, fake: FakeProvider
) -> None:
    conv = new_conversation(client, owner)
    fake.script(intents("schedule"), *["x"] * 5)
    r = send(client, owner, conv, "다음 주 병원")
    assert cards(r.json())[0]["kind"] == "failed"
