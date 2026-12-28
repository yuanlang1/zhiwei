from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Body, Depends, File, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.dependencies import current_actor, runtime
from app.api.resp import ServiceResponse, error_models
from app.api.resp.documents import (
    BatchUploadResp,
    DeleteResultResp,
    DocumentDetailResp,
    DocumentResp,
    ProcessingJobResp,
)
from app.application.documents import Upload, job_data
from app.domain.access import Actor
from app.error_codes import Code, ServiceError

router = APIRouter(prefix="/api", tags=["documents"])


class ProcessRequest(BaseModel):
    idempotency_key: UUID | None = None
    reprocess: bool = False


class BatchDeleteRequest(BaseModel):
    document_ids: list[UUID] = Field(min_length=1, max_length=100)


@router.get(
    "/knowledge-bases/{kb_id}/documents", response_model=ServiceResponse[list[DocumentResp]]
)
def list_documents(kb_id: UUID, actor: Actor = Depends(current_actor), services=Depends(runtime)):
    return ServiceResponse.build_success_response(
        services.documents.list_documents(actor, str(kb_id))
    )


@router.post(
    "/knowledge-bases/{kb_id}/documents",
    status_code=207,
    response_model=ServiceResponse[BatchUploadResp],
    responses=error_models(400, 413, 415, 507),
)
def upload_documents(
    kb_id: UUID,
    files: Annotated[list[UploadFile], File()] = (),
    actor: Actor = Depends(current_actor),
    services=Depends(runtime),
):
    uploads = [Upload(file.filename or "", file.file) for file in files]
    return ServiceResponse.build_success_response(
        services.documents.upload(actor, str(kb_id), uploads)
    )


@router.post(
    "/knowledge-bases/{kb_id}/documents/batch-delete",
    response_model=ServiceResponse[list[DeleteResultResp]],
    responses=error_models(409),
)
def delete_documents(
    kb_id: UUID,
    body: BatchDeleteRequest,
    actor: Actor = Depends(current_actor),
    services=Depends(runtime),
):
    return ServiceResponse.build_success_response(
        services.documents.delete(
            actor, str(kb_id), [str(document_id) for document_id in body.document_ids]
        )
    )


@router.post(
    "/knowledge-bases/{kb_id}/documents/index",
    status_code=202,
    response_model=ServiceResponse[list[ProcessingJobResp]],
)
def index_documents(kb_id: UUID, actor: Actor = Depends(current_actor), services=Depends(runtime)):
    jobs = services.processing.submit(actor, str(kb_id))
    return ServiceResponse.build_success_response([job_data(job) for job in jobs])


@router.post(
    "/documents/{document_id}/process",
    status_code=202,
    response_model=ServiceResponse[ProcessingJobResp],
    responses=error_models(409),
)
def process_document(
    document_id: UUID,
    body: ProcessRequest | None = Body(default=None),
    actor: Actor = Depends(current_actor),
    services=Depends(runtime),
):
    doc = services.documents.get(actor, str(document_id), "owner")
    request_id = str(body.idempotency_key) if body and body.idempotency_key else None
    jobs = services.processing.submit(
        actor, doc.knowledge_base_id, doc.id, request_id, reprocess=bool(body and body.reprocess)
    )
    return ServiceResponse.build_success_response(job_data(jobs[0]))


@router.get("/documents/{document_id}", response_model=ServiceResponse[DocumentDetailResp])
def document_status(
    document_id: UUID,
    actor: Actor = Depends(current_actor),
    services=Depends(runtime),
):
    return ServiceResponse.build_success_response(
        services.documents.status(actor, str(document_id))
    )


@router.get("/documents/{document_id}/download", response_class=FileResponse)
def download_document(
    document_id: UUID,
    actor: Actor = Depends(current_actor),
    services=Depends(runtime),
):
    doc = services.documents.get(actor, str(document_id))
    path = services.settings.uploads_dir / doc.stored_name
    if not path.is_file():
        raise ServiceError(Code.DOCUMENT_NOT_FOUND, "原文件不可用。", status=404)
    pdf = doc.file_type == "pdf"
    return FileResponse(
        path,
        media_type="application/pdf" if pdf else "text/plain",
        filename=doc.filename,
        content_disposition_type="inline" if pdf else "attachment",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )
