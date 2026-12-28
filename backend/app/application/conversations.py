import re
from dataclasses import dataclass
from types import SimpleNamespace

from anyio import CancelScope
from anyio.to_thread import run_sync
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from openai import APIError, RateLimitError

from app.agent.graph import QueryContext, graph
from app.agent.tools import prior_evidence
from app.domain.access import Actor, require_role
from app.domain.data import new_id, utc_now
from app.error_codes import Code, ServiceError

REFERENCE = re.compile(r"\[(\d{1,3})\]")
INSUFFICIENT = "当前知识库资料不足，无法根据已有内容回答这个问题。"
HISTORY_TURNS = 6
HISTORY_CHARACTERS = 12000
DIRECT_QUESTION = re.compile(
    r"你好|您好|hello|hi|早上好|晚上好|谢谢(?:你)?|多谢|感谢|再见|你是谁|你能做什么|怎么使用"
)
GENERAL_REQUEST = re.compile(r"(?:通用问题|不(?:用|需要|参考|使用)知识库)[：:，,]\s*\S")
FILE_LIST = re.compile(
    r"(?:请)?(?:帮我)?(?:(?:查看|列出|显示)?(?:当前)?(?:资料库|知识库)(?:里|中)?"
    r"(?:有(?:哪些|什么)(?:文件|资料|内容)|(?:的)?(?:文件|资料)(?:清单|列表))"
    r"|(?:查看|列出|显示)(?:所有|已上传的)?文件(?:清单|列表)?|文件(?:清单|列表))"
)
FILE_STATUS = {"pending": "待处理", "processing": "处理中", "ready": "可问答", "failed": "处理失败"}


@dataclass
class Question:
    conversation: SimpleNamespace
    message: SimpleNamespace
    mode: str
    history: list
    saved: dict | None = None


def missing():
    return ServiceError(Code.NOT_FOUND, "会话或消息不存在。", status=404)


def question_mode(question):
    text = question.strip().rstrip("。？！.!?").casefold()
    if FILE_LIST.fullmatch(text):
        return "files"
    if DIRECT_QUESTION.fullmatch(text) or GENERAL_REQUEST.match(text):
        return "direct"
    return "grounded"


def model_history(recent_turns):
    history = []
    remaining = HISTORY_CHARACTERS
    for question, answer in recent_turns:
        remaining -= len(question) + len(answer)
        if remaining < 0:
            break
        history.extend((AIMessage(content=answer), HumanMessage(content=question)))
    return list(reversed(history))


def message_data(message):
    return {
        "id": message.id,
        "role": message.role,
        "content": message.content,
        "status": message.status,
        "created_at": message.created_at,
        "client_request_id": message.client_request_id,
    }


