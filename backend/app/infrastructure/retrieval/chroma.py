from functools import cached_property

import chromadb
from chromadb.errors import ChromaError, NotFoundError
from filelock import FileLock
from httpx import HTTPError, get

from app.error_codes import Code, ServiceError


class ChromaIndex:
    def __init__(self, settings, client=None):
        self.settings = settings
        self._client = client

    @cached_property
    def client(self):
        return self._client or chromadb.HttpClient(
            host=self.settings.chroma_host, port=self.settings.chroma_port
        )

    def healthy(self):
        try:
            if self._client is not None:
                return self.client.heartbeat() > 0
            url = f"http://{self.settings.chroma_host}:{self.settings.chroma_port}/api/v2/heartbeat"
            return get(url, timeout=2, trust_env=False).is_success
        except (ChromaError, HTTPError, ValueError):
            return False

    def lock(self, knowledge_base_id, timeout=-1):
        return FileLock(self.settings.data_dir / f"index-{knowledge_base_id}.lock", timeout=timeout)

    def _name(self, knowledge_base_id, version=None):
        return f"kb-{knowledge_base_id}-{version or self.settings.chroma_index_version}"

    def create(self, knowledge_base_id, version):
        try:
            return self.client.get_or_create_collection(
                name=self._name(knowledge_base_id, version),
                embedding_function=None,
                configuration={"hnsw": {"space": "cosine"}},
            )
        except (ChromaError, HTTPError, ValueError) as exc:
            raise self.unavailable() from exc

    def count(self, knowledge_base_id, version):
        try:
            return self.client.get_collection(
                self._name(knowledge_base_id, version), embedding_function=None
            ).count()
        except (ChromaError, HTTPError, ValueError) as exc:
            raise self.unavailable() from exc

    def drop(self, knowledge_base_id, version):
        try:
            self.client.delete_collection(self._name(knowledge_base_id, version))
        except NotFoundError:
            return
        except (ChromaError, HTTPError, ValueError) as exc:
            raise self.unavailable() from exc

    def put(self, knowledge_base_id, index_key, chunk_ids, vectors, version=None):
        collection = self.create(knowledge_base_id, version)
        try:
            collection.upsert(
                ids=chunk_ids,
                embeddings=vectors,
                # Keep the existing metadata field so deployed vectors still match.
                metadatas=[{"document_id": index_key}] * len(chunk_ids),
            )
        except (ChromaError, HTTPError, ValueError) as exc:
            raise self.unavailable() from exc

    def search(self, knowledge_base_id, query_vector, index_keys, limit, version=None):
        try:
            collection = self.client.get_collection(
                self._name(knowledge_base_id, version), embedding_function=None
            )
            result = collection.query(
                query_embeddings=[query_vector],
                where={"document_id": {"$in": index_keys}},
                n_results=limit,
                include=["distances"],
            )
            return list(zip(result["ids"][0], result["distances"][0], strict=True))
        except (ChromaError, HTTPError, ValueError) as exc:
            raise self.unavailable() from exc

    def delete(self, knowledge_base_id, index_key, version=None):
        try:
            collection = self.client.get_collection(
                self._name(knowledge_base_id, version), embedding_function=None
            )
            collection.delete(where={"document_id": index_key})
        except NotFoundError:
            return
        except (ChromaError, HTTPError, ValueError) as exc:
            raise self.unavailable() from exc

    @staticmethod
    def unavailable():
        return ServiceError(Code.VECTOR_SERVICE_UNAVAILABLE, "向量服务暂时不可用。", status=503)
