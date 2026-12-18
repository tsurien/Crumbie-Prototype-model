"""Photo album: upload checks, privacy, dates, edit rules, links, sharing (step 7)."""

import io
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.activities.models import Activity, ActivityType, DateSource, InputSource
from app.core.config import Settings, get_settings
from app.core.models import utcnow
from app.core.timeutil import business_date
from app.photos.models import Photo, ShareLink
from tests.auth_helpers import bearer, error_code, signup
from tests.chat_helpers import register_pet
from tests.photo_helpers import jpeg_file, make_image, upload, upload_one

TODAY = business_date(utcnow(), "Asia/Seoul")


@pytest.fixture
def owner(client: TestClient) -> dict[str, str]:
    return bearer(signup(client)["access_token"])


@pytest.fixture
def pet_id(client: TestClient, owner: dict) -> str:
    return register_pet(client, owner)


@pytest.fixture
def other(client: TestClient) -> dict[str, str]:
    client.cookies.clear()
    return bearer(signup(client, email="other@example.com")["access_token"])


@pytest.fixture
def storage_root(settings: Settings) -> Path:
    return Path(settings.storage_local_path)


def stored_files(root: Path) -> set[Path]:
    return {p for p in root.rglob("*") if p.is_file()}


def make_activity(db: Session, pet_id: str, user_id: uuid.UUID, on: date = TODAY) -> Activity:
    from app.pets.models import Pet

    pet = db.get(Pet, uuid.UUID(pet_id))
    assert pet is not None
    activity = Activity(
        user_id=user_id,
        pet_id=pet.id,
        type=ActivityType.WALK,
        title="산책",
        description="",
        raw_text="",
        occurred_on=on,
        date_source=DateSource.USER,
        posted_at=datetime.now(UTC),
        input_source=InputSource.TEXT,
    )
    db.add(activity)
    db.flush()
    return activity


def user_id_of(client: TestClient, headers: dict) -> uuid.UUID:
    return uuid.UUID(client.get("/api/v1/me", headers=headers).json()["id"])


def override_settings(app: FastAPI, settings: Settings, **changes: object) -> None:
    patched = settings.model_copy(update=changes)
    app.dependency_overrides[get_settings] = lambda: patched


# --- upload ---------------------------------------------------------------------------------


def test_upload_needs_login_and_key(client: TestClient, owner: dict, pet_id: str) -> None:
    anonymous = client.post(
        f"/api/v1/pets/{pet_id}/photos",
        headers={"Idempotency-Key": str(uuid.uuid4())},
        files=[("files", jpeg_file())],
    )
    assert anonymous.status_code in (401, 403)
    no_key = client.post(
        f"/api/v1/pets/{pet_id}/photos", headers=owner, files=[("files", jpeg_file())]
    )
    assert no_key.status_code == 400
    assert error_code(no_key) == "idempotency_key_required"


def test_upload_defaults_and_serves_image(client: TestClient, owner: dict, pet_id: str) -> None:
    photo = upload_one(client, owner, pet_id)
    assert photo["activity_date"] == TODAY.isoformat()
    assert photo["activity_date_source"] == "posting_default"
    assert photo["tags"] == [] and photo["comment"] == ""
    assert photo["activity_id"] is None and photo["activity"] is None
    image = client.get(photo["url"])
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/jpeg"
    assert image.headers["x-content-type-options"] == "nosniff"
    thumb = client.get(photo["thumbnail_url"])
    assert Image.open(io.BytesIO(thumb.content)).size == (64, 48)  # small original: not enlarged
    assert Image.open(io.BytesIO(image.content)).format == "JPEG"


