"""Find reviewed knowledge for a subject (step 10: FR-053, NFR-021).

Order: (1) the subject's name or an alias matches a document -> that document, whatever the
embedding says (so the offline fake embedder still works); (2) otherwise vector similarity
over chunks, accepted only above `min_score`. Only `reviewed` documents of the pet's species
(or `both`) are ever considered.
"""

import re
from dataclasses import dataclass

from sqlalchemy import Float, select
from sqlalchemy.orm import Session

from app.ai.embeddings import EmbeddingProvider
from app.knowledge.models import KnowledgeChunk, KnowledgeDocument


@dataclass
class Hit:
    document: KnowledgeDocument
    text: str
    match: str  # "name" | "vector"
    score: float


def _norm(value: str) -> str:
    return re.sub(r"[\s\-_·]+", "", value).lower()


def _name_match(subject: str, doc: KnowledgeDocument) -> bool:
    query = _norm(subject)
    if not query:
        return False
    for term in [doc.subject, *doc.aliases]:
        t = _norm(term)
        if t and (t == query or (len(t) >= 2 and t in query) or (len(query) >= 2 and query in t)):
            return True
    return False


def _chunks_text(db: Session, document_id: object, limit: int | None = None) -> str:
    stmt = (
        select(KnowledgeChunk.content)
        .where(KnowledgeChunk.document_id == document_id)
        .order_by(KnowledgeChunk.chunk_index)
    )
    if limit:
        stmt = stmt.limit(limit)
    return "\n\n".join(db.scalars(stmt))


def find(
    db: Session,
    embedder: EmbeddingProvider,
    *,
    category: str,
    species: str,
    subject: str,
    top_k: int,
    min_score: float,
) -> list[Hit]:
    base = (
        select(KnowledgeDocument)
        .where(
            KnowledgeDocument.category == category,
            KnowledgeDocument.review_status == "reviewed",
            KnowledgeDocument.species.in_((species, "both")),
        )
        .order_by(KnowledgeDocument.subject)
    )
    docs = list(db.scalars(base))
    named = [d for d in docs if _name_match(subject, d)]
    if named:
        # A document written for this species comes before a "both" one.
        named.sort(key=lambda d: d.species == "both")
        return [Hit(d, _chunks_text(db, d.id), "name", 1.0) for d in named[:top_k]]

    if not docs or not subject.strip():
        return []
    query = embedder.embed([subject])[0]
    distance = KnowledgeChunk.embedding.op("<=>", return_type=Float)(query)
    rows = db.execute(
        select(KnowledgeChunk.document_id, KnowledgeChunk.content, distance.label("d"))
        .where(KnowledgeChunk.document_id.in_([d.id for d in docs]))
        .order_by(distance)
        .limit(top_k * 3)
    ).all()
    by_id = {d.id: d for d in docs}
    hits: dict[object, Hit] = {}
    for document_id, content, dist in rows:
        score = 1.0 - float(dist)
        if score < min_score or document_id in hits:
            continue
        hits[document_id] = Hit(by_id[document_id], content, "vector", score)
        if len(hits) >= top_k:
            break
    return list(hits.values())
