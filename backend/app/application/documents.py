import codecs
import os
import re
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import BinaryIO

from filelock import Timeout

from app.domain.access import Actor, require_role
from app.domain.data import new_id, utc_now
from app.error_codes import Code, ServiceError, StorageFailure

SUFFIXES = {".txt", ".md", ".markdown", ".pdf"}


@dataclass
class Upload:
    filename: str
    stream: BinaryIO


def document_data(doc):
    return {
        "id": doc.id,
        "file_name": doc.filename,
        "file_type": doc.file_type,
        "size_bytes": doc.size_bytes,
        "status": doc.status,
        "uploaded_at": doc.uploaded_at,
        "indexed_at": doc.indexed_at,
        "vector_count": doc.vector_count,
        "last_error": doc.last_error,
        "last_error_code": doc.last_error_code,
        "download_url": f"/api/documents/{doc.id}/download",
    }


def job_data(job):
    return {
        "id": job.id,
        "document_id": job.document_id,
        "attempt": job.attempt,
        "status": job.status,
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "error_code": job.error_code,
        "error_message": job.error_message,
    }


class DocumentsService:
    def __init__(self, settings, store, chroma):
        self.settings, self.store, self.chroma = settings, store, chroma

    def list_documents(self, actor: Actor, kb_id: str):
        with self.store.read() as db:
            role = db.role(kb_id, actor.user_id)
            require_role(role)
            reprocessing = db.reprocessing_ids(kb_id)
            return [
                document_data(doc) | {"reprocessing": doc.id in reprocessing}
                for doc in db.list_documents(kb_id)
                if role == "owner" or doc.deleted_at is None
            ]

    def get(self, actor: Actor, document_id: str, *allowed: str):
        with self.store.read() as db:
            doc = db.document(document_id)
            if doc is None or doc.deleted_at is not None:
                raise ServiceError(Code.DOCUMENT_NOT_FOUND, "文件不存在。", status=404)
            require_role(db.role(doc.knowledge_base_id, actor.user_id), *allowed)
            return doc

    def status(self, actor: Actor, document_id: str):
        doc = self.get(actor, document_id)
        with self.store.read() as db:
            job = db.latest_job(doc.id)
            return document_data(doc) | {
                "job": job_data(job) if job else None,
                "reprocessing": doc.status == "ready" and job is not None
                and job.status in ("queued", "running"),
            }

    def upload(self, actor: Actor, kb_id: str, files: list[Upload]):
        with self.store.read() as db:
            require_role(db.role(kb_id, actor.user_id), "owner")
        if not 1 <= len(files) <= self.settings.max_upload_files:
            raise ServiceError(
                Code.BATCH_LIMIT_EXCEEDED,
                f"每批上传 1 至 {self.settings.max_upload_files} 个文件。",
            )
        if all(Path(file.filename).suffix.lower() not in SUFFIXES for file in files):
            raise ServiceError(
                Code.UNSUPPORTED_FILE_TYPE, "仅支持 TXT、Markdown 和 PDF。", status=415
            )
        accepted, rejected = [], []
        for file in files:
            try:
                accepted.append(self._save(actor, kb_id, file))
            except ServiceError as exc:
                rejected.append(
                    {"file_name": file.filename, "code": int(exc.code), "message": exc.message}
                )
            except (OSError, StorageFailure):
                rejected.append(
                    {
                        "file_name": file.filename,
                        "code": int(Code.STORAGE_ERROR),
                        "message": "文件保存失败，请检查磁盘与数据库后重试。",
                    }
                )
        if not accepted and all(item["code"] == Code.STORAGE_ERROR for item in rejected):
            raise ServiceError(Code.STORAGE_ERROR, "无法保存上传文件。", status=507)
        return {"accepted": accepted, "rejected": rejected}

    def _save(self, actor, kb_id, file):
        filename = file.filename
        if not filename.strip() or len(filename) > 255 or re.search(r"[\x00-\x1f/\\]", filename):
            raise ServiceError(Code.INVALID_ARGUMENT, "文件名无效。")
        suffix = Path(filename).suffix.lower()
        if suffix not in SUFFIXES:
            raise ServiceError(Code.UNSUPPORTED_FILE_TYPE, "仅支持 TXT、Markdown 和 PDF。")
        document_id = new_id()
        stored_name = document_id + suffix
        temporary = self.settings.tmp_dir / (document_id + ".part")
        target = self.settings.uploads_dir / stored_name
        size, digest = 0, sha256()
        decoder = codecs.getincrementaldecoder("utf-8-sig")() if suffix != ".pdf" else None
        moved = False
        try:
            with temporary.open("xb") as output:
                while data := file.stream.read(1024 * 1024):
                    size += len(data)
                    if size > self.settings.max_upload_mb * 1024 * 1024:
                        raise ServiceError(
                            Code.FILE_TOO_LARGE,
                            f"单文件不能超过 {self.settings.max_upload_mb} MiB。",
                        )
                    if decoder:
                        decoder.decode(data)
                    digest.update(data)
                    output.write(data)
                if decoder:
                    decoder.decode(b"", final=True)
            if size == 0:
                raise ServiceError(Code.EMPTY_FILE, "文件为空。")
            content_hash = digest.hexdigest()
            with self.store.write() as db:
                require_role(db.role(kb_id, actor.user_id), "owner")
                found, duplicate = db.add_document(
                    id=document_id,
                    knowledge_base_id=kb_id,
                    uploaded_by=actor.user_id,
                    filename=filename,
                    stored_name=stored_name,
                    content_hash=content_hash,
                    size_bytes=size,
                    file_type=suffix[1:],
                )
                if duplicate:
                    return {
                        "document_id": found.id,
                        "existing_document_id": found.id,
                        "file_name": filename,
                        "status": found.status,
                    }
                os.replace(temporary, target)
                moved = True
            return {"document_id": document_id, "file_name": filename, "status": "pending"}
        except UnicodeDecodeError as exc:
            raise ServiceError(Code.DOCUMENT_PARSE_FAILED, "文本文件必须使用 UTF-8。") from exc
        except Exception:
            if moved:
                target.unlink(missing_ok=True)
            raise
        finally:
            temporary.unlink(missing_ok=True)

    def delete_knowledge_base(self, actor: Actor, kb_id: str):
        with self.store.read() as db:
            require_role(db.role(kb_id, actor.user_id), "owner")
        try:
            with self.chroma.lock(kb_id, timeout=0):
                with self.store.write() as db:
                    require_role(db.role(kb_id, actor.user_id), "owner")
                    if db.has_active_jobs(kb_id):
                        raise ServiceError(
                            Code.DOCUMENT_BUSY, "库内有文件正在处理，请完成后再删除。", status=409
                        )
                    docs = db.list_documents(kb_id)
                    version = db.knowledge_base(kb_id).index_version
                    has_index = version is not None or db.has_indexed_files(kb_id)
                    db.mark_library_files_deleted(kb_id)
                # External cleanup is retryable and must not hold SQLite's write lock.
                if has_index:
                    try:
                        self.chroma.drop(kb_id, version)
                    except ServiceError as exc:
                        raise ServiceError(
                            exc.code, "已停止共享，向量索引清理失败，请重试删除。", status=exc.status
                        ) from exc
                for doc in docs:
                    (self.settings.uploads_dir / doc.stored_name).unlink(missing_ok=True)
                with self.store.write() as db:
                    for doc in docs:
                        db.finish_delete(doc.id)
                    if db.list_documents(kb_id):
                        raise ServiceError(
                            Code.CONFLICT, "删除期间有新文件上传，请检查后重试。", status=409
                        )
                    db.archive_library(kb_id)
        except Timeout as exc:
            raise ServiceError(Code.DOCUMENT_BUSY, "知识库正在更新索引，请稍后重试。", status=409) from exc
        except OSError as exc:
            raise ServiceError(Code.STORAGE_ERROR, "原文件清理未完成，请重试删除。", status=500) from exc

    def delete(self, actor: Actor, kb_id: str, ids: list[str]):
        with self.store.read() as db:
            require_role(db.role(kb_id, actor.user_id), "owner")
        try:
            with self.chroma.lock(kb_id, timeout=0):
                return [self._delete_one(actor, kb_id, doc_id) for doc_id in dict.fromkeys(ids)]
        except Timeout as exc:
            raise ServiceError(Code.DOCUMENT_BUSY, "知识库正在更新索引，请稍后重试。", status=409) from exc

    def _delete_one(self, actor, kb_id, document_id):
        with self.store.write() as db:
            require_role(db.role(kb_id, actor.user_id), "owner")
            doc = db.document(document_id)
            if doc is None or doc.knowledge_base_id != kb_id:
                return {
                    "document_id": document_id,
                    "outcome": "not_found",
                    "message": "文件不存在。",
                }
            if db.is_processing(document_id):
                return {
                    "document_id": document_id,
                    "outcome": "failed",
                    "message": "文件正在处理。",
                }
            version = db.knowledge_base(kb_id).index_version
            db.update_document(
                doc.id,
                status="deleted",
                deleted_at=doc.deleted_at or utc_now(),
                last_error_code=int(Code.DOCUMENT_BUSY),
                last_error="删除未完成，可重试。",
            )
        try:
            self.chroma.delete(kb_id, doc.index_key or document_id, version)
            (self.settings.uploads_dir / doc.stored_name).unlink(missing_ok=True)
        except (ServiceError, OSError):
            return {
                "document_id": document_id,
                "outcome": "failed",
                "message": "文件删除失败，可重试。",
            }
        with self.store.write() as db:
            db.finish_delete(document_id)
        return {"document_id": document_id, "outcome": "deleted", "message": ""}
