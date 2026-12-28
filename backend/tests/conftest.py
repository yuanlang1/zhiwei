from math import hypot

import chromadb
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.infrastructure.db.migrate import upgrade
from app.main import create_app
from app.runtime import Runtime


class ControlledEmbeddings:
    def close(self):
        pass

    def dense(self, texts):
        vectors = []
        for text in texts:
            values = [
                float(text.lower().count(word)) for word in ("alpha", "beta", "graph", "知识库")
            ]
            values.append(0.1)
            norm = hypot(*values)
            vectors.append([value / norm for value in values])
        return vectors


@pytest.fixture
def scoped_app(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path)
    runtime = Runtime(
        settings, client=chromadb.EphemeralClient(), embeddings=ControlledEmbeddings()
    )
    upgrade(runtime.engine)
    kb_id = runtime.identity.create_user("owner", "test-owner-password")
    with TestClient(
        create_app(settings, runtime), headers={"Origin": "http://localhost:3000"}
    ) as client:
        assert (
            client.post(
                "/api/auth/login",
                json={
                    "username": "owner",
                    "password": "test-owner-password",
                },
            ).status_code
            == 200
        )
        yield client, runtime, kb_id


def upload(client, kb_id, name="notes.md", body=b"alpha graph explanation"):
    response = client.post(f"/api/knowledge-bases/{kb_id}/documents", files={"files": (name, body)})
    assert response.status_code == 207, response.text
    return response.json()["data"]["accepted"][0]["document_id"]
