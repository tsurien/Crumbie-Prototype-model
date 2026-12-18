"""PDF export from approved diary text and independent photo copies."""

import base64
from html import escape

from app.care.pdf import _render
from app.core.storage import StorageBackend
from app.diaries.models import Diary, DiaryPhoto


def export(diary: Diary, photos: list[DiaryPhoto], storage: StorageBackend) -> bytes:
    paragraphs = "".join(f"<p>{escape(item['text'])}</p>" for item in diary.paragraphs)
    images = []
    for photo in photos:
        encoded = base64.b64encode(b"".join(storage.open(photo.storage_key))).decode("ascii")
        images.append(
            f'<figure><img src="data:{photo.mime_type};base64,{encoded}">'
            f"<figcaption>{escape(photo.caption)}</figcaption></figure>"
        )
    html = f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><style>
    @page {{ size: A4; margin: 18mm; }}
    body {{ font-family: 'Noto Sans CJK KR', sans-serif; color: #222; }}
    p {{ white-space: pre-wrap; line-height: 1.8; }}
    figure {{ page-break-inside: avoid; }} img {{ max-width: 100%; max-height: 150mm; }}
    </style></head><body><h1>{escape(diary.title)}</h1>
    <p>{diary.period_start} ~ {diary.period_end}</p>{paragraphs}{"".join(images)}</body></html>"""
    return _render(html)
