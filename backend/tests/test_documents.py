from uuid import uuid4

from app.api.resp import ServiceResponse
from tests.conftest import upload


def test_mixed_upload_duplicate_utf8_content_and_validation(scoped_app):
    client, _, kb_id = scoped_app
    root = f"/api/knowledge-bases/{kb_id}/documents"
    first = upload(client, kb_id, "notes.txt", b"alpha")
    result = client.post(
        root,
        files=[
            ("files", ("duplicate.txt", b"alpha")),
            ("files", ("notes.txt", b"beta")),
            ("files", ("empty.txt", b"")),
            ("files", ("invalid.txt", b"\xff")),
            ("files", ("not-supported.docx", b"not accepted")),
        ],
    )
    assert result.status_code == 207
    data = result.json()["data"]
    assert data["accepted"][0]["existing_document_id"] == first
    assert len(data["accepted"]) == 2 and len(data["rejected"]) == 3
    assert len(client.get(root).json()["data"]) == 2
    assert client.post(root).status_code == 400
    assert client.post(root, files={"files": ("bad.exe", b"data")}).status_code == 415
    assert client.post(root, files=[("files", ("a.txt", b"x"))] * 21).status_code == 400
    invalid = client.post(root + "/batch-delete", json={"document_ids": ["invalid"]})
    assert invalid.status_code == 422 and not invalid.json()["success"]


def test_delete_failure_hides_file_and_can_retry(scoped_app, monkeypatch):
    client, runtime, kb_id = scoped_app
    document_id = upload(client, kb_id)
    source = f"/api/documents/{document_id}"
    assert client.post(source + "/process").status_code == 202
    assert runtime.processing.process_next()
    endpoint = f"/api/knowledge-bases/{kb_id}/documents/batch-delete"
    payload = {"document_ids": [document_id, document_id, str(uuid4())]}
    delete = runtime.chroma.delete

    def fail(*args):
        from app.error_codes import Code, ServiceError

        raise ServiceError(Code.VECTOR_SERVICE_UNAVAILABLE, "temporary failure", status=503)

    monkeypatch.setattr(runtime.chroma, "delete", fail)
    result = client.post(endpoint, json=payload).json()["data"]
    assert [row["outcome"] for row in result] == ["failed", "not_found"]
    assert client.get(source + "/download").status_code == 404
    monkeypatch.setattr(runtime.chroma, "delete", delete)
    result = client.post(endpoint, json=payload).json()["data"]
    assert [row["outcome"] for row in result] == ["deleted", "not_found"]


def test_service_response_helpers():
    response = ServiceResponse.build_success_response({"value": 1}, "完成")
    assert response.is_success() and response.has_data() and response.has_message()
    response.put_extra("key", "value")
    assert response.has_extra_key("key") and response.get_extra("key") == "value"
    assert response.remove_extra("key") == "value"
    response.clear_extra()
    assert not response.has_extra()
    assert ServiceResponse.build_error_response(1, "错误").is_error()
