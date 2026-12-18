"""Health summary PDF (step 9: FR-036, D-12).

HTML is rendered with WeasyPrint and the Noto Sans CJK font (installed in the Docker image).
The weight graph is plain SVG, so no image library or browser is needed.
"""

import uuid
from datetime import date
from html import escape

from PIL import ImageFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.care.models import HealthNote, MedicalVisit, WeightMeasurement
from app.core.errors import AppError
from app.pets.models import Pet
from app.pets.service import get_pet


def _render(html: str) -> bytes:
    """Import WeasyPrint on first use. It switches Pillow to accept truncated images when it is
    imported; photo uploads must keep rejecting broken files, so the setting is put back."""
    previous = ImageFile.LOAD_TRUNCATED_IMAGES
    from weasyprint import HTML

    ImageFile.LOAD_TRUNCATED_IMAGES = previous
    return HTML(string=html).write_pdf()


KIND_LABEL = {
    "consultation": "진료",
    "test": "검사",
    "prescription": "처방",
    "vaccination": "접종",
    "symptom": "증상",
    "medication": "투약",
    "other": "기타",
}
FONT = "'Noto Sans CJK KR', 'Noto Sans KR', 'Noto Sans CJK JP', sans-serif"
CSS = f"""
@page {{ size: A4; margin: 18mm 16mm; }}
body {{ font-family: {FONT}; font-size: 10pt; color: #222; }}
h1 {{ font-size: 18pt; margin: 0 0 4pt; }}
h2 {{ font-size: 12pt; margin: 16pt 0 6pt; border-bottom: 1px solid #bbb; padding-bottom: 2pt; }}
p.meta {{ color: #555; margin: 0; }}
table {{ width: 100%; border-collapse: collapse; }}
th, td {{ text-align: left; padding: 3pt 4pt; border-bottom: 1px solid #ddd; vertical-align: top; }}
th {{ background: #f3f3f3; }}
.empty {{ color: #777; }}
.foot {{ margin-top: 18pt; color: #777; font-size: 8.5pt; }}
"""


def weight_svg(points: list[tuple[date, float]]) -> str:
    """Line chart of weight over time, drawn by hand. Needs at least two points."""
    width, height, pad = 520, 160, 28
    days = [p[0].toordinal() for p in points]
    values = [p[1] for p in points]
    lo, hi = min(values), max(values)
    if hi - lo < 0.2:
        lo, hi = lo - 0.1, hi + 0.1
    span_x = max(days) - min(days) or 1

    def x(d: int) -> float:
        return pad + (d - min(days)) / span_x * (width - 2 * pad)

    def y(v: float) -> float:
        return height - pad - (v - lo) / (hi - lo) * (height - 2 * pad)

    coords = " ".join(f"{x(d):.1f},{y(v):.1f}" for d, v in zip(days, values, strict=True))
    dots = "".join(
        f'<circle cx="{x(d):.1f}" cy="{y(v):.1f}" r="2.5" fill="#2b6cb0"/>'
        for d, v in zip(days, values, strict=True)
    )
    labels = (
        f'<text x="{pad}" y="{height - 8}" font-size="9" fill="#555">{points[0][0]}</text>'
        f'<text x="{width - pad}" y="{height - 8}" font-size="9" fill="#555" text-anchor="end">'
        f"{points[-1][0]}</text>"
        f'<text x="4" y="{y(hi) + 3:.1f}" font-size="9" fill="#555">{hi:.1f}</text>'
        f'<text x="4" y="{y(lo) + 3:.1f}" font-size="9" fill="#555">{lo:.1f}</text>'
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}"><rect width="{width}" height="{height}" fill="#fff"/>'
        f'<polyline points="{coords}" fill="none" stroke="#2b6cb0" stroke-width="1.6"/>'
        f"{dots}{labels}</svg>"
    )


def _table(headers: list[str], rows: list[list[str]]) -> str:
    if not rows:
        return '<p class="empty">기록이 없어요.</p>'
    head = "".join(f"<th>{escape(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{escape(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{head}</tr>{body}</table>"


def build_html(
    pet: Pet,
    start: date,
    end: date,
    weights: list[WeightMeasurement],
    notes: list[HealthNote],
    visits: list[MedicalVisit],
) -> str:
    points = [(w.measured_on, float(w.weight_kg)) for w in weights]
    graph = weight_svg(points) if len(points) >= 2 else ""
    weight_rows = [[w.measured_on.isoformat(), f"{w.weight_kg:.2f} kg"] for w in weights]
    note_rows = [[n.noted_on.isoformat(), KIND_LABEL[n.kind], n.text] for n in notes]
    visit_rows = []
    for v in visits:
        detail = ", ".join(
            f"{i['name']} {i.get('value', '')}".strip() for i in v.items if isinstance(i, dict)
        )
        visit_rows.append(
            [v.visited_on.isoformat(), v.hospital_name, KIND_LABEL[v.kind], v.summary or detail]
        )
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><style>{CSS}</style>
</head>
<body>
<h1>{escape(pet.name)} 건강 기록</h1>
<p class="meta">기간 {start} ~ {end}</p>
<h2>몸무게</h2>{graph}{_table(["날짜", "몸무게"], weight_rows)}
<h2>건강 메모 (증상·투약)</h2>{_table(["날짜", "구분", "내용"], note_rows)}
<h2>진료 기록</h2>{_table(["날짜", "병원", "구분", "내용"], visit_rows)}
<p class="foot">보호자가 직접 입력했거나 승인한 기록을 모은 것이며 진단·처방이 아니에요.
정확한 판단은 수의사와 상의해 주세요.</p>
</body></html>"""


def export_pdf(
    db: Session,
    user_id: uuid.UUID,
    pet_id: uuid.UUID,
    start: date,
    end: date,
    max_days: int,
) -> bytes:
    pet = get_pet(db, user_id, pet_id)
    if start > end:
        raise AppError(422, "invalid_range", "시작일이 끝일보다 늦을 수 없어요.")
    if (end - start).days + 1 > max_days:
        raise AppError(422, "range_too_long", f"한 번에 {max_days}일까지만 만들 수 있어요.")

    def rows(model: type, col: object) -> list:
        return list(
            db.scalars(
                select(model)
                .where(model.user_id == user_id, model.pet_id == pet_id, col >= start, col <= end)
                .order_by(col, model.id)
            )
        )

    return _render(
        build_html(
            pet,
            start,
            end,
            rows(WeightMeasurement, WeightMeasurement.measured_on),
            rows(HealthNote, HealthNote.noted_on),
            rows(MedicalVisit, MedicalVisit.visited_on),
        )
    )
