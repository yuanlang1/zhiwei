import json
import logging
from urllib.parse import quote
from uuid import UUID

from anyio import CancelScope
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.types import Receive, Scope, Send

from app.api.dependencies import current_actor, runtime
from app.api.resp import ServiceResponse, error_models
from app.api.resp.conversations import (
    AnswerResp,
    CitationResp,
    ConversationPageResp,
    ConversationResp,
    MessageResp,
)
from app.application.conversations import ConversationService
from app.domain.access import Actor
from app.error_codes import RETRYABLE_HTTP_STATUSES, Code, ServiceError

router = APIRouter(prefix="/api", tags=["conversations"])
logger = logging.getLogger(__name__)


class CreateConversationRequest(BaseModel):
    title: str = Field(default="新对话", min_length=1, max_length=200)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    client_request_id: UUID


class ConversationStream(StreamingResponse):
    def __init__(
        self, service: ConversationService, actor: Actor, conversation_id: UUID, body: AskRequest
    ):
        super().__init__(
            (),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "private, no-store, no-transform",
                "X-Accel-Buffering": "no",
            },
        )
        self.service = service
        self.actor = actor
        self.conversation_id = conversation_id
        self.body = body

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        prepared = None
        answer_started = False

        async def events():
            nonlocal answer_started
            answer_started = True
            try:
                event, data = "answer", await self.service.answer(self.actor, prepared)
            except ServiceError as exc:
                event, data = "error", {
                    "code": int(exc.code),
                    "message": exc.message,
                    "retryable": exc.status in RETRYABLE_HTTP_STATUSES,
                }
            except Exception as exc:
                logger.error("Answer stream failed: %s", type(exc).__name__)
                event, data = "error", {
                    "code": int(Code.INTERNAL_ERROR),
                    "message": "问答服务暂不可用，请重试。",
                    "retryable": True,
                }
            yield f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

        try:
            with CancelScope(shield=True):
                prepared = await run_in_threadpool(
                    self.service.prepare,
                    self.actor,
                    str(self.conversation_id),
                    self.body.question.strip(),
                    str(self.body.client_request_id),
                )
            self.body_iterator = events()
            await super().__call__(scope, receive, send)
        finally:
            # Once generation starts, answer() alone owns the message's final state.
            if prepared is not None and prepared.saved is None and not answer_started:
                with CancelScope(shield=True):
                    await run_in_threadpool(self.service.fail_running, prepared.message.id)


@router.get(
    "/knowledge-bases/{kb_id}/conversations", response_model=ServiceResponse[ConversationPageResp]
)
def list_conversations(
    kb_id: UUID,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=50),
    actor: Actor = Depends(current_actor),
    services=Depends(runtime),
):
    return ServiceResponse.build_success_response(
        services.conversations.list_conversations(actor, str(kb_id), offset, limit)
    )


@router.post(
    "/knowledge-bases/{kb_id}/conversations",
    status_code=201,
    response_model=ServiceResponse[ConversationResp],
)
def create_conversation(
    kb_id: UUID,
    body: CreateConversationRequest,
    actor: Actor = Depends(current_actor),
    services=Depends(runtime),
):
    return ServiceResponse.build_success_response(
        services.conversations.create(actor, str(kb_id), body.title)
    )


@router.get(
    "/conversations/{conversation_id}/messages", response_model=ServiceResponse[list[MessageResp]]
)
def messages(
    conversation_id: UUID,
    kb_id: UUID | None = None,
    actor: Actor = Depends(current_actor),
    services=Depends(runtime),
):
    return ServiceResponse.build_success_response(
        services.conversations.messages(actor, str(conversation_id), str(kb_id) if kb_id else None)
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    status_code=201,
    response_model=ServiceResponse[AnswerResp],
    responses=error_models(400, 409, 422, 429, 503),
)
async def ask(
    conversation_id: UUID,
    body: AskRequest,
    actor: Actor = Depends(current_actor),
    services=Depends(runtime),
):
    prepared = await run_in_threadpool(
        services.conversations.prepare,
        actor,
        str(conversation_id),
        body.question.strip(),
        str(body.client_request_id),
    )
    return ServiceResponse.build_success_response(
        await services.conversations.answer(actor, prepared)
    )


@router.post(
    "/conversations/{conversation_id}/messages/stream",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "校验并保存后发送 answer；开流后的错误通过 error 事件发送。",
            "content": {"text/event-stream": {}},
        },
        **error_models(400, 409, 422),
    },
)
async def ask_stream(
    conversation_id: UUID,
    body: AskRequest,
    actor: Actor = Depends(current_actor),
    services=Depends(runtime),
):
    return ConversationStream(services.conversations, actor, conversation_id, body)


@router.get("/messages/{message_id}/citations", response_model=ServiceResponse[list[CitationResp]])
def citations(message_id: UUID, actor: Actor = Depends(current_actor), services=Depends(runtime)):
    return ServiceResponse.build_success_response(
        services.conversations.citations(actor, str(message_id))
    )


@router.get(
    "/conversations/{conversation_id}/export",
    response_class=Response,
    responses={200: {"content": {"text/markdown": {}}}},
)
def export(conversation_id: UUID, actor: Actor = Depends(current_actor), services=Depends(runtime)):
    return Response(
        services.conversations.export(actor, str(conversation_id)),
        media_type="text/markdown",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote('知微会话.md')}",
            "Cache-Control": "private, no-store",
        },
    )
