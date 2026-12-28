from uuid import uuid4

import chromadb
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage

from app.agent import graph as agent_graph
from app.config import Settings
from app.infrastructure.db.migrate import upgrade
from app.main import create_app
from app.runtime import Runtime
from tests.conftest import ControlledEmbeddings
from tests.test_parsing import make_pdf


def test_document_visibility_and_retrieval_change_with_sharing(tmp_path):
    settings = Settings(_env_file=None, data_dir=tmp_path)
    runtime = Runtime(
        settings, client=chromadb.EphemeralClient(), embeddings=ControlledEmbeddings()
    )
    upgrade(runtime.engine)
    owner_kb = runtime.identity.create_user("owner", "test-owner-password")
    reader_kb = runtime.identity.create_user("reader", "test-reader-password")
    app = create_app(settings, runtime)
    origin = {"Origin": "http://localhost:3000"}
    with TestClient(app, headers=origin) as owner:
        reader = TestClient(app, headers=origin)
        assert reader.get("/api/users/me").status_code == 401
        for client, username in ((owner, "owner"), (reader, "reader")):
            login = client.post(
                "/api/auth/login",
                json={
                    "username": username,
                    "password": f"test-{username}-password",
                },
            )
            assert login.status_code == 200, login.text
        root = f"/api/knowledge-bases/{owner_kb}"
        upload = owner.post(
            root + "/documents",
            files={
                "files": ("a.txt", "知识库可以问答".encode(), "text/plain"),
            },
        )
        assert upload.status_code == 207, upload.text
        doc = upload.json()["data"]["accepted"][0]["document_id"]
        path = f"/api/documents/{doc}"
        assert owner.post(path + "/process").status_code == 202
        assert runtime.processing.process_next()
        assert owner.get(path).json()["data"]["status"] == "ready"
        assert reader.get(path + "/download").status_code == 404
        other = reader.post(
            f"/api/knowledge-bases/{reader_kb}/documents",
            files={"files": ("a.txt", "另一份知识库资料".encode())},
        ).json()["data"]["accepted"][0]["document_id"]
        assert reader.post(f"/api/documents/{other}/process").status_code == 202
        assert runtime.processing.process_next()
        assert owner.get(f"/api/documents/{other}/download").status_code == 404
        assert owner.patch(root, json={"visibility": "public"}).status_code == 200
        assert reader.get(path + "/download").status_code == 200
        assert reader.post(path + "/process").status_code == 403
        actor = runtime.identity.authenticate(reader.cookies.get("zhiwei_session"))
        for mode in ("dense", "sparse", "hybrid"):
            matches = runtime.retrieval.search(actor, owner_kb, "知识库", mode=mode)
            assert [hit["document_id"] for hit in matches] == [doc]
        assert owner.patch(root, json={"visibility": "private"}).status_code == 200
        assert reader.get(path + "/download").status_code == 404
        assert owner.post("/api/auth/logout").status_code == 200
        assert owner.get(path + "/download").status_code == 401
        reader.close()


