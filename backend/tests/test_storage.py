"""File storage interface and key rules (step 7, D-10)."""

import uuid
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.storage import (
    LocalDiskStorage,
    S3Storage,
    StorageArea,
    StorageError,
    build_storage,
    delete_quietly,
    new_key,
    user_prefix,
)


@pytest.fixture
def storage(tmp_path: Path) -> LocalDiskStorage:
    return LocalDiskStorage(tmp_path / "root")


def test_keys_are_opaque_and_grouped_by_area_and_user() -> None:
    user = uuid.uuid4()
    key = new_key(StorageArea.PHOTOS, user)
    area, owner, name = key.split("/")
    assert (area, owner) == ("photos", str(user))
    assert len(name) == 32 and name.isalnum()  # no user file name anywhere
    assert new_key(StorageArea.PHOTOS, user, "thumb").endswith("-thumb")
    assert key.startswith(user_prefix(StorageArea.PHOTOS, user))
    assert {a.value for a in StorageArea} == {"photos", "diary", "temp"}


def test_put_open_delete(storage: LocalDiskStorage) -> None:
    storage.put("photos/u/a", b"hello", "image/jpeg")
    assert storage.exists("photos/u/a")
    assert b"".join(storage.open("photos/u/a")) == b"hello"
    storage.put("photos/u/a", b"new", "image/jpeg")  # overwrite
    assert b"".join(storage.open("photos/u/a")) == b"new"
    storage.delete("photos/u/a")
    storage.delete("photos/u/a")  # a missing file is not an error
    with pytest.raises(FileNotFoundError):
        storage.open("photos/u/a")
    assert not list(storage.root.rglob("*.part"))


def test_delete_prefix_only_touches_that_user(storage: LocalDiskStorage) -> None:
    for key in ("photos/u1/a", "photos/u1/b", "photos/u2/a", "temp/u1/a"):
        storage.put(key, b"x", "image/jpeg")
    assert storage.delete_prefix("photos/u1/") == 2
    assert storage.exists("photos/u2/a") and storage.exists("temp/u1/a")
    assert storage.delete_prefix("photos/nobody/") == 0


@pytest.mark.parametrize("key", ["../outside", "photos/../../outside", "/etc/passwd"])
def test_keys_cannot_leave_the_root(storage: LocalDiskStorage, key: str) -> None:
    with pytest.raises(StorageError):
        storage.put(key, b"x", "image/jpeg")
    with pytest.raises(StorageError):
        storage.open(key)


def test_delete_quietly_swallows_errors(storage: LocalDiskStorage) -> None:
    delete_quietly(storage, ["../escape", "photos/u/missing"])  # must not raise


def test_backend_choice(settings: Settings, tmp_path: Path) -> None:
    local = build_storage(settings.model_copy(update={"storage_local_path": str(tmp_path / "s")}))
    assert isinstance(local, LocalDiskStorage)
    s3 = build_storage(settings.model_copy(update={"storage_backend": "s3"}))
    assert isinstance(s3, S3Storage)
    with pytest.raises(StorageError):
        s3.put("photos/u/a", b"x", "image/jpeg")