def test_gps_and_device_tags_are_removed_but_capture_time_is_kept(
    client: TestClient, owner: dict, pet_id: str, storage_root: Path
) -> None:
    raw = jpeg_file(gps=True, taken="2026:12:05 14:30:00", orientation=1)
    response = upload(client, owner, pet_id, raw)
    photo = response.json()["items"][0]
    assert datetime.fromisoformat(photo["taken_at"]) == datetime(2026, 12, 5, 5, 30, tzinfo=UTC)
    assert photo["activity_date"] == TODAY.isoformat()  # EXIF never decides the album date
    for url in (photo["url"], photo["thumbnail_url"]):
        stored = Image.open(io.BytesIO(client.get(url).content))
        assert dict(stored.getexif()) == {}
        assert "exif" not in stored.info and "icc_profile" not in stored.info
    for path in stored_files(storage_root):
        assert b"TestPhone" not in path.read_bytes()


def test_orientation_is_applied_before_metadata_is_dropped(
    client: TestClient, owner: dict, pet_id: str
) -> None:
    photo = upload(client, owner, pet_id, jpeg_file(size=(80, 40), orientation=6)).json()["items"][
        0
    ]
    assert (photo["width"], photo["height"]) == (40, 80)


def test_user_given_values_win(client: TestClient, owner: dict, pet_id: str) -> None:
    photo = upload_one(
        client,
        owner,
        pet_id,
        activity_date="2026-12-10",
        taken_at="2026-12-09T20:00:00+09:00",
        comment="  눈 오는 날  ",
    )
    assert photo["activity_date"] == "2026-12-10"
    assert photo["activity_date_source"] == "user"
    assert datetime.fromisoformat(photo["taken_at"]) == datetime(2026, 12, 9, 11, 0, tzinfo=UTC)
    assert photo["comment"] == "눈 오는 날"
    assert datetime.fromisoformat(photo["posted_at"]).date() == datetime.now(UTC).date()


def test_future_activity_date_is_rejected(client: TestClient, owner: dict, pet_id: str) -> None:
    tomorrow = (TODAY + timedelta(days=1)).isoformat()
    response = upload(client, owner, pet_id, jpeg_file(), activity_date=tomorrow)
    assert response.status_code == 422
    assert error_code(response) == "activity_date_in_future"


