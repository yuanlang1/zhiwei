from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.api.dependencies import check_origin, current_actor, runtime, session_actor
from app.api.resp import ServiceResponse, error_models
from app.api.resp.identity import CurrentUserResp, KnowledgeBaseResp
from app.application.identity import COOKIE_NAME, SESSION_SECONDS
from app.domain.access import Actor

router = APIRouter(prefix="/api")


def current_user_response(actor, services):
    return ServiceResponse.build_success_response(
        {
            "id": actor.user_id,
            "username": actor.username,
            "system_role": actor.system_role,
            "must_change_password": actor.must_change_password,
            "knowledge_bases": []
            if actor.must_change_password
            else services.identity.knowledge_bases(actor),
        }
    )


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)


class RegisterRequest(BaseModel, extra="forbid"):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    password: str = Field(min_length=8, max_length=128)


LibraryName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Visibility = Literal["private", "public"]


class CreateLibraryRequest(BaseModel, extra="forbid"):
    name: LibraryName
    visibility: Visibility = "private"


class UpdateLibraryRequest(BaseModel, extra="forbid"):
    name: LibraryName | None = None
    visibility: Visibility | None = None

    @model_validator(mode="after")
    def require_changes(self):
        if not self.model_fields_set or None in self.model_dump(exclude_unset=True).values():
            raise ValueError("请提供知识库名称或可见性。")
        return self


@router.post(
    "/auth/register",
    status_code=201,
    response_model=ServiceResponse[None],
    responses=error_models(409),
)
def register(body: RegisterRequest, request: Request, services=Depends(runtime)):
    check_origin(request.method, request.headers.get("origin"), services.settings.cors_origins)
    services.identity.create_user(body.username, body.password)
    return ServiceResponse.build_success_response(message="注册成功，请登录。")


@router.post(
    "/auth/login", response_model=ServiceResponse[CurrentUserResp], responses=error_models(429)
)
def login(body: LoginRequest, request: Request, response: Response, services=Depends(runtime)):
    check_origin(request.method, request.headers.get("origin"), services.settings.cors_origins)
    token, actor = services.identity.login(body.username, body.password, request.client.host)
    response.set_cookie(
        COOKIE_NAME,
        token,
        httponly=True,
        secure=services.settings.cookie_secure,
        samesite="lax",
        max_age=SESSION_SECONDS,
    )
    return current_user_response(actor, services)


@router.post("/auth/logout", response_model=ServiceResponse[None])
def logout(
    request: Request,
    response: Response,
    actor: Actor = Depends(session_actor),
    services=Depends(runtime),
):
    services.identity.logout(request.cookies[COOKIE_NAME])
    response.delete_cookie(
        COOKIE_NAME, httponly=True, secure=services.settings.cookie_secure, samesite="lax"
    )
    return ServiceResponse.build_success_response()


class ChangePasswordRequest(BaseModel):
    password: str = Field(min_length=8, max_length=128)


@router.post(
    "/auth/change-password", response_model=ServiceResponse[None], responses=error_models(400)
)
def change_password(
    body: ChangePasswordRequest,
    request: Request,
    response: Response,
    actor: Actor = Depends(session_actor),
    services=Depends(runtime),
):
    services.identity.change_temporary_password(request.cookies[COOKIE_NAME], body.password)
    response.delete_cookie(
        COOKIE_NAME, httponly=True, secure=services.settings.cookie_secure, samesite="lax"
    )
    return ServiceResponse.build_success_response(message="密码已修改，请重新登录。")


@router.get("/users/me", response_model=ServiceResponse[CurrentUserResp])
def me(actor: Actor = Depends(session_actor), services=Depends(runtime)):
    return current_user_response(actor, services)


@router.get("/knowledge-bases", response_model=ServiceResponse[list[KnowledgeBaseResp]])
def knowledge_bases(actor: Actor = Depends(current_actor), services=Depends(runtime)):
    return ServiceResponse.build_success_response(services.identity.knowledge_bases(actor))


@router.post(
    "/knowledge-bases",
    status_code=201,
    response_model=ServiceResponse[KnowledgeBaseResp],
    responses=error_models(409),
)
def create_knowledge_base(
    body: CreateLibraryRequest, actor: Actor = Depends(current_actor), services=Depends(runtime)
):
    return ServiceResponse.build_success_response(
        services.identity.create_knowledge_base(actor, body.name, body.visibility)
    )


@router.get("/knowledge-bases/{kb_id}", response_model=ServiceResponse[KnowledgeBaseResp])
def knowledge_base(kb_id: UUID, actor: Actor = Depends(current_actor), services=Depends(runtime)):
    return ServiceResponse.build_success_response(
        services.identity.knowledge_base(actor, str(kb_id))
    )


@router.patch(
    "/knowledge-bases/{kb_id}",
    response_model=ServiceResponse[KnowledgeBaseResp],
    responses=error_models(409),
)
def update_knowledge_base(
    kb_id: UUID,
    body: UpdateLibraryRequest,
    actor: Actor = Depends(current_actor),
    services=Depends(runtime),
):
    return ServiceResponse.build_success_response(
        services.identity.update_knowledge_base(
            actor, str(kb_id), body.model_dump(exclude_unset=True)
        )
    )


@router.delete(
    "/knowledge-bases/{kb_id}",
    response_model=ServiceResponse[None],
    responses=error_models(409, 503),
)
def delete_knowledge_base(
    kb_id: UUID, actor: Actor = Depends(current_actor), services=Depends(runtime)
):
    services.documents.delete_knowledge_base(actor, str(kb_id))
    return ServiceResponse.build_success_response()
