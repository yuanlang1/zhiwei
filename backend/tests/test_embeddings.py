import json
import math

import httpx2
import pytest
from openai import OpenAI
from pydantic import ValidationError

from app.config import Settings
from app.error_codes import ServiceError
from app.infrastructure import embedding as embedding_module
from app.infrastructure.embedding import Embeddings


def vector(value=1.0):
    return [value] + [0.0] * 1022 + [2.0]


def response(items):
    return httpx2.Response(
        200,
        headers={"content-type": "application/json"},
        content=json.dumps(
            {"object": "list", "model": "qwen3.7-text-embedding-flash", "data": items}
        ).encode(),
    )


@pytest.fixture
def make_embeddings(monkeypatch, tmp_path):
    clients = []

    def make(handler, **overrides):
        def factory(**kwargs):
            client = OpenAI(
                **kwargs, http_client=httpx2.Client(transport=httpx2.MockTransport(handler))
            )
            clients.append(client)
            return client

        monkeypatch.setattr(embedding_module, "OpenAI", factory)
        settings = Settings(
            _env_file=None,
            data_dir=tmp_path,
            embedding_api_key="test-only-key",
            embedding_batch_size=2,
            **overrides,
        )
        return Embeddings(settings)

    yield make
    for client in clients:
        client.close()


def test_batches_order_normalization_and_query_use_same_model(make_embeddings):
    requests = []

    def handler(request):
        payload = json.loads(request.content)
        requests.append(payload)
        assert str(request.url) == "https://dashscope.aliyuncs.com/compatible-mode/v1/embeddings"
        assert request.headers["authorization"] == "Bearer test-only-key"
        assert payload["model"] == "qwen3.7-text-embedding-flash"
        assert payload["encoding_format"] == "float" and "dimensions" not in payload
        return response(
            [
                {"index": i, "embedding": vector(i + 1)}
                for i in reversed(range(len(payload["input"])))
            ]
        )

    embeddings = make_embeddings(handler)
    assert embeddings.dense([]) == [] and not requests
    texts = ["中文原始文本，不做分词。", "second", "third"]
    values = embeddings.dense(texts)
    assert [item["input"] for item in requests] == [texts[:2], texts[2:]]
    assert values[0][0] == pytest.approx(1 / math.sqrt(5))
    assert values[1][0] == pytest.approx(1 / math.sqrt(2))
    assert all(len(item) == 1024 and math.hypot(*item) == pytest.approx(1) for item in values)
    embeddings.dense(["查询问题"])
    assert requests[-1]["input"] == ["查询问题"]
    client = embeddings.dense_client
    assert client.max_retries == 2 and client.timeout == 60
    embeddings.close()
    assert client.is_closed()


def test_embedding_batch_size_respects_dashscope_limit():
    assert Settings(_env_file=None, embedding_batch_size=20).embedding_batch_size == 20
    with pytest.raises(ValidationError, match="embedding_batch_size"):
        Settings(_env_file=None, embedding_batch_size=21)


@pytest.mark.parametrize(
    "items",
    [
        [],
        [{"index": 1, "embedding": vector()}],
        [{"index": 0, "embedding": vector()}, {"index": 0, "embedding": vector()}],
        [{"index": 0, "embedding": [1.0]}],
        [{"index": 0, "embedding": [0.0] * 1024}],
        [{"index": 0, "embedding": vector(float("nan"))}],
        [{"index": 0, "embedding": vector(float("inf"))}],
        [{"index": 0, "embedding": vector("bad")}],
    ],
)
def test_malformed_response_is_rejected(make_embeddings, items):
    embeddings = make_embeddings(lambda request: response(items))
    with pytest.raises(ServiceError) as caught:
        embeddings.dense(["document"])
    assert caught.value.code == 50302 and caught.value.status == 503
    assert "格式异常" in caught.value.message


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422, 429, 503])
def test_provider_errors_have_bounded_retries_and_do_not_expose_payload(
    make_embeddings, caplog, status
):
    attempts = []

    def handler(request):
        attempts.append(request)
        return httpx2.Response(
            status,
            headers={"retry-after-ms": "1", "x-request-id": "diagnostic-id"},
            json={"error": {"message": "private-document-and-secret", "type": "provider-error"}},
        )

    embeddings = make_embeddings(handler)
    with pytest.raises(ServiceError) as caught:
        embeddings.dense(["private-document-and-secret"])
    assert len(attempts) == (3 if status in (429, 503) else 1)
    assert caught.value.code == 50302 and caught.value.status == 503
    assert "private-document-and-secret" not in caught.value.message + caplog.text
    assert "test-only-key" not in caplog.text


def test_retry_recovers_without_a_second_retry_loop(make_embeddings):
    statuses = iter([429, 503, 200])
    attempts = []

    def handler(request):
        status = next(statuses)
        attempts.append(status)
        return (
            response([{"index": 0, "embedding": vector()}])
            if status == 200
            else httpx2.Response(status, headers={"retry-after-ms": "1"}, json={})
        )

    assert make_embeddings(handler).dense(["text"])
    assert attempts == [429, 503, 200]


@pytest.mark.parametrize("error", [httpx2.ReadTimeout, httpx2.ConnectError])
def test_connection_errors_are_retried_and_reported(make_embeddings, monkeypatch, error):
    attempts = []

    def handler(request):
        attempts.append(request)
        raise error("private-connection-details", request=request)

    embeddings = make_embeddings(handler)
    monkeypatch.setattr(embeddings.dense_client, "_calculate_retry_timeout", lambda *args: 0)
    with pytest.raises(ServiceError) as caught:
        embeddings.dense(["text"])
    assert len(attempts) == 3 and caught.value.code == 50302
    assert "连接失败或超时" in caught.value.message
