from collections import defaultdict

from app.domain.access import Actor, require_role
from app.error_codes import ServiceError


def fuse_rankings(*rankings):
    scores = defaultdict(float)
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking, 1):
            scores[chunk_id] += 1 / (60 + rank)
    return sorted(scores, key=lambda chunk_id: (-scores[chunk_id], chunk_id))


class RetrievalService:
    def __init__(self, store, embeddings, chroma):
        self.store, self.embeddings, self.chroma = store, embeddings, chroma

    def files(self, actor: Actor, kb_id: str):
        with self.store.read() as db:
            require_role(db.role(kb_id, actor.user_id))
            return [
                {"id": doc.id, "filename": doc.filename, "status": doc.status}
                for doc in db.list_documents(kb_id)
                if not doc.deleted_at
            ]

    def search(self, actor: Actor, kb_id: str, query: str, filename=None, mode="hybrid", limit=5):
        candidate_count = limit * 4
        with self.store.read() as db:
            require_role(db.role(kb_id, actor.user_id))
            index_keys = db.ready_index_keys(kb_id, filename)
            if not index_keys:
                return []
            version = db.knowledge_base(kb_id).index_version
            sparse = db.lexical(kb_id, query, filename, candidate_count) if mode != "dense" else []
        dense = []
        if mode != "sparse":
            vector = self.embeddings.dense([query])[0]
            try:
                matches = self.chroma.search(kb_id, vector, index_keys, candidate_count, version)
            except ServiceError:
                with self.store.read() as db:
                    require_role(db.role(kb_id, actor.user_id))
                    active_version = db.knowledge_base(kb_id).index_version
                    if active_version == version:
                        raise
                    index_keys = db.ready_index_keys(kb_id, filename)
                    if not index_keys:
                        return []
                matches = self.chroma.search(kb_id, vector, index_keys, candidate_count, active_version)
            dense = [chunk_id for chunk_id, distance in matches if distance < 1]
        ranked = fuse_rankings(dense, sparse) if mode == "hybrid" else (dense or sparse)
        with self.store.read() as db:
            require_role(db.role(kb_id, actor.user_id))
            matches = db.excerpts(kb_id, filename, ranked)
            return [self.source(*matches[chunk_id]) for chunk_id in ranked if chunk_id in matches][
                :limit
            ]

    @staticmethod
    def source(chunk, doc):
        url = f"/api/documents/{doc.id}/download"
        if page := chunk.locator.get("page"):
            url += f"#page={page}"
        return {
            "chunk_id": chunk.id,
            "document_id": doc.id,
            "filename": doc.filename,
            "chunk_index": chunk.ordinal,
            "page": chunk.locator.get("page"),
            "locator": chunk.locator,
            "text": chunk.content,
            "source_url": url,
        }
