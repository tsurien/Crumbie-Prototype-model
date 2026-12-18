"""Load reviewed knowledge files into the `knowledge` schema (step 10, NFR-021).

    python -m app.knowledge.ingest [--path knowledge_sample] [--prune]

File format: a Markdown file with a YAML header (see docs/SETUP.md, "RAG 지식 데이터 적재").
Rules:
- A file without source, permission or reviewer information is REFUSED (reported, not loaded).
- A file whose `review_status` is not `reviewed` is skipped: unreviewed text never answers anyone.
- Re-running is safe: a document is replaced by its `doc_key`, so nothing is duplicated.
- The exit code is 1 when any file was refused, so a bad data folder is noticed in CI.
"""

import argparse
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingProvider, get_embedder
from app.core.config import get_settings
from app.core.db import SessionFactory, get_engine
from app.knowledge.models import KnowledgeChunk, KnowledgeDocument

REQUIRED = (
    "category",
    "species",
    "subject",
    "title",
    "source_org",
    "source_url",
    "license_note",
    "review_status",
    "reviewed_by",
    "reviewed_at",
    "source_updated_on",
)
CHUNK_MAX_CHARS = 500
_HEADER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.S)


class RefusedError(ValueError):
    """The file cannot be loaded; the message says why (shown to the data owner)."""


@dataclass
class ParsedDocument:
    doc_key: str
    category: str
    species: str
    subject: str
    aliases: list[str]
    severity: str | None
    title: str
    source_org: str
    source_url: str
    license_note: str
    review_status: str
    reviewed_by: str
    reviewed_at: date
    source_updated_on: date
    is_sample: bool
    chunks: list[str]


def _date(value: Any, field_name: str) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except ValueError as exc:
        raise RefusedError(f"{field_name}: YYYY-MM-DD 형식이어야 해요") from exc


def split_chunks(body: str) -> list[str]:
    """Paragraphs (blank-line separated), merged while they fit in CHUNK_MAX_CHARS."""
    chunks: list[str] = []
    current = ""
    for paragraph in (p.strip() for p in re.split(r"\n\s*\n", body)):
        if not paragraph:
            continue
        if current and len(current) + len(paragraph) + 1 > CHUNK_MAX_CHARS:
            chunks.append(current)
            current = paragraph
        else:
            current = f"{current}\n{paragraph}" if current else paragraph
    if current:
        chunks.append(current)
    return chunks


def parse_document(text: str) -> ParsedDocument:
    match = _HEADER.match(text.replace("\r\n", "\n"))
    if not match:
        raise RefusedError("파일 맨 위에 --- 로 감싼 YAML 헤더가 없어요")
    try:
        meta = yaml.safe_load(match[1]) or {}
    except yaml.YAMLError as exc:
        raise RefusedError(f"YAML 헤더를 읽지 못했어요: {exc}") from exc
    if not isinstance(meta, dict):
        raise RefusedError("YAML 헤더가 항목 목록이 아니에요")
    missing = [key for key in REQUIRED if not str(meta.get(key) or "").strip()]
    if missing:
        raise RefusedError("출처·이용 허락·검수 정보가 비어 있어요: " + ", ".join(missing))
    if meta["category"] not in ("food", "disease"):
        raise RefusedError("category는 food 또는 disease예요")
    if meta["species"] not in ("dog", "cat", "both"):
        raise RefusedError("species는 dog, cat, both 중 하나예요")
    if meta["review_status"] not in ("reviewed", "pending"):
        raise RefusedError("review_status는 reviewed 또는 pending이에요")
    severity = meta.get("severity")
    if meta["category"] == "food" and severity not in ("danger", "caution", "safe"):
        raise RefusedError("음식 문서에는 severity(danger/caution/safe)가 필요해요")
    chunks = split_chunks(match[2])
    if not chunks:
        raise RefusedError("본문이 비어 있어요")
    aliases = [str(a).strip() for a in (meta.get("aliases") or []) if str(a).strip()]
    subject = str(meta["subject"]).strip()
    return ParsedDocument(
        doc_key=f"{meta['category']}:{meta['species']}:{subject}",
        category=meta["category"],
        species=meta["species"],
        subject=subject,
        aliases=aliases,
        severity=severity if meta["category"] == "food" else None,
        title=str(meta["title"]).strip(),
        source_org=str(meta["source_org"]).strip(),
        source_url=str(meta["source_url"]).strip(),
        license_note=str(meta["license_note"]).strip(),
        review_status=meta["review_status"],
        reviewed_by=str(meta["reviewed_by"]).strip(),
        reviewed_at=_date(meta["reviewed_at"], "reviewed_at"),
        source_updated_on=_date(meta["source_updated_on"], "source_updated_on"),
        is_sample=bool(meta.get("sample", False)),
        chunks=chunks,
    )