def test_chat_persists_verified_citations_and_restricts_private_threads(tmp_path, monkeypatch):
    class ScriptedModel:
        def bind_tools(self, tools, **options):
            return self

        async def ainvoke(self, messages, config):
            if isinstance(messages[-1], ToolMessage):
                return AIMessage(content="这是测试资料 [1]，无效编号 [99]。")
            return AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "read_file",
                        "id": "read-one",
                        "args": {"query": "alpha"},
                    }
                ],
            )

    monkeypatch.setattr(agent_graph, "get_model", ScriptedModel)
    settings = Settings(_env_file=None, data_dir=tmp_path)
    runtime = Runtime(
        settings, client=chromadb.EphemeralClient(), embeddings=ControlledEmbeddings()
    )
    upgrade(runtime.engine)
    kb_id = runtime.identity.create_user("owner", "test-owner-password")
    runtime.identity.create_user("reader", "test-reader-password")
    app = create_app(settings, runtime)
    origin = {"Origin": "http://localhost:3000"}
    pdf = tmp_path / "source.pdf"
    make_pdf(pdf, ["", "alpha introduced a method"])
    current_parser = runtime.processing.parse_chunks
    legacy_excerpt = "alpha intro-\nduced a method"
    monkeypatch.setattr(
        runtime.processing, "parse_chunks", lambda *_: [{"page": 2, "text": legacy_excerpt}]
    )
    with TestClient(app, headers=origin) as owner:
        owner.post("/api/auth/login", json={"username": "owner", "password": "test-owner-password"})
        reader = TestClient(app, headers=origin)
        reader.post(
            "/api/auth/login", json={"username": "reader", "password": "test-reader-password"}
        )
        root = f"/api/knowledge-bases/{kb_id}"
        assert owner.patch(root, json={"visibility": "public"}).status_code == 200
        document = owner.post(
            root + "/documents",
            files={
                "files": (pdf.name, pdf.read_bytes(), "application/pdf"),
            },
        ).json()["data"]["accepted"][0]["document_id"]
        assert owner.post(f"/api/documents/{document}/process").status_code == 202
        assert runtime.processing.process_next()
        convo = owner.post(root + "/conversations", json={"title": "证据"}).json()["data"]["id"]
        path = f"/api/conversations/{convo}"
        assert reader.get(path + "/messages").status_code == 404
        body = {"question": "alpha", "client_request_id": str(uuid4())}
        assert reader.post(path + "/messages/stream", json=body).status_code == 404
        result = owner.post(path + "/messages", json=body)
        assert result.status_code == 201, result.text
        answer = result.json()["data"]
        original_citation = answer["citations"][0]
        assert original_citation["excerpt"] == legacy_excerpt
        assert original_citation["source_url"] == f"/api/documents/{document}/download#page=2"
        assert "[99]" not in answer["answer"]
        replay = owner.post(path + "/messages/stream", json=body)
        assert "event: answer" in replay.text and answer["answer_message_id"] in replay.text
        assert len(owner.get(path + "/messages").json()["data"]) == 2
        assert reader.get(root + "/conversations").json()["data"]["items"] == []
        assert legacy_excerpt in owner.get(path + "/export").text
        citation_url = f"/api/messages/{answer['answer_message_id']}/citations"
        reader_id = reader.post(root + "/conversations", json={}).json()["data"]["id"]
        private_path = f"/api/conversations/{reader_id}"
        shared_answer = reader.post(private_path + "/messages", json=body).json()["data"]
        reader_sources = f"/api/messages/{shared_answer['answer_message_id']}/citations"
        assert reader.get(reader_sources).json()["data"][0]["excerpt"] == legacy_excerpt
        for url in (private_path + "/messages", private_path + "/export", reader_sources):
            assert owner.get(url).status_code == 404
        assert owner.patch(root, json={"visibility": "private"}).status_code == 200
        for url in (private_path + "/messages", private_path + "/export", reader_sources):
            assert reader.get(url).status_code == 404
        assert reader.post(private_path + "/messages/stream", json=body).status_code == 404
        assert owner.patch(root, json={"visibility": "public"}).status_code == 200
        assert len(reader.get(private_path + "/messages").json()["data"]) == 2
        process_url = f"/api/documents/{document}/process"
        monkeypatch.setattr(runtime.processing, "parse_chunks", current_parser)
        assert owner.post(root + "/documents/index").json()["data"] == []
        assert owner.post(process_url).status_code == 409
        assert owner.post(process_url, json={"reprocess": True}).status_code == 202
        assert runtime.processing.process_next()
        assert owner.get(f"/api/documents/{document}").json()["data"]["vector_count"] == 1
        assert owner.get(citation_url).json()["data"] == [original_citation]
        assert owner.get(original_citation["source_url"]).content == pdf.read_bytes()
        refreshed = owner.post(path + "/messages", json={**body, "client_request_id": str(uuid4())})
        assert refreshed.json()["data"]["citations"][0]["excerpt"] == "alpha introduced a method"
        assert (
            owner.post(
                root + "/documents/batch-delete",
                json={
                    "document_ids": [document],
                },
            ).json()["data"][0]["outcome"]
            == "deleted"
        )
        citations = owner.get(citation_url).json()["data"]
        assert citations[0]["source_status"] == "unavailable"
        assert citations[0]["excerpt"] == legacy_excerpt
        assert reader.get(citation_url).status_code == 404
        cookie = owner.cookies.get("zhiwei_session")
        reader.close()
    reopened = Runtime(settings)
    with TestClient(create_app(settings, reopened), cookies={"zhiwei_session": cookie}) as owner:
        assert owner.get(citation_url).json()["data"][0]["source_status"] == "unavailable"
        assert len(owner.get(path + "/messages").json()["data"]) == 4
