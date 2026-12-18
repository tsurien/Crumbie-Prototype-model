"""Helpers for photo tests (step 7): make small real images and upload them."""

import io
import uuid
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image


def make_image(
    fmt: str = "JPEG",
    size: tuple[int, int] = (64, 48),
    color: tuple[int, int, int] = (200, 60, 60),
    *,
    gps: bool = False,
    taken: str | None = None,
    orientation: int | None = None,
    mode: str = "RGB",
) -> bytes:
    image = Image.new(mode, size, color if mode == "RGB" else (*color, 128))
    kwargs: dict[str, Any] = {}
    if fmt == "JPEG" and (gps or taken or orientation):
        exif = Image.Exif()
        exif[0x010F] = "TestPhone"  # device maker: must not survive
        if orientation:
            exif[0x0112] = orientation
        if taken:
            exif.get_ifd(0x8769)[36867] = taken
        if gps:
            gps_ifd = exif.get_ifd(0x8825)
            gps_ifd[1], gps_ifd[2] = "N", (37.0, 30.0, 0.0)
            gps_ifd[3], gps_ifd[4] = "E", (127.0, 0.0, 0.0)
        kwargs["exif"] = exif
    out = io.BytesIO()
    image.save(out, format=fmt, **kwargs)
    return out.getvalue()


def files_payload(*items: tuple[str, bytes, str]) -> list[tuple[str, tuple[str, bytes, str]]]:
    return [("files", item) for item in items]


def jpeg_file(name: str = "a.jpg", **kwargs: Any) -> tuple[str, bytes, str]:
    return (name, make_image("JPEG", **kwargs), "image/jpeg")


def upload(
    client: TestClient,
    headers: dict[str, str],
    pet_id: str,
    *files: tuple[str, bytes, str],
    key: str | None = None,
    **form: str,
):
    return client.post(
        f"/api/v1/pets/{pet_id}/photos",
        headers={**headers, "Idempotency-Key": key or str(uuid.uuid4())},
        files=files_payload(*(files or (jpeg_file(),))),
        data=form,
    )


def upload_one(client: TestClient, headers: dict[str, str], pet_id: str, **form: str) -> dict:
    response = upload(client, headers, pet_id, jpeg_file(), **form)
    assert response.status_code == 201, response.text
    return response.json()["items"][0]
