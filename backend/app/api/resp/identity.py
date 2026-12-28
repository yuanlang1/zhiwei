from typing import Literal

from pydantic import BaseModel


class KnowledgeBaseResp(BaseModel):
    id: str
    name: str
    role: Literal["owner", "viewer"]
    owner_name: str
    visibility: Literal["private", "public"]
    moderation_status: Literal["active", "suspended"]
    suspended_reason: str | None
    document_count: int
    ready_count: int


class CurrentUserResp(BaseModel):
    id: str
    username: str
    system_role: Literal["user", "admin"]
    must_change_password: bool
    knowledge_bases: list[KnowledgeBaseResp]
