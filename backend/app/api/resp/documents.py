from typing import Literal

from pydantic import BaseModel

DocumentStatus = Literal["pending", "processing", "ready", "failed", "deleted"]


class ProcessingJobResp(BaseModel):
    id: str
    document_id: str
    status: Literal["queued", "running", "completed", "failed", "interrupted"]
    attempt: int
    created_at: str
    started_at: str | None
    finished_at: str | None
    error_code: int | None
    error_message: str | None


class DocumentResp(BaseModel):
    id: str
    file_name: str
    file_type: str
    size_bytes: int
    status: DocumentStatus
    reprocessing: bool
    uploaded_at: str
    indexed_at: str | None
    vector_count: int
    last_error: str | None
    last_error_code: int | None
    download_url: str


class DocumentDetailResp(DocumentResp):
    job: ProcessingJobResp | None


class AcceptedFileResp(BaseModel):
    document_id: str
    file_name: str
    status: DocumentStatus
    existing_document_id: str | None = None


class RejectedFileResp(BaseModel):
    file_name: str
    code: int
    message: str


class BatchUploadResp(BaseModel):
    accepted: list[AcceptedFileResp]
    rejected: list[RejectedFileResp]


class DeleteResultResp(BaseModel):
    document_id: str
    outcome: Literal["deleted", "not_found", "failed"]
    message: str
