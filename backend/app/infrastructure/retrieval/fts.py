import re

import jieba
from sqlalchemy import text


def tokenize(value: str) -> str:
    return " ".join(word.lower() for word in jieba.cut(value) if re.search(r"\w", word))


def put_terms(db, chunk_id: str, content: str) -> None:
    db.execute(
        text("INSERT INTO chunks_fts(chunk_id, terms) VALUES (:id, :terms)"),
        {"id": chunk_id, "terms": tokenize(content)},
    )


def delete_terms(db, document_id: str) -> None:
    db.execute(
        text(
            "DELETE FROM chunks_fts WHERE chunk_id IN "
            "(SELECT id FROM chunks WHERE document_id = :document_id)"
        ),
        {"document_id": document_id},
    )


def search_terms(db, knowledge_base_id: str, query: str, filename: str | None, limit: int):
    tokens = dict.fromkeys(tokenize(query).split())
    if not tokens:
        return []
    terms = " OR ".join('"' + token.replace('"', '""') + '"' for token in tokens)
    return (
        db.execute(
            text(
                "SELECT c.id FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.chunk_id "
                "JOIN documents d ON d.id = c.document_id "
                "WHERE chunks_fts MATCH :terms AND d.knowledge_base_id = :kb "
                "AND d.status = 'ready' AND d.deleted_at IS NULL "
                "AND (:filename IS NULL OR d.filename = :filename) "
                "ORDER BY bm25(chunks_fts), c.id LIMIT :limit"
            ),
            {"terms": terms, "kb": knowledge_base_id, "filename": filename, "limit": limit},
        )
        .scalars()
        .all()
    )
