"""Upload checks and re-encoding for photos (FR-016, FR-064, NFR-009).

The uploaded bytes are never stored as they are:
1. The type is decided by looking inside the file (Pillow), not by the extension or the
   Content-Type header the client sent.
2. The image must decode completely; huge images and decompression bombs are refused.
3. The EXIF capture time is read first (FR-064), then the image is re-encoded as a new JPEG
   without any metadata, so GPS, device and software tags cannot be stored or served (NFR-009).
"""

import io
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import Settings
from app.core.errors import AppError

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
OUTPUT_MIME = "image/jpeg"

_EXIF_IFD = 0x8769
_DATETIME_ORIGINAL = 36867
_DATETIME_DIGITIZED = 36868
_DATETIME = 306
Image.MAX_IMAGE_PIXELS = 60_000_000  # decompression-bomb guard (Pillow raises above 2x this)


@dataclass(frozen=True)
class ProcessedImage:
    data: bytes
    thumbnail: bytes
    width: int
    height: int
    taken_at: datetime | None  # EXIF capture time (reference only)


def _bad(code: str, message: str, status: int = 422) -> AppError:
    return AppError(status, code, message)


def _read_taken_at(image: Image.Image, timezone: str) -> datetime | None:
    try:
        exif = image.getexif()
        raw = (
            exif.get_ifd(_EXIF_IFD).get(_DATETIME_ORIGINAL)
            or exif.get_ifd(_EXIF_IFD).get(_DATETIME_DIGITIZED)
            or exif.get(_DATETIME)
        )
        if not raw:
            return None
        value = datetime.strptime(str(raw).strip()[:19], "%Y:%m:%d %H:%M:%S")
        return value.replace(tzinfo=ZoneInfo(timezone))  # EXIF has no zone: assume local time
    except Exception:
        return None  # a broken tag must never fail the upload


def _flatten(image: Image.Image) -> Image.Image:
    """RGB copy; transparency is composited on white so PNG cut-outs do not turn black."""
    if image.mode in ("RGBA", "LA", "P"):
        rgba = image.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, (255, 255, 255))
        canvas.paste(rgba, mask=rgba.getchannel("A"))
        return canvas
    return image.convert("RGB")


def _encode(image: Image.Image, quality: int) -> bytes:
    out = io.BytesIO()
    # No exif=, icc_profile= or info: nothing but pixels is written.
    image.save(out, format="JPEG", quality=quality)
    return out.getvalue()


def _scaled(image: Image.Image, side: int) -> Image.Image:
    copy = image.copy()
    copy.thumbnail((side, side), Image.Resampling.LANCZOS)
    return copy


def process_photo(raw: bytes, settings: Settings) -> ProcessedImage:
    if not raw:
        raise _bad("empty_file", "비어 있는 파일이에요.")
    if len(raw) > settings.photo_max_bytes:
        mb = settings.photo_max_bytes // (1024 * 1024)
        raise _bad("file_too_large", f"사진은 {mb}MB 이하만 올릴 수 있어요.", 413)
    try:
        probe = Image.open(io.BytesIO(raw))
        image_format = probe.format
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise _bad("unsupported_file_type", "JPEG·PNG·WebP 사진만 올릴 수 있어요.", 415) from exc
    if image_format not in ALLOWED_FORMATS:
        raise _bad("unsupported_file_type", "JPEG·PNG·WebP 사진만 올릴 수 있어요.", 415)
    if max(probe.size) > settings.photo_max_side_px:
        raise _bad(
            "image_too_large",
            f"사진 가로·세로는 {settings.photo_max_side_px}픽셀 이하만 올릴 수 있어요.",
        )
    try:
        taken_at = _read_taken_at(probe, settings.business_timezone)
        probe.load()  # full decode: a truncated or corrupt file fails here
        oriented = ImageOps.exif_transpose(probe)  # bake the camera rotation into the pixels
        rgb = _flatten(oriented)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise _bad("invalid_image", "사진을 읽을 수 없어요. 다른 파일로 다시 올려 주세요.") from exc
    stored = _scaled(rgb, settings.photo_stored_side_px)
    thumb = _scaled(rgb, settings.photo_thumbnail_side_px)
    return ProcessedImage(
        data=_encode(stored, 85),
        thumbnail=_encode(thumb, 80),
        width=stored.width,
        height=stored.height,
        taken_at=taken_at,
    )
