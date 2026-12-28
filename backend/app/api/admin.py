from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field, StringConstraints

from app.api.dependencies import admin_actor, runtime
from app.api.resp import ServiceResponse, error_models
from app.api.resp.admin import (
    AuditEntry,
    DocumentInfo,
    JobInfo,
    LibraryInfo,
    Overview,
    Page,
    TemporaryPassword,
    UserInfo,
)

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(admin_actor)])
ok = ServiceResponse.build_success_response


def filters(
    q: str = Query("", max_length=100),
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
):
    return {"q": q, "offset": offset, "limit": limit}


class NewUser(BaseModel, extra="forbid"):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


class Status(BaseModel):
    status: Literal["active", "disabled"]


class Role(BaseModel):
    system_role: Literal["user", "admin"]


class Moderation(BaseModel):
    status: Literal["active", "suspended"]
    reason: str = Field(default="", max_length=300)


@router.get("/overview", response_model=ServiceResponse[Overview])
def overview(services=Depends(runtime)):
    return ok(services.admin.overview())


@router.get("/health", response_model=ServiceResponse[dict[str, bool]])
def health(services=Depends(runtime)):
    return ok(services.admin.health())


@router.get("/users", response_model=ServiceResponse[Page[UserInfo]])
def users(
    role: Literal["user", "admin"] | None = None,
    status: Literal["active", "disabled"] | None = None,
    params=Depends(filters),
    services=Depends(runtime),
):
    return ok(services.admin.users(role=role, status=status, **params))


@router.get("/users/{uid}", response_model=ServiceResponse[UserInfo])
def user(uid: UUID, services=Depends(runtime)):
    return ok(services.admin.user(str(uid)))


@router.post(
    "/users",
    status_code=201,
    response_model=ServiceResponse[TemporaryPassword],
    responses=error_models(409),
)
def create_user(
    body: NewUser, response: Response, actor=Depends(admin_actor), services=Depends(runtime)
):
    response.headers["Cache-Control"] = "no-store"
    return ok(services.admin.create_user(actor, body.username))


@router.patch(
    "/users/{uid}/status", response_model=ServiceResponse[None], responses=error_models(409)
)
def set_status(uid: UUID, body: Status, actor=Depends(admin_actor), services=Depends(runtime)):
    services.admin.set_status(actor, str(uid), body.status)
    return ok()


@router.patch(
    "/users/{uid}/role", response_model=ServiceResponse[None], responses=error_models(409)
)
def set_role(uid: UUID, body: Role, actor=Depends(admin_actor), services=Depends(runtime)):
    services.admin.set_role(actor, str(uid), body.system_role)
    return ok()


@router.post(
    "/users/{uid}/reset-password",
    response_model=ServiceResponse[TemporaryPassword],
    responses=error_models(409),
)
def reset(uid: UUID, response: Response, actor=Depends(admin_actor), services=Depends(runtime)):
    response.headers["Cache-Control"] = "no-store"
    return ok(services.admin.reset_password(actor, str(uid)))


@router.get("/knowledge-bases", response_model=ServiceResponse[Page[LibraryInfo]])
def libraries(
    visibility: Literal["private", "public"] | None = None,
    status: Literal["active", "suspended"] | None = None,
    params=Depends(filters),
    services=Depends(runtime),
):
    return ok(services.admin.libraries(visibility=visibility, status=status, **params))


@router.patch(
    "/knowledge-bases/{kb_id}/status",
    response_model=ServiceResponse[None],
    responses=error_models(400, 409),
)
def moderate(kb_id: UUID, body: Moderation, actor=Depends(admin_actor), services=Depends(runtime)):
    services.admin.moderate(actor, str(kb_id), body.status, body.reason.strip())
    return ok()


@router.get("/documents", response_model=ServiceResponse[Page[DocumentInfo]])
def documents(
    kb_id: UUID | None = None,
    status: Literal["pending", "processing", "failed", "ready"] | None = None,
    params=Depends(filters),
    services=Depends(runtime),
):
    return ok(
        services.admin.resources(kb_id=str(kb_id) if kb_id else None, status=status, **params)
    )


@router.get("/jobs", response_model=ServiceResponse[Page[JobInfo]])
def jobs(
    kb_id: UUID | None = None,
    status: Literal["queued", "running", "completed", "failed", "interrupted"] | None = None,
    params=Depends(filters),
    services=Depends(runtime),
):
    return ok(
        services.admin.resources(
            jobs=True, kb_id=str(kb_id) if kb_id else None, status=status, **params
        )
    )


@router.post(
    "/jobs/{job_id}/retry",
    status_code=202,
    response_model=ServiceResponse[dict[str, str]],
    responses=error_models(409),
)
def retry(job_id: UUID, actor=Depends(admin_actor), services=Depends(runtime)):
    return ok(services.admin.retry(actor, str(job_id)))


@router.get("/logs", response_model=ServiceResponse[Page[AuditEntry]])
def logs(params=Depends(filters), services=Depends(runtime)):
    return ok(services.admin.logs(**params))
