"""File storage behind one interface (DECISIONS.md D-10, S7-*, NFR-007, NFR-009).

Keys look like `{area}/{user_id}/{uuid}` and never contain a user-supplied file name.
Areas are kept apart so each can have its own retention rule:
- photos: the photo album (FR-016)
- diary:  independent diary copies (FR-022, step 11)
- temp:   medical documents waiting for review, deleted quickly (NFR-007, step 9)

Files are served only through the API: either an authorized endpoint or a short-lived signed
URL (`sign_file_token`). The local disk backend never exposes its folder as a static path.
"""

import logging
import shutil
import uuid
from abc import ABC, abstractmethod
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated

import jwt
from fastapi import Depends

from app.core.config import Settings, get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)

_CHUNK = 64 * 1024


class StorageArea(StrEnum):
    PHOTOS = "photos"
    DIARY = "diary"
    TEMP = "temp"


class StorageError(Exception):
    """The backend could not read or write a file."""


def new_key(area: StorageArea, user_id: uuid.UUID, suffix: str = "") -> str:
    """Opaque key. `suffix` is an internal tag such as "thumb", never user input."""
    name = uuid.uuid4().hex + (f"-{suffix}" if suffix else "")
    return f"{area.value}/{user_id}/{name}"


def user_prefix(area: StorageArea, user_id: uuid.UUID) -> str:
    return f"{area.value}/{user_id}/"


class StorageBackend(ABC):
    @abstractmethod
    def put(self, key: str, data: bytes, content_type: str) -> None: ...

    @abstractmethod
    def open(self, key: str) -> Iterator[bytes]:
        """Stream the file. Raises FileNotFoundError if it does not exist."""

    @abstractmethod
    def delete(self, key: str) -> None:
        """Delete one file. A missing file is not an error."""

    @abstractmethod
    def delete_prefix(self, prefix: str) -> int:
        """Delete every file under the prefix (account withdrawal, cleanup). Returns the count."""

    @abstractmethod
    def exists(self, key: str) -> bool: ...


class LocalDiskStorage(StorageBackend):
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / key).resolve()
        if self.root != path and self.root not in path.parents:
            raise StorageError("key escapes the storage root")
        return path

    def put(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        try:
            tmp.write_bytes(data)
            tmp.replace(path)  # atomic: readers never see half a file
        except OSError as exc:
            tmp.unlink(missing_ok=True)
            raise StorageError(str(exc)) from exc

    def open(self, key: str) -> Iterator[bytes]:
        path = self._path(key)
        handle = path.open("rb")  # FileNotFoundError is raised here, before streaming starts

        def chunks() -> Iterator[bytes]:
            with handle:
                while chunk := handle.read(_CHUNK):
                    yield chunk

        return chunks()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def delete_prefix(self, prefix: str) -> int:
        folder = self._path(prefix.rstrip("/"))
        if not folder.is_dir():
            return 0
        count = sum(1 for p in folder.rglob("*") if p.is_file())
        shutil.rmtree(folder, ignore_errors=True)
        return count

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()


class S3Storage(StorageBackend):
    """Placeholder so switching later is a settings change plus this class (D-10).

    Implement with boto3 when needed: put_object / get_object / delete_objects, bucket from
    settings, no public ACLs, server-side encryption on.
    """

    def _todo(self) -> StorageError:
        return StorageError(
            "S3 storage is not implemented in the prototype (STORAGE_BACKEND=local)"
        )

    def put(self, key: str, data: bytes, content_type: str) -> None:
        raise self._todo()

    def open(self, key: str) -> Iterator[bytes]:
        raise self._todo()

    def delete(self, key: str) -> None:
        raise self._todo()

    def delete_prefix(self, prefix: str) -> int:
        raise self._todo()

    def exists(self, key: str) -> bool:
        raise self._todo()


def build_storage(settings: Settings) -> StorageBackend:
    if settings.storage_backend == "s3":
        return S3Storage()
    return LocalDiskStorage(Path(settings.storage_local_path))


@lru_cache
def _default_storage() -> StorageBackend:
    return build_storage(get_settings())


def get_storage() -> StorageBackend:
    """FastAPI dependency. Tests override it with a temporary folder."""
    return _default_storage()


Storage = Annotated[StorageBackend, Depends(get_storage)]


def delete_quietly(storage: StorageBackend, keys: list[str]) -> None:
    """Best-effort cleanup after a failed request or a deleted row; failures are only logged."""
    for key in keys:
        try:
            storage.delete(key)
        except Exception:
            logger.warning("file cleanup failed", extra={"storage_key": key})


# --- short-lived signed URLs -------------------------------------------------------------


def sign_file_token(settings: Settings, key: str, content_type: str, now: datetime) -> str:
    """Token for GET /api/v1/files/{token}. Only the API hands these out, to the file's owner."""
    payload = {
        "k": key,
        "t": content_type,
        "exp": now + timedelta(seconds=settings.file_url_ttl_seconds),
        "typ": "file",
    }
    return jwt.encode(payload, settings.jwt_secret.get_secret_value(), algorithm="HS256")


def read_file_token(settings: Settings, token: str) -> tuple[str, str]:
    """Returns (key, content_type) or raises 404 (expired and forged tokens look the same)."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=["HS256"],
            options={"require": ["exp", "k", "t", "typ"]},
        )
    except jwt.PyJWTError as exc:
        raise AppError(404, "not_found", "찾을 수 없어요.") from exc
    if payload.get("typ") != "file":
        raise AppError(404, "not_found", "찾을 수 없어요.")
    return str(payload["k"]), str(payload["t"])


def utc_now() -> datetime:
    return datetime.now(UTC)
