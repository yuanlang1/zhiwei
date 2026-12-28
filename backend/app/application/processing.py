from contextlib import ExitStack, suppress
from hashlib import sha256
from itertools import groupby
from uuid import NAMESPACE_URL, uuid5

from filelock import Timeout

from app.domain.access import Actor, require_role
from app.domain.data import TextChunk, new_id
from app.error_codes import Code, ServiceError, StorageFailure


class ProcessingService:
    def __init__(self, settings, store, embeddings, chroma, parse_chunks):
        self.settings, self.store = settings, store
        self.embeddings, self.chroma = embeddings, chroma
        self.parse_chunks = parse_chunks

    def submit(
        self, actor: Actor, kb_id: str, document_id=None, request_id=None, *, reprocess=False
    ):
        with self.store.write() as db:
            require_role(db.role(kb_id, actor.user_id), "owner")
            if not document_id:
                return [db.queue(doc_id, actor.user_id, None) for doc_id in db.pending(kb_id)]
            doc = db.document(document_id)
            if doc is None or doc.knowledge_base_id != kb_id or doc.deleted_at is not None:
                raise ServiceError(Code.DOCUMENT_NOT_FOUND, "文件不存在。", status=404)
            if request_id and (existing := db.job_by_key(request_id)):
                if existing.document_id == document_id and existing.reprocess in (None, reprocess):
                    return [existing]
                raise ServiceError(Code.CONFLICT, "此请求编号已用于不同的处理参数。", status=409)
            ready_pdf = reprocess and doc.status == "ready" and doc.file_type == "pdf"
            if (
                not ready_pdf and doc.status not in ("pending", "failed")
            ) or db.is_processing(document_id):
                raise ServiceError(Code.DOCUMENT_BUSY, "此文件当前无需处理。", status=409)
            return [db.queue(document_id, actor.user_id, request_id, reprocess=reprocess)]

    def recover(self):
        with self.store.write() as db:
            db.recover_jobs()

    def process_next(self) -> bool:
        with ExitStack() as locks:
            with self.store.write() as db:
                blocked = []
                while next_job := db.next_job(blocked):
                    job_id, kb_id = next_job
                    try:
                        locks.enter_context(self.chroma.lock(kb_id, timeout=0))
                    except Timeout:
                        blocked.append(kb_id)
                        continue
                    break
                else:
                    return False
                job = db.claim_job(job_id)
                doc = db.document(job.document_id)
                version = db.knowledge_base(kb_id).index_version
            try:
                self.chroma.delete(kb_id, job.id, version)
                self._index(doc, job, version)
            except (ServiceError, StorageFailure) as exc:
                with self.store.write() as db:
                    if isinstance(exc, ServiceError):
                        db.fail_job(job, int(exc.code), exc.message)
                    else:
                        db.fail_job(job, int(Code.STORAGE_ERROR), "索引保存失败，请重试。")
                with suppress(ServiceError):
                    self.chroma.delete(kb_id, job.id, version)
            else:
                if doc.status == "ready":
                    with suppress(ServiceError):
                        self.chroma.delete(kb_id, doc.index_key or doc.id, version)
        return True

    def _index(self, doc, job, version):
        parsed = self.parse_chunks(
            self.settings.uploads_dir / doc.stored_name,
            self.settings.chunk_size,
            self.settings.chunk_overlap,
        )
        chunks = []
        for ordinal, item in enumerate(parsed):
            text, page = item["text"], item["page"]
            content_hash = sha256(text.encode()).hexdigest()
            chunks.append(
                TextChunk(
                    id=str(
                        uuid5(NAMESPACE_URL, f"zhiwei/{job.id}/{ordinal}/{page}/{content_hash}")
                    ),
                    document_id=doc.id,
                    ordinal=ordinal,
                    content=text,
                    content_hash=content_hash,
                    locator={"page": page, "ordinal": ordinal + 1},
                )
            )
        self._write_vectors(doc.knowledge_base_id, job.id, [(c.id, c.content) for c in chunks], version)
        with self.store.write() as db:
            db.finish_job(job, chunks)

    def _write_vectors(self, kb_id, index_key, chunks, version):
        for offset in range(0, len(chunks), 32):
            ids, texts = zip(*chunks[offset : offset + 32], strict=True)
            self.chroma.put(kb_id, index_key, list(ids), self.embeddings.dense(list(texts)), version)

    def rebuild_index(self, kb_id):
        with self.chroma.lock(kb_id):
            with self.store.read() as db:
                library = db.knowledge_base(kb_id)
                if library is None or library.deleted_at is not None:
                    raise ServiceError(Code.NOT_FOUND, "知识库不存在。", status=404)
                # ponytail: materialize one library's active chunks for the rebuild snapshot.
                chunks = db.rebuild_chunks(kb_id)
            version = new_id()
            try:
                self.chroma.create(kb_id, version)
                for index_key, rows in groupby(chunks, key=lambda row: row[0]):
                    self._write_vectors(kb_id, index_key, [(row[1], row[2]) for row in rows], version)
                if self.chroma.count(kb_id, version) != len(chunks):
                    raise ServiceError(Code.STORAGE_ERROR, "向量重建数量校验失败。", status=500)
                with self.store.write() as db:
                    db.publish_index(kb_id, version)
            except (Exception, KeyboardInterrupt):
                with suppress(ServiceError):
                    self.chroma.drop(kb_id, version)
                raise
            with suppress(ServiceError):
                self.chroma.drop(kb_id, library.index_version)
            return len(chunks)
