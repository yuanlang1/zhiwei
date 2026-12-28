from uuid import uuid4

import pymupdf
import pytest
from sqlalchemy import update

from app.error_codes import Code, ServiceError
from app.infrastructure.db.models import ProcessingJob
from tests.conftest import upload


def test_partial_failure_retry_restart_and_batch_scope(scoped_app, monkeypatch):
    client, runtime, kb_id = scoped_app
    alpha = upload(client, kb_id, "same.txt", b"alpha graph")
    beta = upload(client, kb_id, "same.txt", b"beta graph")
    broken = upload(client, kb_id, "bad.pdf", b"broken PDF")
    root = f"/api/knowledge-bases/{kb_id}/documents"
    result = client.post(root + "/index")
    assert result.status_code == 202
    assert {job["document_id"] for job in result.json()["data"]} == {alpha, beta, broken}
    untouched = upload(client, kb_id, "untouched.txt", b"later alpha")
    while runtime.processing.process_next():
        pass
    assert client.get(f"/api/documents/{untouched}").json()["data"]["status"] == "pending"
    assert client.get(f"/api/documents/{broken}").json()["data"]["status"] == "failed"
    assert client.get(f"/api/documents/{broken}").json()["data"]["job"]["error_message"]
    actor = runtime.identity.authenticate(client.cookies.get("zhiwei_session"))
    for mode in ("dense", "sparse", "hybrid"):
        found = runtime.retrieval.search(actor, kb_id, "alpha", "same.txt", mode=mode)
        assert found[0]["document_id"] == alpha
        assert all(item["document_id"] in (alpha, beta) for item in found)

    process_url = f"/api/documents/{untouched}/process"
    body = {"idempotency_key": str(uuid4())}
    request = client.post(process_url, json=body)
    assert request.status_code == 202
    assert client.post(process_url, json=body).json()["data"]["id"] == request.json()["data"]["id"]
    assert client.post(process_url).status_code == 409
    with runtime.sessions.begin() as db:
        db.execute(
            update(ProcessingJob)
            .where(ProcessingJob.document_id == untouched)
            .values(status="running")
        )
    runtime.processing.recover()
    put = runtime.chroma.put

    def partially_write(*args):
        put(*args)
        raise ServiceError(Code.VECTOR_SERVICE_UNAVAILABLE, "temporary test failure", status=503)

    monkeypatch.setattr(runtime.chroma, "put", partially_write)
    assert runtime.processing.process_next()
    assert client.get(f"/api/documents/{untouched}").json()["data"]["status"] == "failed"
    assert all(
        row["document_id"] != untouched for row in runtime.retrieval.search(actor, kb_id, "alpha")
    )
    monkeypatch.setattr(runtime.chroma, "put", put)
    retry = client.post(process_url).json()["data"]
    assert retry["attempt"] == 2
    assert runtime.processing.process_next()
    results = runtime.retrieval.search(actor, kb_id, "later alpha", "untouched.txt")
    assert len(results) == 1 and results[0]["document_id"] == untouched


def test_reprocess_keeps_published_pdf_and_checks_request_intent(scoped_app, monkeypatch):
    client, runtime, kb_id = scoped_app
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((36, 40), "alpha graph")
        doc = upload(client, kb_id, "notes.pdf", pdf.tobytes())
    path = f"/api/documents/{doc}"
    payload = {"idempotency_key": str(uuid4())}
    assert client.post(path + "/process", json=payload).status_code == 202
    assert runtime.processing.process_next()
    assert client.post(path + "/process", json=payload | {"reprocess": True}).status_code == 409
    assert client.post(path + "/process", json={"reprocess": True}).status_code == 202
    assert client.get(path).json()["data"]["reprocessing"]
    actor = runtime.identity.authenticate(client.cookies.get("zhiwei_session"))
    old = runtime.retrieval.search(actor, kb_id, "alpha", mode="dense")
    assert len(old) == 1
    dense = runtime.embeddings.dense

    def fail(_):
        raise ServiceError(Code.EMBEDDING_UNAVAILABLE, "temporary failure", status=503)

    monkeypatch.setattr(runtime.embeddings, "dense", fail)
    assert runtime.processing.process_next()
    monkeypatch.setattr(runtime.embeddings, "dense", dense)
    failed = client.get(path).json()["data"]
    assert failed["status"] == "ready" and failed["job"]["status"] == "failed"
    assert not failed["reprocessing"] and failed["vector_count"] == 1
    assert runtime.retrieval.search(actor, kb_id, "alpha", mode="dense") == old
    assert client.post(path + "/process", json={"reprocess": True}).status_code == 202
    assert runtime.processing.process_next()
    new = runtime.retrieval.search(actor, kb_id, "alpha", mode="dense")
    assert len(new) == 1 and new[0]["chunk_id"] != old[0]["chunk_id"]
    assert runtime.chroma.count(kb_id, None) == 1


def test_rebuild_isolated_and_preserves_old_index_on_interruption(scoped_app, monkeypatch):
    client, runtime, kb_id = scoped_app
    doc = upload(client, kb_id, body=b"alpha graph")
    assert client.post(f"/api/documents/{doc}/process").status_code == 202
    assert runtime.processing.process_next()
    other = runtime.identity.create_user("other", "isolated-test-password")
    runtime.chroma.put(other, "other-doc", ["other-chunk"], [[1.0, 0.0, 0.0, 0.0, 0.0]])
    dense = runtime.embeddings.dense

    def interrupted(_):
        assert runtime.chroma.count(kb_id, None) == 1
        raise KeyboardInterrupt

    monkeypatch.setattr(runtime.embeddings, "dense", interrupted)
    with pytest.raises(KeyboardInterrupt):
        runtime.processing.rebuild_index(kb_id)
    monkeypatch.setattr(runtime.embeddings, "dense", dense)
    assert runtime.chroma.count(kb_id, None) == 1
    assert runtime.processing.rebuild_index(kb_id) == 1
    with runtime.processing.store.read() as db:
        assert db.knowledge_base(other).index_version is None
        version = db.knowledge_base(kb_id).index_version
    assert version and runtime.chroma.count(kb_id, version) == 1
    assert runtime.chroma.count(other, None) == 1
    actor = runtime.identity.authenticate(client.cookies.get("zhiwei_session"))
    assert runtime.retrieval.search(actor, kb_id, "alpha", mode="dense")[0]["document_id"] == doc
