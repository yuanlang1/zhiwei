from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int


class UserInfo(BaseModel):
    id: str
    username: str
    system_role: str
    status: str
    created_at: str
    last_login_at: str | None
    must_change_password: bool
    libraries: int
    documents: int
    bytes: int


class LibraryInfo(BaseModel):
    id: str
    name: str
    owner_name: str
    visibility: str
    moderation_status: str
    suspended_reason: str | None
    created_at: str
    documents: int
    ready: int
    bytes: int


class Resource(BaseModel):
    id: str
    library: str
    uploader_name: str
    owner_name: str
    file_name: str | None
    status: str
    vector_count: int
    error_code: int | None


class DocumentInfo(Resource):
    uploaded_at: str
    size_bytes: int


class JobInfo(Resource):
    attempt: int
    created_at: str
    started_at: str | None
    finished_at: str | None
    can_retry: bool


class AuditEntry(BaseModel):
    id: str
    created_at: str
    admin_name: str
    target_type: str
    target_id: str | None
    action: str
    result: str


class DailyCount(BaseModel):
    date: str
    count: int


class Overview(BaseModel):
    users: int
    today_users: int
    disabled: int
    libraries: int
    public: int
    documents: int
    states: dict[str, int]
    bytes: int
    chunks: int
    queued: int
    answers: int
    trend: list[DailyCount]


class TemporaryPassword(BaseModel):
    id: str
    temporary_password: str