class ConversationService:
    def __init__(self, store, retrieval, agent=graph):
        self.store, self.retrieval, self.agent = store, retrieval, agent

    def recover(self):
        with self.store.write() as db:
            db.fail_running()

    def create(self, actor: Actor, kb_id: str, title: str):
        with self.store.write() as db:
            require_role(db.role(kb_id, actor.user_id))
            conv = db.create(
                knowledge_base_id=kb_id, user_id=actor.user_id, thread_id=new_id(), title=title
            )
        return self.summary(conv)

    def list_conversations(self, actor: Actor, kb_id: str, offset: int, limit: int):
        with self.store.read() as db:
            require_role(db.role(kb_id, actor.user_id))
            rows = db.list(kb_id, actor.user_id, offset, limit + 1)
            return {
                "items": [self.summary(row) for row in rows[:limit]],
                "next_offset": offset + limit if len(rows) > limit else None,
            }

    @staticmethod
    def summary(conv):
        return {
            "id": conv.id,
            "knowledge_base_id": conv.knowledge_base_id,
            "title": conv.title,
            "created_at": conv.created_at,
            "updated_at": conv.updated_at,
        }

    def messages(self, actor: Actor, conversation_id: str, kb_id: str | None = None):
        with self.store.read() as db:
            conv = db.conversation(conversation_id, actor.user_id)
            if conv is None or (kb_id is not None and conv.knowledge_base_id != kb_id):
                raise missing()
            return [message_data(message) for message in db.messages(conversation_id)]

    def citations(self, actor: Actor, message_id: str):
        with self.store.read() as db:
            message = db.message(message_id)
            if message is None or db.conversation(message.conversation_id, actor.user_id) is None:
                raise missing()
            return self._citations(db, message_id)

    @staticmethod
    def _citations(db, message_id):
        results = []
        for citation, doc_id in db.citations(message_id):
            available = doc_id is not None
            locator = citation.locator_snapshot.copy()
            locator.pop("document_id", None)
            page = locator.get("page")
            source_url = f"/api/documents/{doc_id}/download" if available else None
            if source_url and page:
                source_url += f"#page={page}"
            results.append(
                {
                    "id": citation.id,
                    "number": citation.citation_order,
                    "file_name": citation.file_name_snapshot,
                    "locator": locator,
                    "excerpt": citation.excerpt,
                    "source_url": source_url,
                    "source_status": citation.source_status if available else "unavailable",
                }
            )
        return results

    def export(self, actor: Actor, conversation_id: str):
        with self.store.read() as db:
            conv = db.conversation(conversation_id, actor.user_id)
            if conv is None:
                raise missing()
            lines = [f"# {conv.title}"]
            for msg in db.messages(conversation_id):
                lines.extend(
                    ["", "## " + ("提问" if msg.role == "user" else "回答"), "", msg.content]
                )
                for citation in self._citations(db, msg.id):
                    page = citation["locator"].get("page")
                    location = f"第 {page} 页" if page else f"片段 {citation['locator']['ordinal']}"
                    unavailable = (
                        "（来源已不可用）" if citation["source_status"] == "unavailable" else ""
                    )
                    lines.append(
                        f"- [{citation['number']}] {citation['file_name']} · {location}{unavailable}："
                        + citation["excerpt"]
                    )
            return "\n".join(lines) + "\n"

    def prepare(self, actor, conversation_id, question, request_id):
        mode = question_mode(question)
        with self.store.write() as db:
            conv = db.conversation(conversation_id, actor.user_id)
            if conv is None:
                raise missing()
            msg = db.by_request(conv.id, request_id)
            if msg and msg.content != question:
                raise ServiceError(Code.CONFLICT, "同一请求编号已用于其他问题。", status=409)
            if msg and msg.status == "completed":
                return Question(conv, msg, mode, [], self._result(db, msg))
            if db.running(conv.id):
                raise ServiceError(Code.CONFLICT, "这个会话有一条问题正在处理。", status=409)
            history = []
            if mode == "grounded":
                if not db.has_ready_documents(conv.knowledge_base_id):
                    owner = db.role(conv.knowledge_base_id, actor.user_id) == "owner"
                    raise ServiceError(
                        Code.KNOWLEDGE_BASE_NOT_READY,
                        "当前知识库没有可问答的文件，请先上传并处理文件。"
                        if owner else "共享库暂无可问答的文件，请等待创建者处理或切换知识库。",
                        status=422,
                    )
                history = model_history(db.recent_turns(conv.id, HISTORY_TURNS))
            if msg is None:
                msg = db.create_message(
                    conversation_id=conv.id,
                    role="user",
                    content=question,
                    status="running",
                    client_request_id=request_id,
                )
            else:
                db.update_message(msg.id, "running")
            db.touch(conv.id, utc_now())
            return Question(conv, msg, mode, history)

    async def answer(self, actor, prepared):
        if prepared.saved is not None:
            return prepared.saved
        message, conversation = prepared.message, prepared.conversation
        evidence = []
        finished = False
        try:
            if prepared.mode == "files":
                files = await run_sync(self.retrieval.files, actor, conversation.knowledge_base_id)
                answer = "\n".join(
                    f"- {file['filename']}（{FILE_STATUS[file['status']]}）" for file in files
                ) or "当前知识库暂无文件。"
            else:
                messages = [*prepared.history, HumanMessage(content=message.content)]
                context = QueryContext(
                    actor, conversation.knowledge_base_id, self.retrieval, prepared.mode == "grounded"
                )
                async for event in self.agent.astream(
                    {"messages": messages},
                    config={"configurable": {"thread_id": conversation.thread_id}},
                    context=context,
                    stream_mode="updates",
                ):
                    for update_result in event.values():
                        messages.extend(update_result.get("messages", []))
                evidence = prior_evidence(messages)
                if not evidence and any(
                    isinstance(item, ToolMessage)
                    and item.name == "read_file"
                    and '"status": "error"' in item.content
                    for item in messages
                ):
                    raise ServiceError(
                        Code.VECTOR_SERVICE_UNAVAILABLE,
                        "资料检索暂不可用，请重试。",
                        status=503,
                    )
                answer = messages[-1].text
            with CancelScope(shield=True):
                result = await run_sync(self._save, actor, prepared, answer, evidence)
                finished = True
            return result
        except RateLimitError as exc:
            raise ServiceError(Code.RATE_LIMITED, "模型请求过多，请稍后重试。", status=429) from exc
        except APIError as exc:
            raise ServiceError(
                Code.LLM_UNAVAILABLE, "模型暂不可用，请稍后重试。", status=503
            ) from exc
        finally:
            if not finished:
                with CancelScope(shield=True):
                    await run_sync(self.fail_running, message.id)

    def fail_running(self, message_id):
        with self.store.write() as db:
            db.fail_running(message_id)

    def _save(self, actor, prepared, proposed, evidence):
        positions = {item["number"]: item for item in evidence}
        selected = {}

        def marker(match):
            original = int(match[1])
            if original not in positions:
                return ""
            if original not in selected:
                selected[original] = len(selected) + 1
            return f"[{selected[original]}]"

        answer = proposed.strip()
        if prepared.mode == "grounded":
            answer = REFERENCE.sub(marker, answer)
        if not answer or (prepared.mode == "grounded" and not selected):
            answer = INSUFFICIENT
        with self.store.write() as db:
            conv = db.conversation(prepared.conversation.id, actor.user_id)
            if conv is None:
                raise missing()
            user = db.message(prepared.message.id)
            response = db.create_message(
                conversation_id=conv.id,
                role="assistant",
                content=answer,
                status="completed",
                reply_to_message_id=user.id,
            )
            db.update_message(user.id, "completed")
            db.touch(conv.id, utc_now())
            for original, number in selected.items():
                source = positions[original]
                if not db.live_chunk(source["chunk_id"], conv.knowledge_base_id):
                    raise ServiceError(Code.CONFLICT, "原文已更新，请重新提问。", status=409)
                db.add_citation(
                    answer_message_id=response.id,
                    chunk_id=source["chunk_id"],
                    citation_order=number,
                    file_name_snapshot=source["filename"],
                    locator_snapshot=source["locator"],
                    excerpt=source["text"],
                )
            return self._result(db, user)

    def _result(self, db, user):
        answer = db.answer_to(user.id)
        citations = self._citations(db, answer.id)
        if citations:
            source_status = (
                "available"
                if any(c["source_status"] == "available" for c in citations)
                else "unavailable"
            )
        else:
            source_status = "insufficient" if answer.content == INSUFFICIENT else "not_applicable"
        return {
            "user_message_id": user.id,
            "answer_message_id": answer.id,
            "answer": answer.content,
            "citations": citations,
            "source_status": source_status,
            "created_at": answer.created_at,
        }
