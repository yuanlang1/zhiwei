from dataclasses import dataclass

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.dialects.sqlite import insert

from app.domain.data import new_id, utc_now
from app.error_codes import Code
from app.infrastructure.db.models import Chunk, Citation, Document, KnowledgeBase, ProcessingJob
from app.infrastructure.db.repositories import record, role_for, scoped_documents
from app.infrastructure.retrieval.fts import delete_terms, put_terms, search_terms


@dataclass
class DocumentRepository:
    db: object

    def role(self, kb_id, user_id):
        return role_for(self.db, kb_id, user_id)

    def knowledge_base(self, kb_id):
        return record(self.db.get(KnowledgeBase, kb_id))

    def publish_index(self, kb_id, version):
        self.db.execute(
            update(KnowledgeBase).where(KnowledgeBase.id == kb_id).values(index_version=version)
        )

    def list_documents(self, kb_id):
        rows = self.db.scalars(
            select(Document)
            .where(
                Document.knowledge_base_id == kb_id,
                Document.deleted_at.is_(None) | Document.last_error.is_not(None),
            )
            .order_by(Document.uploaded_at.desc(), Document.id)
        )
        return [record(row) for row in rows]

    def document(self, document_id):
        return record(self.db.get(Document, document_id))

    def has_active_jobs(self, kb_id):
        return self.db.scalar(
            select(ProcessingJob.id)
            .join(Document)
            .where(
                Document.knowledge_base_id == kb_id,
                ProcessingJob.status.in_(("queued", "running")),
            )
            .limit(1)
        ) is not None

    def has_indexed_files(self, kb_id):
        return self.db.scalar(
            select(Document.id)
            .where(Document.knowledge_base_id == kb_id, Document.indexed_at.is_not(None))
            .limit(1)
        ) is not None

    def mark_library_files_deleted(self, kb_id):
        self.db.execute(update(KnowledgeBase).where(KnowledgeBase.id == kb_id).values(visibility="private"))
        self.db.execute(
            update(Document)
            .where(Document.knowledge_base_id == kb_id, Document.deleted_at.is_(None))
            .values(
                status="deleted", deleted_at=utc_now(),
                last_error_code=int(Code.DOCUMENT_BUSY), last_error="删除未完成，可重试。",
            )
        )

    def archive_library(self, kb_id):
        # Preserve conversation foreign keys while releasing the owner's unique name.
        self.db.execute(
            update(KnowledgeBase).where(KnowledgeBase.id == kb_id).values(
                deleted_at=utc_now(), name=f"已删除-{new_id()}", visibility="private", index_version=None
            )
        )

    def reprocessing_ids(self, kb_id):
        return set(self.db.scalars(
            select(ProcessingJob.document_id)
            .join(Document)
            .where(
                Document.knowledge_base_id == kb_id,
                Document.status == "ready",
                ProcessingJob.status.in_(("queued", "running")),
            )
        ))

    def latest_job(self, document_id):
        row = self.db.scalar(
            select(ProcessingJob)
            .where(ProcessingJob.document_id == document_id)
            .order_by(ProcessingJob.attempt.desc())
            .limit(1)
        )
        return record(row)

    def add_document(self, **fields):
        new = self.db.scalar(
            insert(Document)
            .values(**fields)
            .on_conflict_do_nothing(
                index_elements=[Document.knowledge_base_id, Document.content_hash],
                index_where=Document.deleted_at.is_(None),
            )
            .returning(Document)
        )
        if new is not None:
            return record(new), False
        existing = self.db.scalar(
            scoped_documents(fields["knowledge_base_id"]).where(
                Document.content_hash == fields["content_hash"]
            )
        )
        return record(existing), True

    def update_document(self, document_id, **fields):
        self.db.execute(update(Document).where(Document.id == document_id).values(**fields))

    def finish_delete(self, document_id):
        chunk_ids = select(Chunk.id).where(Chunk.document_id == document_id)
        self.db.execute(
            update(Citation)
            .where(Citation.chunk_id.in_(chunk_ids))
            .values(source_status="unavailable")
        )
        self._remove_chunks(document_id)
        self.update_document(
            document_id, index_key=None, vector_count=0, last_error=None, last_error_code=None
        )

    def pending(self, kb_id):
        return [
            row.id
            for row in self.db.scalars(
                scoped_documents(kb_id).where(Document.status.in_(("pending", "failed")))
            )
        ]

    def job_by_key(self, key):
        return record(
            self.db.scalar(select(ProcessingJob).where(ProcessingJob.idempotency_key == key))
        )

    def is_processing(self, document_id):
        return self.db.scalar(
            select(ProcessingJob.id).where(
                ProcessingJob.document_id == document_id,
                ProcessingJob.status.in_(("queued", "running")),
            )
        ) is not None

    def queue(self, document_id, user_id, key, *, reprocess=False):
        attempt = self.db.scalar(
            select(func.max(ProcessingJob.attempt)).where(ProcessingJob.document_id == document_id)
        )
        task = ProcessingJob(
            document_id=document_id,
            requested_by=user_id,
            attempt=(attempt or 0) + 1,
            reprocess=reprocess,
        )
        if key is not None:
            task.idempotency_key = key
        self.update_document(
            document_id,
            status=case((Document.status == "ready", "ready"), else_="processing"),
            last_error=None,
            last_error_code=None,
        )
        self.db.add(task)
        self.db.flush()
        return record(task)

    def recover_jobs(self):
        self.db.execute(
            update(ProcessingJob)
            .where(ProcessingJob.status == "running")
            .values(status="queued", started_at=None)
        )

    def next_job(self, blocked):
        return self.db.execute(
            select(ProcessingJob.id, Document.knowledge_base_id)
            .join(Document, Document.id == ProcessingJob.document_id)
            .where(ProcessingJob.status == "queued", Document.knowledge_base_id.not_in(blocked))
            .order_by(ProcessingJob.created_at, ProcessingJob.id)
            .limit(1)
        ).first()

    def claim_job(self, job_id):
        row = self.db.scalar(
            update(ProcessingJob)
            .where(ProcessingJob.id == job_id)
            .values(status="running", started_at=utc_now())
            .returning(ProcessingJob)
        )
        return record(row)

    def fail_job(self, job, code, message):
        self.update_document(
            job.document_id,
            status=case((Document.status == "ready", "ready"), else_="failed"),
            last_error_code=code,
            last_error=message,
        )
        self.db.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job.id)
            .values(
                status="failed",
                error_code=code,
                error_message=message,
                finished_at=utc_now(),
            )
        )

    def finish_job(self, job, chunks):
        # Keep the original file link when replacing the chunk cited by an older answer.
        chunk_ids = select(Chunk.id).where(Chunk.document_id == job.document_id)
        self.db.execute(
            update(Citation)
            .where(Citation.chunk_id.in_(chunk_ids))
            .values(
                locator_snapshot=func.json_set(
                    Citation.locator_snapshot, "$.document_id", job.document_id
                )
            )
        )
        self._remove_chunks(job.document_id)
        self.db.add_all(Chunk(**vars(chunk)) for chunk in chunks)
        for chunk in chunks:
            put_terms(self.db, chunk.id, chunk.content)
        finished = utc_now()
        self.update_document(
            job.document_id, status="ready", indexed_at=finished, index_key=job.id,
            vector_count=len(chunks),
        )
        self.db.execute(
            update(ProcessingJob)
            .where(ProcessingJob.id == job.id)
            .values(
                status="completed",
                finished_at=finished,
            )
        )

    def _remove_chunks(self, document_id):
        delete_terms(self.db, document_id)
        self.db.execute(delete(Chunk).where(Chunk.document_id == document_id))

    @staticmethod
    def _ready_query(kb_id, filename=None):
        query = scoped_documents(kb_id).where(Document.status == "ready")
        return query.where(Document.filename == filename) if filename is not None else query

    def ready_index_keys(self, kb_id, filename=None):
        return list(
            self.db.scalars(
                self._ready_query(kb_id, filename).with_only_columns(
                    func.coalesce(Document.index_key, Document.id)
                )
            )
        )

    def rebuild_chunks(self, kb_id):
        return self.db.execute(
            select(func.coalesce(Document.index_key, Document.id), Chunk.id, Chunk.content)
            .join(Document, Document.id == Chunk.document_id)
            .where(Document.id.in_(self._ready_query(kb_id).with_only_columns(Document.id)))
            .order_by(Document.id, Chunk.ordinal)
        ).all()

    def lexical(self, kb_id, query, filename, limit):
        return search_terms(self.db, kb_id, query, filename, limit)

    def excerpts(self, kb_id, filename, chunk_ids):
        rows = self.db.execute(
            select(Chunk, Document)
            .join(Document, Document.id == Chunk.document_id)
            .where(
                Chunk.id.in_(chunk_ids),
                Document.id.in_(self._ready_query(kb_id, filename).with_only_columns(Document.id)),
            )
        )
        return {chunk.id: (record(chunk), record(doc)) for chunk, doc in rows}
