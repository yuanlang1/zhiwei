import json
from typing import Annotated, Literal

from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime
from pydantic import Field

from app.error_codes import ServiceError


@tool
def read_file(
    query: Annotated[str, Field(min_length=1, max_length=2000)],
    runtime: ToolRuntime,
    filename: str | None = None,
    mode: Literal["dense", "sparse", "hybrid"] = "hybrid",
) -> dict:
    """按查询或文件名搜索当前知识库，返回可引用的原文。默认使用混合检索。"""
    context = runtime.context
    evidence = prior_evidence(runtime.state["messages"])
    remaining = 5 - len(evidence)
    if not remaining:
        return {"status": "limit", "matches": []}
    try:
        matches = context.retrieval.search(
            context.actor,
            context.knowledge_base_id,
            query,
            filename,
            mode,
            limit=5,
        )
    except ServiceError as exc:
        return {"status": "error", "matches": [], "code": int(exc.code), "message": exc.message}
    seen = {item["chunk_id"] for item in evidence}
    matches = [item for item in matches if item["chunk_id"] not in seen][:remaining]
    for number, item in enumerate(matches, len(evidence) + 1):
        item["text"] = item["text"][:1000]
        item["number"] = number
    return {"status": "ok" if matches else "no_matches", "matches": matches}


def prior_evidence(messages):
    evidence = []
    for message in reversed(messages):
        if isinstance(message, HumanMessage):
            break
        if (
            isinstance(message, ToolMessage)
            and message.name == "read_file"
            and message.status == "success"
        ):
            payload = json.loads(message.content)
            evidence[:0] = payload["matches"]
    return evidence