def test_non_image_with_image_name_is_rejected(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    fake = ("cat.jpg", b"<html>not an image</html>", "image/jpeg")
    response = upload(client, owner, pet_id, fake)
    assert response.status_code == 415
    assert error_code(response) == "unsupported_file_type"
    script = ("evil.png", b"#!/bin/sh\nrm -rf /\n", "image/png")
    assert upload(client, owner, pet_id, script).status_code == 415
    assert db_session.scalar(select(func.count()).select_from(Photo)) == 0


def test_type_comes_from_content_not_name(client: TestClient, owner: dict, pet_id: str) -> None:
    png = ("photo.txt", make_image("PNG"), "text/plain")
    response = upload(client, owner, pet_id, png)
    assert response.status_code == 201
    assert client.get(response.json()["items"][0]["url"]).headers["content-type"] == "image/jpeg"


def test_other_image_formats(client: TestClient, owner: dict, pet_id: str) -> None:
    webp = ("a.webp", make_image("WEBP"), "image/webp")
    gif = ("a.gif", make_image("GIF"), "image/gif")
    assert upload(client, owner, pet_id, webp).status_code == 201
    assert upload(client, owner, pet_id, gif).status_code == 415  # not in the allowed list


def test_png_with_transparency_becomes_white_background(
    client: TestClient, owner: dict, pet_id: str
) -> None:
    png = ("a.png", make_image("PNG", mode="RGBA", color=(0, 0, 0)), "image/png")
    photo = upload(client, owner, pet_id, png).json()["items"][0]
    pixel = Image.open(io.BytesIO(client.get(photo["url"]).content)).getpixel((1, 1))
    assert min(pixel) > 100  # semi-transparent black over white is mid grey, never black


def test_corrupt_image_is_rejected(client: TestClient, owner: dict, pet_id: str) -> None:
    good = make_image("JPEG", size=(300, 300))
    broken = ("a.jpg", good[: len(good) // 2], "image/jpeg")
    response = upload(client, owner, pet_id, broken)
    assert response.status_code == 422
    assert error_code(response) == "invalid_image"


def test_size_and_dimension_limits(
    app: FastAPI, client: TestClient, owner: dict, pet_id: str, settings: Settings
) -> None:
    override_settings(app, settings, photo_max_bytes=2048, photo_max_side_px=256)
    big_file = ("a.jpg", make_image("JPEG", size=(256, 256)) + b"0" * 4096, "image/jpeg")
    response = upload(client, owner, pet_id, big_file)
    assert response.status_code == 413
    assert error_code(response) == "file_too_large"
    override_settings(app, settings, photo_max_side_px=256)
    wide = ("a.png", make_image("PNG", size=(300, 20)), "image/png")
    response = upload(client, owner, pet_id, wide)
    assert error_code(response) == "image_too_large"


def test_large_image_is_scaled_down(
    app: FastAPI, client: TestClient, owner: dict, pet_id: str, settings: Settings
) -> None:
    override_settings(app, settings, photo_stored_side_px=256, photo_thumbnail_side_px=64)
    big = ("a.jpg", make_image("JPEG", size=(1024, 512)), "image/jpeg")
    photo = upload(client, owner, pet_id, big).json()["items"][0]
    assert (photo["width"], photo["height"]) == (256, 128)
    thumb = Image.open(io.BytesIO(client.get(photo["thumbnail_url"]).content))
    assert thumb.size == (64, 32)


def test_all_or_nothing_and_limit(
    app: FastAPI,
    client: TestClient,
    owner: dict,
    pet_id: str,
    db_session: Session,
    storage_root: Path,
    settings: Settings,
) -> None:
    before = stored_files(storage_root)
    mixed = upload(client, owner, pet_id, jpeg_file(), ("x.jpg", b"nope", "image/jpeg"))
    assert mixed.status_code == 415
    assert db_session.scalar(select(func.count()).select_from(Photo)) == 0
    assert stored_files(storage_root) == before
    override_settings(app, settings, photos_per_upload=2)
    many = upload(client, owner, pet_id, jpeg_file(), jpeg_file(), jpeg_file())
    assert error_code(many) == "too_many_files"


def test_upload_several_files(client: TestClient, owner: dict, pet_id: str) -> None:
    response = upload(client, owner, pet_id, jpeg_file(color=(1, 2, 3)), jpeg_file(color=(9, 9, 9)))
    assert response.status_code == 201
    assert len(response.json()["items"]) == 2


def test_same_key_does_not_duplicate(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    key = str(uuid.uuid4())
    file = jpeg_file()
    first = upload(client, owner, pet_id, file, key=key)
    second = upload(client, owner, pet_id, file, key=key)
    assert second.status_code == 201
    assert second.headers["idempotent-replayed"] == "true"
    assert [p["id"] for p in second.json()["items"]] == [p["id"] for p in first.json()["items"]]
    assert client.get(second.json()["items"][0]["url"]).status_code == 200  # fresh signed URL
    assert db_session.scalar(select(func.count()).select_from(Photo)) == 1
    different = upload(client, owner, pet_id, jpeg_file(color=(5, 5, 5)), key=key)
    assert different.status_code == 409
    assert error_code(different) == "idempotency_key_reused"


def test_failed_save_removes_written_files(
    client: TestClient,
    owner: dict,
    pet_id: str,
    storage_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.photos import service

    before = stored_files(storage_root)

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("database down")

    monkeypatch.setattr(service.idempotency, "complete", boom)
    response = upload(client, owner, pet_id, jpeg_file())
    assert response.status_code == 500
    assert stored_files(storage_root) == before


def test_upload_to_other_users_pet_is_404(
    client: TestClient, owner: dict, pet_id: str, other: dict
) -> None:
    assert upload(client, other, pet_id, jpeg_file()).status_code == 404


# --- list, detail, files, ownership ---------------------------------------------------------


def test_list_filters_and_paging(client: TestClient, owner: dict, pet_id: str) -> None:
    ids = {}
    for day in ("2026-12-01", "2026-12-05", "2026-12-05", "2026-12-09"):
        photo = upload_one(client, owner, pet_id, activity_date=day)
        ids.setdefault(day, []).append(photo["id"])
    client.patch(
        f"/api/v1/pets/{pet_id}/photos/{ids['2026-12-09'][0]}",
        headers=owner,
        json={"tags": ["눈", "#첫눈"]},
    )
    listing = client.get(f"/api/v1/pets/{pet_id}/photos", headers=owner).json()
    assert [p["activity_date"] for p in listing["items"]] == [
        "2026-12-09",
        "2026-12-05",
        "2026-12-05",
        "2026-12-01",
    ]
    ranged = client.get(
        f"/api/v1/pets/{pet_id}/photos",
        headers=owner,
        params={"from": "2026-12-02", "to": "2026-12-06"},
    ).json()
    assert len(ranged["items"]) == 2
    tagged = client.get(
        f"/api/v1/pets/{pet_id}/photos", headers=owner, params={"tag": "#눈"}
    ).json()
    assert [p["id"] for p in tagged["items"]] == ids["2026-12-09"]
    collected, cursor = [], None
    while True:
        params = {"limit": 3} | ({"cursor": cursor} if cursor else {})
        page = client.get(f"/api/v1/pets/{pet_id}/photos", headers=owner, params=params).json()
        collected += [p["id"] for p in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert collected == [p["id"] for p in listing["items"]]
    bad = client.get(
        f"/api/v1/pets/{pet_id}/photos",
        headers=owner,
        params={"from": "2026-12-09", "to": "2026-12-01"},
    )
    assert error_code(bad) == "invalid_date_range"


def test_other_user_cannot_see_or_change_photos(
    client: TestClient, owner: dict, pet_id: str, other: dict
) -> None:
    photo = upload_one(client, owner, pet_id)
    base = f"/api/v1/pets/{pet_id}/photos"
    assert client.get(f"{base}/{photo['id']}", headers=other).status_code == 404
    assert client.get(base, headers=other).status_code == 404
    assert (
        client.patch(f"{base}/{photo['id']}", headers=other, json={"comment": "x"}).status_code
        == 404
    )
    assert client.delete(f"{base}/{photo['id']}", headers=other).status_code == 404
    assert client.get(photo["url"]).status_code == 200  # the URL itself is the owner's secret


def test_file_urls_cannot_be_forged_or_reused(
    app: FastAPI, client: TestClient, owner: dict, pet_id: str, settings: Settings
) -> None:
    photo = upload_one(client, owner, pet_id)
    token = photo["url"].rsplit("/", 1)[1]
    assert client.get(f"/api/v1/files/{token[:-3]}abc").status_code == 404
    assert client.get("/api/v1/files/not-a-token").status_code == 404
    access = owner["Authorization"].split(" ", 1)[1]
    assert client.get(f"/api/v1/files/{access}").status_code == 404  # a login token is no file URL
    override_settings(app, settings, file_url_ttl_seconds=30)
    from app.core.storage import sign_file_token

    expired = sign_file_token(
        settings, "photos/x/y", "image/jpeg", datetime.now(UTC) - timedelta(hours=1)
    )
    assert client.get(f"/api/v1/files/{expired}").status_code == 404
    path_trick = sign_file_token(settings, "../../etc/passwd", "image/jpeg", datetime.now(UTC))
    assert client.get(f"/api/v1/files/{path_trick}").status_code == 404


# --- edit rules -----------------------------------------------------------------------------


def test_edit_comment_and_tags(client: TestClient, owner: dict, pet_id: str) -> None:
    photo = upload_one(client, owner, pet_id)
    url = f"/api/v1/pets/{pet_id}/photos/{photo['id']}"
    body = client.patch(
        url, headers=owner, json={"comment": "햇살 맛집", "tags": ["낮잠", "#창가", "낮잠"]}
    ).json()
    assert body["comment"] == "햇살 맛집"
    assert body["tags"] == ["낮잠", "창가"]
    again = client.patch(url, headers=owner, json={"tags": ["창가"]}).json()
    assert again["tags"] == ["창가"] and again["comment"] == "햇살 맛집"
    cleared = client.patch(url, headers=owner, json={"comment": ""}).json()
    assert cleared["comment"] == ""
    assert client.patch(url, headers=owner, json={"comment": None}).status_code == 422
    assert client.patch(url, headers=owner, json={"tags": ["가" * 21]}).status_code == 422


def test_date_change_without_activity_needs_no_confirmation(
    client: TestClient, owner: dict, pet_id: str
) -> None:
    photo = upload_one(client, owner, pet_id)
    url = f"/api/v1/pets/{pet_id}/photos/{photo['id']}"
    body = client.patch(url, headers=owner, json={"activity_date": "2026-12-10"}).json()
    assert body["activity_date"] == "2026-12-10"
    assert body["activity_date_source"] == "user"
    future = (TODAY + timedelta(days=1)).isoformat()
    assert (
        error_code(client.patch(url, headers=owner, json={"activity_date": future}))
        == "activity_date_in_future"
    )


def test_date_change_asks_before_touching_the_activity(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    uid = user_id_of(client, owner)
    activity = make_activity(db_session, pet_id, uid, date(2026, 12, 11))
    photo = upload_one(client, owner, pet_id, activity_date="2026-12-11")
    base = f"/api/v1/pets/{pet_id}/photos/{photo['id']}"
    client.put(f"{base}/activity", headers=owner, json={"activity_id": str(activity.id)})
    ask = client.patch(base, headers=owner, json={"activity_date": "2026-12-10"})
    assert ask.status_code == 409
    assert error_code(ask) == "confirm_activity_date_change"
    assert (
        client.get(base, headers=owner).json()["activity_date"] == "2026-12-11"
    )  # nothing changed

    declined = client.patch(
        base, headers=owner, json={"activity_date": "2026-12-10", "update_linked_activity": False}
    )
    assert declined.status_code == 200
    db_session.refresh(activity)
    assert activity.occurred_on == date(2026, 12, 11)  # the activity day stays (FR-021)

    accepted = client.patch(
        base, headers=owner, json={"activity_date": "2026-12-09", "update_linked_activity": True}
    )
    assert accepted.status_code == 200
    db_session.refresh(activity)
    assert activity.occurred_on == date(2026, 12, 9)
    assert activity.date_source == DateSource.USER


def test_tags_and_comment_never_change_activities(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    uid = user_id_of(client, owner)
    activity = make_activity(db_session, pet_id, uid)
    photo = upload_one(client, owner, pet_id)
    base = f"/api/v1/pets/{pet_id}/photos/{photo['id']}"
    client.put(f"{base}/activity", headers=owner, json={"activity_id": str(activity.id)})
    client.patch(base, headers=owner, json={"tags": ["산책", "병원"], "comment": "다녀옴"})
    assert db_session.scalar(select(func.count()).select_from(Activity)) == 1


# --- link and unlink ------------------------------------------------------------------------


def test_link_and_unlink_activity(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    uid = user_id_of(client, owner)
    activity = make_activity(db_session, pet_id, uid, date(2026, 12, 3))
    photo = upload_one(client, owner, pet_id)
    base = f"/api/v1/pets/{pet_id}/photos/{photo['id']}"
    linked = client.put(
        f"{base}/activity", headers=owner, json={"activity_id": str(activity.id)}
    ).json()
    assert linked["activity_id"] == str(activity.id)
    assert linked["activity"] == {
        "id": str(activity.id),
        "type": "walk",
        "title": "산책",
        "occurred_on": "2026-12-03",
    }
    assert linked["activity_date"] == "2026-12-03"
    shown = client.get(f"/api/v1/pets/{pet_id}/activities/{activity.id}", headers=owner).json()
    assert shown["photo_ids"] == [photo["id"]]
    assert db_session.scalar(select(func.count()).select_from(Activity)) == 1  # no new activity
    unlinked = client.delete(f"{base}/activity", headers=owner).json()
    assert unlinked["activity_id"] is None
    assert (
        client.get(f"/api/v1/pets/{pet_id}/activities/{activity.id}", headers=owner).json()[
            "photo_ids"
        ]
        == []
    )


def test_cannot_link_other_users_activity(
    client: TestClient, owner: dict, pet_id: str, other: dict, db_session: Session
) -> None:
    other_pet = register_pet(client, other)
    activity = make_activity(db_session, other_pet, user_id_of(client, other))
    photo = upload_one(client, owner, pet_id)
    response = client.put(
        f"/api/v1/pets/{pet_id}/photos/{photo['id']}/activity",
        headers=owner,
        json={"activity_id": str(activity.id)},
    )
    assert response.status_code == 404


def test_activity_date_change_can_carry_photos(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    activity = make_activity(db_session, pet_id, user_id_of(client, owner), date(2026, 12, 11))
    photo = upload_one(client, owner, pet_id)
    pbase = f"/api/v1/pets/{pet_id}/photos/{photo['id']}"
    client.put(f"{pbase}/activity", headers=owner, json={"activity_id": str(activity.id)})
    abase = f"/api/v1/pets/{pet_id}/activities/{activity.id}"
    client.patch(abase, headers=owner, json={"occurred_on": "2026-12-10"})
    assert client.get(pbase, headers=owner).json()["activity_date"] == "2026-12-11"  # default: kept
    client.patch(
        abase, headers=owner, json={"occurred_on": "2026-12-09", "update_linked_photos": True}
    )
    assert client.get(pbase, headers=owner).json()["activity_date"] == "2026-12-09"


def test_deleting_activity_keeps_photo(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    activity = make_activity(db_session, pet_id, user_id_of(client, owner))
    photo = upload_one(client, owner, pet_id)
    pbase = f"/api/v1/pets/{pet_id}/photos/{photo['id']}"
    client.put(f"{pbase}/activity", headers=owner, json={"activity_id": str(activity.id)})
    assert (
        client.delete(f"/api/v1/pets/{pet_id}/activities/{activity.id}", headers=owner).status_code
        == 204
    )
    kept = client.get(pbase, headers=owner)
    assert kept.status_code == 200 and kept.json()["activity_id"] is None


# --- delete ---------------------------------------------------------------------------------


def test_delete_removes_row_files_and_share_links(
    client: TestClient, owner: dict, pet_id: str, storage_root: Path, db_session: Session
) -> None:
    before = stored_files(storage_root)
    photo = upload_one(client, owner, pet_id)
    assert len(stored_files(storage_root) - before) == 2  # image and thumbnail
    base = f"/api/v1/pets/{pet_id}/photos/{photo['id']}"
    link = client.post(f"{base}/share-links", headers=owner, json={}).json()
    assert client.delete(base, headers=owner).status_code == 204
    assert stored_files(storage_root) == before
    assert client.get(base, headers=owner).status_code == 404
    assert db_session.scalar(select(func.count()).select_from(ShareLink)) == 0
    public = client.get("/api/v1/public/shares/" + link["url"].rsplit("/", 1)[1])
    assert public.status_code == 404
    assert client.get(photo["url"]).status_code == 404  # file gone, old signed URL is dead


# Diary photo preservation is covered by the cross-domain test in test_diaries.py.


# --- share links ----------------------------------------------------------------------------


def token_of(link: dict) -> str:
    return link["url"].rsplit("/", 1)[1]


def test_share_link_shows_only_chosen_fields(client: TestClient, owner: dict, pet_id: str) -> None:
    photo = upload_one(client, owner, pet_id, comment="비밀 코멘트", activity_date="2026-12-05")
    client.patch(
        f"/api/v1/pets/{pet_id}/photos/{photo['id']}", headers=owner, json={"tags": ["바다"]}
    )
    base = f"/api/v1/pets/{pet_id}/photos/{photo['id']}/share-links"

    plain = client.post(base, headers=owner, json={})
    assert plain.status_code == 201
    link = plain.json()
    assert link["url"].startswith("http://localhost:3000/share/")
    view = client.get(f"/api/v1/public/shares/{token_of(link)}")  # no login
    assert view.status_code == 200
    body = view.json()
    assert body["comment"] is None and body["activity_date"] is None
    assert body["tags"] is None and body["pet_name"] is None
    assert client.get(body["image_url"]).status_code == 200
    assert view.headers["cache-control"] == "no-store"
    text = view.text
    assert "비밀 코멘트" not in text and "초코" not in text and str(photo["id"]) not in text

    chosen = client.post(base, headers=owner, json={"shared_fields": ["comment"]}).json()
    body = client.get(f"/api/v1/public/shares/{token_of(chosen)}").json()
    assert body["comment"] == "비밀 코멘트" and body["pet_name"] is None
    assert body["tags"] is None and body["activity_date"] is None
    assert body["og"]["og:description"] == "비밀 코멘트"
    rejected_fields = client.post(base, headers=owner, json={"shared_fields": ["date"]})
    assert rejected_fields.status_code == 422


def test_share_link_list_hides_url_and_can_be_removed(
    client: TestClient, owner: dict, pet_id: str, other: dict
) -> None:
    photo = upload_one(client, owner, pet_id)
    base = f"/api/v1/pets/{pet_id}/photos/{photo['id']}/share-links"
    link = client.post(base, headers=owner, json={"shared_fields": ["comment"]}).json()
    listed = client.get(
        "/api/v1/share-links", headers=owner, params={"target_id": photo["id"]}
    ).json()
    assert [x["id"] for x in listed] == [link["id"]]
    assert listed[0]["url"] is None and listed[0]["shared_fields"] == ["comment"]
    assert (
        client.get("/api/v1/share-links", headers=other, params={"target_id": photo["id"]}).json()
        == []
    )
    assert client.delete(f"/api/v1/share-links/{link['id']}", headers=other).status_code == 404
    assert client.delete(f"/api/v1/share-links/{link['id']}", headers=owner).status_code == 204
    assert client.get(f"/api/v1/public/shares/{token_of(link)}").status_code == 404
    assert (
        client.get("/api/v1/share-links", headers=owner, params={"target_id": photo["id"]}).json()
        == []
    )


def test_share_link_expiry(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    photo = upload_one(client, owner, pet_id)
    base = f"/api/v1/pets/{pet_id}/photos/{photo['id']}/share-links"
    link = client.post(base, headers=owner, json={}).json()
    assert client.get(f"/api/v1/public/shares/{token_of(link)}").status_code == 200
    duration = datetime.fromisoformat(link["expires_at"]) - datetime.fromisoformat(link["created_at"])
    assert abs(duration.total_seconds() - timedelta(days=7).total_seconds()) < 2
    row = db_session.get(ShareLink, uuid.UUID(link["id"]))
    assert row is not None
    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db_session.flush()
    assert client.get(f"/api/v1/public/shares/{token_of(link)}").status_code == 404
    assert (
        client.get("/api/v1/share-links", headers=owner, params={"target_id": photo["id"]}).json()
        == []
    )
    assert client.post(base, headers=owner, json={"expires_in_days": 1}).status_code == 422


def test_token_is_stored_only_as_hash(
    client: TestClient, owner: dict, pet_id: str, db_session: Session
) -> None:
    photo = upload_one(client, owner, pet_id)
    link = client.post(
        f"/api/v1/pets/{pet_id}/photos/{photo['id']}/share-links", headers=owner, json={}
    ).json()
    row = db_session.get(ShareLink, uuid.UUID(link["id"]))
    assert row is not None and token_of(link) not in row.token_hash
    assert client.get("/api/v1/public/shares/" + "a" * 43).status_code == 404


def test_other_user_cannot_share_my_photo(
    client: TestClient, owner: dict, pet_id: str, other: dict
) -> None:
    photo = upload_one(client, owner, pet_id)
    response = client.post(
        f"/api/v1/pets/{pet_id}/photos/{photo['id']}/share-links", headers=other, json={}
    )
    assert response.status_code == 404
