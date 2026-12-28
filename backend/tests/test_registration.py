from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from sqlalchemy import func, select

from app.infrastructure.db.models import KnowledgeBase, Membership, User


def test_register_requires_valid_unique_username_and_creates_private_knowledge_base(scoped_app):
    client, runtime, owner_kb_id = scoped_app
    assert client.post("/api/auth/logout").status_code == 200
    invalid = client.post("/api/auth/register", json={"username": "  ", "password": "short"})
    assert invalid.status_code == 422
    assert {item["field"] for item in invalid.json()["other"]["details"]} == {
        "body.username",
        "body.password",
    }

    credentials = {"username": "  new-reader  ", "password": " test-password "}
    registered = client.post("/api/auth/register", json=credentials)
    assert registered.status_code == 201
    assert registered.json() == {
        "code": 0,
        "success": True,
        "data": None,
        "message": "注册成功，请登录。",
        "other": None,
    }
    assert client.get("/api/users/me").status_code == 401

    credentials["username"] = "new-reader"
    duplicate = client.post("/api/auth/register", json=credentials)
    assert duplicate.status_code == 409
    assert duplicate.json()["message"] == "用户名已存在。"

    login = client.post("/api/auth/login", json=credentials)
    assert login.status_code == 200
    account = login.json()["data"]
    assert account["username"] == "new-reader"
    kb = account["knowledge_bases"][0]
    assert account["knowledge_bases"] == [
        {
            "id": kb["id"],
            "name": "我的知识库",
            "role": "owner",
            "owner_name": "new-reader",
            "visibility": "private",
            "moderation_status": "active",
            "suspended_reason": None,
            "document_count": 0,
            "ready_count": 0,
        }
    ]
    assert kb["id"] != owner_kb_id
    with runtime.engine.connect() as db:
        assert [
            db.scalar(select(func.count()).select_from(model))
            for model in (User, KnowledgeBase, Membership)
        ] == [2, 2, 2]


def test_concurrent_registration_creates_one_account_and_knowledge_base(scoped_app):
    client, runtime, _ = scoped_app
    assert client.post("/api/auth/logout").status_code == 200
    start = Barrier(2)

    def register():
        start.wait(timeout=5)
        return client.post(
            "/api/auth/register", json={"username": "same-name", "password": "test-password"}
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(lambda _: register(), range(2))) == [201, 409]

    with runtime.engine.connect() as db:
        assert [
            db.scalar(select(func.count()).select_from(model))
            for model in (User, KnowledgeBase, Membership)
        ] == [2, 2, 2]
