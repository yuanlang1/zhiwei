from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.domain.access import Actor
from app.error_codes import ServiceError
from tests.conftest import upload

ROOT = "/api/admin"
PASSWORD = "fixture-password"


def login(client, name, password=PASSWORD):
    return client.post("/api/auth/login", json={"username": name, "password": password})


@pytest.fixture
def admin(scoped_app):
    client, runtime, _ = scoped_app
    runtime.identity.create_user("manager", PASSWORD, system_role="admin")
    manager = TestClient(client.app, headers={"Origin": "http://localhost:3000"})
    assert login(manager, "manager").json()["data"]["system_role"] == "admin"
    yield manager
    manager.close()


def test_role_boundary_and_audit(scoped_app, admin):
    client, runtime, _ = scoped_app
    owner = client.get("/api/users/me").json()["data"]
    assert owner["system_role"] == "user"
    for path in ("overview", "health", "users", "knowledge-bases", "documents", "jobs", "logs"):
        assert client.get(f"{ROOT}/{path}").status_code == 403
        assert admin.get(f"{ROOT}/{path}").status_code == 200
    services = admin.get(ROOT + "/health").json()["data"]
    assert services == {"fastapi": True, "sqlite": True, "worker": False, "chroma": True}
    with runtime.worker_lock():
        assert admin.get(ROOT + "/health").json()["data"]["worker"] is True
    uid = admin.get("/api/users/me").json()["data"]["id"]
    me = f"{ROOT}/users/{uid}"
    assert admin.patch(me + "/status", json={"status": "disabled"}).status_code == 409
    assert admin.patch(me + "/role", json={"system_role": "user"}).status_code == 409
    target = f"{ROOT}/users/{owner['id']}"
    assert client.patch(target + "/role", json={"system_role": "admin"}).status_code == 403
    assert admin.patch(target + "/role", json={"system_role": "admin"}).status_code == 200
    assert client.get(ROOT + "/overview").status_code == 200
    assert admin.patch(target + "/role", json={"system_role": "user"}).status_code == 200
    assert client.get(ROOT + "/overview").status_code == 403
    rows = admin.get(ROOT + "/logs").json()["data"]["items"]
    assert {r["result"] for r in rows} == {"success", "failed"}
    assert all(r["admin_name"] == "manager" for r in rows)
    assert admin.get(ROOT + "/users?limit=1").json()["data"]["total"] == 2
    assert admin.get(ROOT + "/users?q=owner&role=user").json()["data"]["total"] == 1
    assert (
        client.post(
            "/api/auth/register",
            json={"username": "unsafe", "password": PASSWORD, "system_role": "admin"},
        ).status_code
        == 422
    )


def test_reset_revokes_existing_sessions_and_requires_password_change(scoped_app, admin):
    client, _, _ = scoped_app
    uid = client.get("/api/users/me").json()["data"]["id"]
    res = admin.post(f"{ROOT}/users/{uid}/reset-password")
    temporary = res.json()["data"]["temporary_password"]
    assert client.get("/api/users/me").status_code == 401
    assert login(client, "owner", "test-owner-password").status_code == 401
    account = login(client, "owner", temporary).json()["data"]
    assert account["must_change_password"] and not account["knowledge_bases"]
    assert client.get("/api/knowledge-bases").status_code == 403
    change = "/api/auth/change-password"
    assert client.post(change, json={"password": temporary}).status_code == 400
    assert client.post(change, json={"password": "updated-password"}).status_code == 200
    assert client.get("/api/users/me").status_code == 401
    assert (
        login(client, "owner", "updated-password").json()["data"]["must_change_password"] is False
    )
    for path in ("/users", f"/users/{uid}", "/logs"):
        data = admin.get(ROOT + path).text
        assert temporary not in data and "password_hash" not in data


def test_moderation_private_files_and_disable(scoped_app, admin):
    client, runtime, kb_id = scoped_app
    kb = f"/api/knowledge-bases/{kb_id}"
    doc = upload(client, kb_id, "secret.txt", b"private content")
    assert admin.get(f"/api/documents/{doc}/download").status_code == 404
    assert "secret.txt" not in admin.get(ROOT + "/documents").text
    assert admin.get(ROOT + "/documents?q=secret").json()["data"]["total"] == 0
    assert client.patch(kb, json={"visibility": "public"}).status_code == 200
    assert "secret.txt" in admin.get(ROOT + "/documents").text
    conv = client.post(kb + "/conversations", json={}).json()["data"]["id"]
    assert admin.get(f"/api/conversations/{conv}/messages").status_code == 404
    status = f"{ROOT}/knowledge-bases/{kb_id}/status"
    assert (
        admin.patch(status, json={"status": "suspended", "reason": "未经授权的分享"}).status_code
        == 200
    )
    assert admin.get(f"/api/documents/{doc}/download").status_code == 404
    assert client.get(kb).json()["data"]["suspended_reason"] == "未经授权的分享"
    assert client.patch(kb, json={"visibility": "public"}).status_code == 403
    assert admin.patch(status, json={"status": "active"}).status_code == 200
    assert client.get(kb).json()["data"]["visibility"] == "private"
    assert client.patch(kb, json={"visibility": "public"}).status_code == 200
    uid = client.get("/api/users/me").json()["data"]["id"]
    url = f"{ROOT}/users/{uid}/status"
    assert admin.patch(url, json={"status": "disabled"}).status_code == 200
    assert client.get(kb).status_code == 401
    assert admin.get(kb).status_code == 404
    stale = Actor(uid, "owner")
    with pytest.raises(ServiceError, match="请登录"):
        runtime.identity.create_knowledge_base(stale, "迟到的请求", "public")
    with pytest.raises(ServiceError, match="请登录"):
        runtime.identity.update_knowledge_base(stale, kb_id, {"visibility": "public"})
    assert login(client, "owner", "test-owner-password").status_code == 401
    assert admin.patch(url, json={"status": "active"}).status_code == 200
    assert client.get(kb).status_code == 401
    assert login(client, "owner", "test-owner-password").status_code == 200
    assert client.get(kb).json()["data"]["visibility"] == "private"


def test_failed_task_retry_and_overview(scoped_app, admin):
    client, runtime, kb_id = scoped_app
    doc = upload(client, kb_id, "private.pdf", b"damaged")
    task = client.post(f"/api/documents/{doc}/process").json()["data"]["id"]
    retry = f"{ROOT}/jobs/{task}/retry"
    assert admin.post(retry).status_code == 409
    assert runtime.processing.process_next()
    result = admin.get(ROOT + "/jobs?status=failed")
    assert "private.pdf" not in result.text
    assert result.json()["data"]["items"][0]["can_retry"]
    assert result.json()["data"]["items"][0]["uploader_name"] == "owner"
    assert client.post(retry).status_code == 403
    assert admin.post(retry).status_code == 202
    assert admin.post(retry).status_code == 409
    conv = client.post(f"/api/knowledge-bases/{kb_id}/conversations", json={}).json()["data"]["id"]
    client.post(
        f"/api/conversations/{conv}/messages",
        json={"question": "文件清单", "client_request_id": str(uuid4())},
    )
    overview = admin.get(ROOT + "/overview").json()["data"]
    assert overview["documents"] == 1 and overview["queued"] == 1
    assert overview["answers"] == 1 and overview["trend"][-1]["count"] == 1
    assert len(overview["trend"]) == 7
