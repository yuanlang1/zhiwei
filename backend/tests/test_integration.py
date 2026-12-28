import os

import pytest

from app.config import Settings
from app.infrastructure.embedding import Embeddings
from app.infrastructure.retrieval.chroma import ChromaIndex


@pytest.mark.integration
@pytest.mark.skipif(not os.getenv("TEST_CHROMA_PORT"), reason="Set TEST_CHROMA_PORT")
def test_real_chroma_http_upsert_scopes_queries_and_deletes():
    from uuid import uuid4

    settings = Settings(_env_file=None, chroma_port=int(os.environ["TEST_CHROMA_PORT"]))
    index = ChromaIndex(settings)
    kb, other = str(uuid4()), str(uuid4())
    try:
        index.put(kb, "a", ["first"], [[1.0, 0.0]])
        index.put(kb, "b", ["second"], [[0.0, 1.0]])
        index.put(other, "a", ["other"], [[1.0, 0.0]])
        index.put(kb, "a", ["first"], [[1.0, 0.0]])
        assert [item[0] for item in index.search(kb, [1.0, 0.0], ["a"], 5)] == ["first"]
        index.delete(kb, "a")
        assert index.search(kb, [1.0, 0.0], ["a"], 5) == []
        assert [item[0] for item in index.search(other, [1.0, 0.0], ["a"], 5)] == ["other"]
    finally:
        index.client.delete_collection(index._name(kb))
        index.client.delete_collection(index._name(other))


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("RUN_DASHSCOPE_TESTS") != "1", reason="Set RUN_DASHSCOPE_TESTS=1")
def test_real_dashscope_embedding_dimensions_and_normalization():
    from math import hypot

    embedding = Embeddings(Settings())
    try:
        result = embedding.dense(["知识库", "vector search"])
        assert len(result) == 2
        assert all(len(row) == 1024 and abs(hypot(*row) - 1) < 1e-6 for row in result)
    finally:
        embedding.close()
