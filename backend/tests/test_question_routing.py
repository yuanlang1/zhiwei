from uuid import uuid4

from langchain_core.messages import AIMessage, ToolMessage

from app.agent import graph as agent_graph
from app.application.conversations import INSUFFICIENT, model_history
from tests.conftest import upload


def test_question_modes_and_verified_sse(scoped_app, monkeypatch):
    client, runtime, kb_id = scoped_app
    evidence = []

    class Model:
        def bind_tools(self, tools, **options):
            return self

        async def ainvoke(self, messages, config):
            latest = messages[-1]
            if isinstance(latest, ToolMessage):
                evidence.append(latest.content)
                cited = messages[-3].content == "讲解一下AQA"
                return AIMessage(content="动作质量评估 [1]" if cited else "未经验证的断言")
            return AIMessage(content="你好！" if latest.content == "你好" else "英国考试机构")

    monkeypatch.setattr(agent_graph, "get_model", Model)
    conversation = client.post(f"/api/knowledge-bases/{kb_id}/conversations", json={}).json()[
        "data"
    ]["id"]
    path = f"/api/conversations/{conversation}/messages"

    def ask(question, stream=False):
        return client.post(
            path + ("/stream" if stream else ""),
            json={"question": question, "client_request_id": str(uuid4())},
        )

    assert ask("你好").json()["data"]["source_status"] == "not_applicable"
    assert ask("查看当前资料库有哪些内容").json()["data"]["answer"] == "当前知识库暂无文件。"
    for stream in (False, True):
        assert ask("讲解一下AQA", stream=stream).status_code == 422
    assert len(client.get(path).json()["data"]) == 4
    assert not evidence

    doc = upload(client, kb_id, "notes.txt", b"AQA means Action Quality Assessment.")
    assert client.post(f"/api/documents/{doc}/process").status_code == 202
    assert runtime.processing.process_next()
    assert "notes.txt（可问答）" in ask("查看当前资料库有哪些内容").json()["data"]["answer"]
    grounded = ask("讲解一下AQA").json()["data"]
    assert "动作质量评估" in grounded["answer"]
    assert grounded["citations"][0]["file_name"] == "notes.txt"
    assert "Action Quality Assessment" in evidence[-1]
    refused = ask("AQA 的其他含义", stream=True)
    assert refused.status_code == 200
    assert "event: answer" in refused.text and INSUFFICIENT in refused.text
    assert "未经验证的断言" not in refused.text and "event: delta" not in refused.text


def test_history_budget_keeps_complete_recent_pairs():
    history = model_history([("new question", "new answer"), ("older", "字" * 12000)])
    assert [message.content for message in history] == ["new question", "new answer"]