@dataclass
class IngestReport:
    loaded: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # (file) not reviewed
    refused: list[tuple[str, str]] = field(default_factory=list)  # (file, reason)
    pruned: int = 0


def ingest_folder(
    db: Session, folder: Path, embedder: EmbeddingProvider, *, prune: bool = False
) -> IngestReport:
    report = IngestReport()
    keep: set[str] = set()
    for path in sorted(folder.rglob("*.md")):
        name = str(path.relative_to(folder))
        try:
            doc = parse_document(path.read_text(encoding="utf-8"))
        except RefusedError as exc:
            report.refused.append((name, str(exc)))
            continue
        except UnicodeDecodeError:
            report.refused.append((name, "UTF-8 파일이 아니에요"))
            continue
        if doc.review_status != "reviewed":
            report.skipped.append(name)
            continue
        if doc.doc_key in keep:
            report.refused.append((name, f"같은 문서({doc.doc_key})가 이미 있어요"))
            continue
        vectors = embedder.embed(doc.chunks)
        replace_document(db, doc, vectors)
        keep.add(doc.doc_key)
        report.loaded.append(name)
    if prune:
        stale = db.scalars(
            select(KnowledgeDocument).where(KnowledgeDocument.doc_key.not_in(keep or {""}))
        ).all()
        for row in stale:
            db.delete(row)
        report.pruned = len(stale)
    db.flush()
    return report


def replace_document(db: Session, doc: ParsedDocument, vectors: list[list[float]]) -> None:
    row = db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.doc_key == doc.doc_key))
    fields = {k: v for k, v in doc.__dict__.items() if k != "chunks"}
    if row is None:
        row = KnowledgeDocument(**fields)
        db.add(row)
    else:
        for key, value in fields.items():
            setattr(row, key, value)
        db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_id == row.id))
    db.flush()
    for index, (content, vector) in enumerate(zip(doc.chunks, vectors, strict=True)):
        db.add(
            KnowledgeChunk(document_id=row.id, chunk_index=index, content=content, embedding=vector)
        )
    db.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load reviewed knowledge files (step 10)")
    parser.add_argument("--path", default=get_settings().knowledge_data_dir)
    parser.add_argument("--prune", action="store_true", help="delete documents not in the folder")
    args = parser.parse_args(argv)
    folder = Path(args.path)
    if not folder.is_dir():
        print(f"폴더를 찾지 못했어요: {folder}")
        return 2
    with SessionFactory(bind=get_engine()) as db:
        report = ingest_folder(db, folder, get_embedder(), prune=args.prune)
        db.commit()
    print(
        f"적재 {len(report.loaded)}개, 건너뜀(미검수) {len(report.skipped)}개, "
        f"거부 {len(report.refused)}개, 삭제 {report.pruned}개"
    )
    for name in report.skipped:
        print(f"  건너뜀  {name}: review_status가 reviewed가 아니에요")
    for name, reason in report.refused:
        print(f"  거부    {name}: {reason}")
    return 1 if report.refused else 0


if __name__ == "__main__":
    sys.exit(main())
