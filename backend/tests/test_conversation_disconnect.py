import asyncio
from uuid import UUID, uuid4

import pytest
from langchain_core.messages import AIMessage

from app.api.conversations import AskRequest, ask_stream


class ReplyingAgent:
    async def astream(self, *args, **kwargs):
        yield {"llm": {"messages": [AIMessage(content="ok")]}}


@pytest.mark.parametrize("disconnect_at", ["before_body", "while_answering"])
async def test_disconnected_stream_can_retry_same_message(scoped_app, disconnect_at):
    client, runtime, kb_id = scoped_app
    _, actor = runtime.identity.login("owner", "test-owner-password", "127.0.0.1")
    response = client.post(f"/api/knowledge-bases/{kb_id}/conversations", json={})
    assert response.status_code == 201
    conversation_id = response.json()["data"]["id"]
    path = f"/api/conversations/{conversation_id}/messages"
    request_id = uuid4()
    question = "你好"
    answer_started = asyncio.Event()

    class WaitingAgent:
        async def astream(self, *args, **kwargs):
            answer_started.set()
            await asyncio.Future()
            yield {}

    runtime.conversations.agent = WaitingAgent()

    async def receive():
        if disconnect_at == "while_answering":
            await answer_started.wait()
        if disconnect_at != "before_body":
            busy = await asyncio.to_thread(
                client.post,
                f"{path}/stream",
                json={"question": "another question", "client_request_id": str(uuid4())},
            )
            assert busy.status_code == 409
        return {"type": "http.disconnect"}

    async def send(message):
        if disconnect_at == "before_body":
            assert message["type"] == "http.response.start"
            await asyncio.Future()

    body = AskRequest(question=question, client_request_id=request_id)
    stream = await ask_stream(UUID(conversation_id), body, actor, runtime)
    assert client.get(path).json()["data"] == []
    scope = {"type": "http", "asgi": {"spec_version": "2.3"}}
    await asyncio.wait_for(stream(scope, receive, send), timeout=5)

    (original,) = client.get(path).json()["data"]
    assert original["status"] == "failed"
    assert answer_started.is_set() == (disconnect_at != "before_body")

    runtime.conversations.agent = ReplyingAgent()
    retry = client.post(f"{path}/stream", json=body.model_dump(mode="json"))
    assert retry.status_code == 200
    assert "event: answer" in retry.text
    replay = client.post(f"{path}/stream", json=body.model_dump(mode="json"))
    assert replay.text == retry.text
    user, answer = client.get(path).json()["data"]
    assert user["id"] == original["id"]
    assert user["status"] == answer["status"] == "completed"


async def test_disconnect_while_sending_final_answer_preserves_saved_result(scoped_app):
    client, runtime, kb_id = scoped_app
    _, actor = runtime.identity.login("owner", "test-owner-password", "127.0.0.1")
    conversation_id = client.post(f"/api/knowledge-bases/{kb_id}/conversations", json={}).json()[
        "data"
    ]["id"]
    path = f"/api/conversations/{conversation_id}/messages"
    body = AskRequest(question="你好", client_request_id=uuid4())
    runtime.conversations.agent = ReplyingAgent()
    sending_answer = asyncio.Event()

    async def receive():
        await sending_answer.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.body":
            assert b"event: answer" in message["body"]
            sending_answer.set()
            await asyncio.Future()

    stream = await ask_stream(UUID(conversation_id), body, actor, runtime)
    scope = {"type": "http", "asgi": {"spec_version": "2.3"}}
    await asyncio.wait_for(stream(scope, receive, send), timeout=5)

    before = client.get(path).json()["data"]
    assert [message["status"] for message in before] == ["completed", "completed"]
    replay = client.post(f"{path}/stream", json=body.model_dump(mode="json"))
    assert replay.status_code == 200
    assert before[1]["id"] in replay.text
    assert client.get(path).json()["data"] == before
