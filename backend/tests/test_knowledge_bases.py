from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.config import BACKEND_ROOT
from app.infrastructure.db.migrate import upgrade
from app.infrastructure.db.models import Conversation, Document, Membership
from app.infrastructure.db.session import database_engine
from tests.conftest import upload

ROOT = "/api/knowledge-bases"


def test_owner_can_manage_multiple_independent_libraries(scoped_app):
    client, runtime, default_id = scoped_app
    for name in ("  ", "a" * 101):
        assert client.post(ROOT, json={"name": name}).status_code == 422
    assert client.post(ROOT, json={"name": "论文", "visibility": "team"}).status_code == 422
    response = client.post(ROOT, json={"name": " 论文 "})
    assert response.status_code == 201
    paper = response.json()["data"]
    assert paper["visibility"] == "private" and paper["name"] == "论文"
    assert client.post(ROOT, json={"name": "论文"}).status_code == 409
    report = client.post(ROOT, json={"name": "报告", "visibility": "public"}).json()["data"]
    assert report["visibility"] == "public"
    path = f"{ROOT}/{paper['id']}"
    assert client.patch(path, json={"name": "报告"}).status_code == 409
    for body in ({}, {"visibility": "invalid"}, {"name": " "}, {"owner_id": default_id}):
        assert client.patch(path, json=body).status_code == 422
    assert client.patch(path, json={"name": "我的论文"}).json()["data"]["name"] == "我的论文"
    other = upload(client, report["id"])
    doc = upload(client, paper["id"])
    assert other != doc
    assert client.get(path).json()["data"]["document_count"] == 1
    assert client.post(f"/api/documents/{doc}/process").status_code == 202
    assert client.delete(path).status_code == 409
    assert runtime.processing.process_next()
    assert client.get(path).json()["data"]["ready_count"] == 1
    assert client.get(f"{ROOT}/{report['id']}").json()["data"]["ready_count"] == 0
    assert client.get(f"{ROOT}/{default_id}").json()["data"]["document_count"] == 0
    thread = client.post(path + "/conversations", json={}).json()["data"]["id"]
    messages = f"/api/conversations/{thread}/messages"
    assert client.get(messages, params={"kb_id": paper["id"]}).status_code == 200
    assert client.get(messages, params={"kb_id": report["id"]}).status_code == 404
    with runtime.sessions() as db:
        original = runtime.settings.uploads_dir / db.get(Document, doc).stored_name
    assert original.exists()
    assert client.delete(path).status_code == 200
    assert not original.exists()
    assert client.get(path).status_code == 404
    assert client.get(f"/api/documents/{doc}/download").status_code == 404
    assert client.get(f"/api/documents/{other}/download").status_code == 200
    assert client.get(f"/api/conversations/{thread}/messages").status_code == 404
    assert len(client.get(ROOT).json()["data"]) == 2
    assert client.post(ROOT, json={"name": "我的论文"}).status_code == 201
    assert not any(paper["id"] in item.name for item in runtime.chroma.client.list_collections())
    with runtime.sessions() as db:
        assert db.scalar(text("SELECT count(*) FROM chunks_fts")) == 0
        assert db.get(Conversation, thread) is not None


def test_public_is_read_only_even_for_former_editors_and_future_users(scoped_app):
    owner, runtime, kb_id = scoped_app
    path = f"{ROOT}/{kb_id}"
    doc = upload(owner, kb_id)
    assert (
        owner.put(path + "/members", json={"username": "reader", "role": "editor"}).status_code
        == 404
    )
    assert owner.patch(path, json={"visibility": "public"}).status_code == 200
    reader = TestClient(owner.app, headers={"Origin": "http://localhost:3000"})
    assert reader.get(path).status_code == 401
    credentials = {"username": "reader", "password": "reader-password"}
    assert reader.post("/api/auth/register", json=credentials).status_code == 201
    account = reader.post("/api/auth/login", json=credentials).json()["data"]
    mine, shared = account["knowledge_bases"]
    assert mine["role"] == "owner"
    assert shared["role"] == "viewer" and shared["owner_name"] == "owner"
    assert reader.get(path).json()["data"] == shared
    thread = reader.post(path + "/conversations", json={}).json()["data"]["id"]
    empty = reader.post(
        f"/api/conversations/{thread}/messages",
        json={"question": "有哪些研究结论？", "client_request_id": str(uuid4())},
    )
    assert empty.status_code == 422 and "创建者" in empty.json()["message"]
    with runtime.sessions.begin() as db:
        assert (
            db.scalar(select(Membership).filter_by(knowledge_base_id=kb_id, user_id=account["id"]))
            is None
        )
        db.add(Membership(knowledge_base_id=kb_id, user_id=account["id"], role="editor"))
    assert reader.patch(path, json={"visibility": "private"}).status_code == 403
    assert reader.delete(path).status_code == 403
    assert reader.post(path + "/documents", files={"files": ("a.txt", b"x")}).status_code == 403
    assert reader.post(path + "/documents/index").status_code == 403
    assert reader.post(f"/api/documents/{doc}/process").status_code == 403
    assert (
        reader.post(path + "/documents/batch-delete", json={"document_ids": [doc]}).status_code
        == 403
    )
    assert owner.patch(path, json={"visibility": "private"}).status_code == 200
    assert reader.get(ROOT).json()["data"] == [mine]
    assert reader.get(path).status_code == 404
    assert reader.get(path + "/documents").status_code == 404
    assert reader.post(path + "/conversations", json={}).status_code == 404
    assert reader.patch(path, json={"visibility": "public"}).status_code == 404
    reader.close()


