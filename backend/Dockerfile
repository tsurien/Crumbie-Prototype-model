FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# WeasyPrint (health PDF) needs Pango; fonts-noto-cjk gives Korean glyphs (DECISIONS.md D-12).
RUN apt-get update \
    && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app
COPY knowledge_sample ./knowledge_sample

RUN useradd --create-home appuser \
    && mkdir -p /app/data/storage \
    && chown -R appuser /app/data
USER appuser

EXPOSE 8000

# 컨테이너 자체 헬스체크 (오토힐링 기반)
HEALTHCHECK --interval=30s --timeout=3s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health', timeout=2).status == 200 else 1)"

# Apply migrations, load the knowledge folder (a failure only prints; the API still starts,
# DECISIONS.md S10-07), then start the API (prototype convenience, DECISIONS.md S2-06).
CMD ["sh", "-c", "alembic upgrade head && (python -m app.knowledge.ingest || true) && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
