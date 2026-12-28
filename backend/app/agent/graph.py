from dataclasses import dataclass
from functools import lru_cache

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition
from langgraph.runtime import Runtime

from app.agent.prompts import DIRECT_PROMPT, SYSTEM_PROMPT
from app.agent.tools import read_file
from app.config import get_settings
from app.domain.access import Actor
from app.error_codes import Code, ServiceError


@dataclass(frozen=True)
class QueryContext:
    actor: Actor
    knowledge_base_id: str
    retrieval: object
    grounded: bool


@lru_cache
def get_model():
    settings = get_settings()
    if not settings.llm_api_key or not settings.llm_model:
        raise ServiceError(Code.LLM_UNAVAILABLE, "请先配置服务端问答模型。", status=503)
    return ChatOpenAI(
        model=settings.llm_model,
        api_key=settings.llm_api_key,
        base_url=settings.llm_base_url,
        timeout=settings.llm_timeout,
        max_retries=1,
        temperature=0,
        streaming=True,
    )


async def call_llm(state: MessagesState, config: RunnableConfig, runtime: Runtime[QueryContext]):
    messages = state["messages"]
    model = get_model()
    if not runtime.context.grounded:
        reply = await model.ainvoke([SystemMessage(content=DIRECT_PROMPT), *messages], config=config)
        return {"messages": [reply]}

    last_human = max(i for i, message in enumerate(messages) if isinstance(message, HumanMessage))
    rounds = sum(
        bool(message.tool_calls)
        for message in messages[last_human + 1 :]
        if isinstance(message, AIMessage)
    )
    prompt = SYSTEM_PROMPT
    if rounds < 4:
        model = model.bind_tools([read_file], parallel_tool_calls=False)
    else:
        prompt += "\n本轮检索结束，请按现有依据作答。"
    reply = await model.ainvoke([SystemMessage(content=prompt), *messages], config=config)
    if rounds == 0 and not reply.tool_calls:
        reply = AIMessage(
            content="",
            tool_calls=[{
                "name": "read_file",
                "id": "call_initial_read_file",
                "args": {"query": messages[last_human].text},
            }],
        )
    if len(reply.tool_calls) > 1:
        reply.tool_calls = reply.tool_calls[:1]
    return {"messages": [reply]}


builder = StateGraph(MessagesState, context_schema=QueryContext)
builder.add_node("llm", call_llm)
builder.add_node("toolNode", ToolNode([read_file]))
builder.add_edge(START, "llm")
builder.add_conditional_edges("llm", tools_condition, {"tools": "toolNode", END: END})
builder.add_edge("toolNode", "llm")
graph = builder.compile()