def test_withdrawing_access_during_an_answer_suppresses_the_result(scoped_app, monkeypatch):
    client, runtime, kb_id = scoped_app
    owner = runtime.identity.authenticate(client.cookies.get("zhiwei_session"))
    path = f"{ROOT}/{kb_id}"
    assert client.patch(path, json={"visibility": "public"}).status_code == 200
    upload(client, kb_id, "private-after-revocation.txt")
    runtime.identity.create_user("reader", "reader-password")
    client.post("/api/auth/login", json={"username": "reader", "password": "reader-password"})
    thread = client.post(path + "/conversations", json={}).json()["data"]["id"]
    files = runtime.retrieval.files

    def revoke_after_retrieving(actor, library_id):
        result = files(actor, library_id)
        runtime.identity.update_knowledge_base(owner, library_id, {"visibility": "private"})
        return result

    monkeypatch.setattr(runtime.retrieval, "files", revoke_after_retrieving)
    response = client.post(
        f"/api/conversations/{thread}/messages/stream",
        json={"question": "文件清单", "client_request_id": str(uuid4())},
    )
    assert "event: error" in response.text and "private-after-revocation.txt" not in response.text
    assert client.get(f"/api/conversations/{thread}/messages").status_code == 404


def test_library_delete_can_resume_after_index_cleanup_fails(scoped_app, monkeypatch):
    client, runtime, kb_id = scoped_app
    path = f"{ROOT}/{kb_id}"
    doc = upload(client, kb_id)
    assert client.post(f"/api/documents/{doc}/process").status_code == 202
    assert runtime.processing.process_next()
    assert client.patch(path, json={"visibility": "public"}).status_code == 200

    def unavailable(*args):
        raise runtime.chroma.unavailable()

    with monkeypatch.context() as patch:
        patch.setattr(runtime.chroma, "drop", unavailable)
        assert client.delete(path).status_code == 503
    assert client.get(path).json()["data"]["visibility"] == "private"
    assert client.get(f"/api/documents/{doc}/download").status_code == 404
    assert client.delete(path).status_code == 200
    assert client.get(ROOT).json()["data"] == []
    assert client.post(ROOT, json={"name": "我的知识库"}).status_code == 201


def test_upgrade_requires_explicit_publication_only_once(tmp_path):
    engine = database_engine(tmp_path / "migration.sqlite3")
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with engine.begin() as db:
        config.attributes["connection"] = db
        command.upgrade(config, "0002_index_publication")
        db.exec_driver_sql("INSERT INTO users VALUES ('u', 'owner', 'hash', 'active', '2026')")
        db.exec_driver_sql(
            "INSERT INTO knowledge_bases VALUES ('k', 'u', '旧库', 'public', '2026', 'v')"
        )
        db.exec_driver_sql(
            "INSERT INTO conversations VALUES ('c', 'k', 'u', 't', '已有记录', '2026', '2026')"
        )
    upgrade(engine)
    with engine.begin() as db:
        assert db.exec_driver_sql(
            "SELECT name,visibility,index_version,deleted_at FROM knowledge_bases"
        ).one() == ("旧库", "private", "v", None)
        assert db.exec_driver_sql("SELECT title FROM conversations").scalar() == "已有记录"
        assert not db.exec_driver_sql("PRAGMA foreign_key_check").all()
        db.exec_driver_sql("UPDATE knowledge_bases SET visibility = 'public'")
    upgrade(engine)
    with engine.connect() as db:
        assert db.exec_driver_sql("SELECT visibility FROM knowledge_bases").scalar() == "public"
    engine.dispose()
