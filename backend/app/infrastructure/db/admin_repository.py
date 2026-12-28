from datetime import UTC, datetime, timedelta, timezone

from sqlalchemy import case, func, select, update
from sqlalchemy.orm import aliased

from app.infrastructure.db.document_repository import DocumentRepository
from app.infrastructure.db.identity_repository import IdentityRepository
from app.infrastructure.db.models import (
    AdminLog,
    Document,
    KnowledgeBase,
    Message,
    ProcessingJob,
    User,
)
from app.infrastructure.db.repositories import record

KB = KnowledgeBase
Job = ProcessingJob


def page(db, query, offset, limit):
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    rows = db.execute(query.offset(offset).limit(limit)).mappings()
    return {"total": total, "items": [dict(row) for row in rows]}


def containing(field, q):
    return field.icontains(q.strip(), autoescape=True)


class AdminRepository(IdentityRepository):
    def overview(self):
        local = datetime.now(timezone(timedelta(hours=8)))
        today = local.replace(hour=0, minute=0, second=0, microsecond=0)
        week = today - timedelta(days=6)

        def start(day):
            return day.astimezone(UTC).isoformat().replace("+00:00", "Z")

        def count(model, *filters):
            return self.db.scalar(select(func.count()).select_from(model).where(*filters))

        def distribution(field, *filters):
            return dict(
                self.db.execute(select(field, func.count()).where(*filters).group_by(field)).all()
            )

        live = KB.deleted_at.is_(None)
        docs = Document.deleted_at.is_(None)
        answers = (Message.role == "assistant", Message.status == "completed")
        date = func.date(Message.created_at, "+8 hours")
        daily = dict(
            self.db.execute(
                select(date, func.count())
                .where(*answers, Message.created_at >= start(week))
                .group_by(date)
            ).all()
        )
        days = [(week + timedelta(days=i)).date().isoformat() for i in range(7)]
        sizes = self.db.execute(
            select(func.sum(Document.size_bytes), func.sum(Document.vector_count)).where(docs)
        ).one()
        return {
            "users": count(User),
            "today_users": count(User, User.created_at >= start(today)),
            "disabled": count(User, User.status == "disabled"),
            "libraries": count(KB, live),
            "public": count(KB, live, KB.visibility == "public", KB.moderation_status == "active"),
            "documents": count(Document, docs),
            "states": distribution(Document.status, docs),
            "bytes": sizes[0] or 0,
            "chunks": sizes[1] or 0,
            "queued": count(Job, Job.status == "queued"),
            "answers": count(Message, *answers),
            "trend": [{"date": day, "count": daily.get(day, 0)} for day in days],
        }

    def users(self, offset, limit, q="", status=None, role=None, user_id=None):
        query = (
            select(
                User.id,
                User.username,
                User.system_role,
                User.status,
                User.created_at,
                User.last_login_at,
                User.must_change_password,
                func.count(func.distinct(KB.id)).label("libraries"),
                func.count(Document.id).label("documents"),
                func.coalesce(func.sum(Document.size_bytes), 0).label("bytes"),
            )
            .outerjoin(KB, (KB.owner_id == User.id) & KB.deleted_at.is_(None))
            .outerjoin(
                Document, (Document.knowledge_base_id == KB.id) & Document.deleted_at.is_(None)
            )
            .group_by(User.id)
            .order_by(User.created_at.desc(), User.id)
        )
        if user_id:
            query = query.where(User.id == user_id)
        if q:
            query = query.where(containing(User.username, q))
        if status:
            query = query.where(User.status == status)
        if role:
            query = query.where(User.system_role == role)
        return page(self.db, query, offset, limit)

    def libraries(self, offset, limit, q="", status=None, visibility=None):
        query = (
            select(
                KB.id,
                KB.name,
                KB.visibility,
                KB.moderation_status,
                KB.suspended_reason,
                KB.created_at,
                User.username.label("owner_name"),
                func.count(Document.id).label("documents"),
                func.count(Document.id).filter(Document.status == "ready").label("ready"),
                func.coalesce(func.sum(Document.size_bytes), 0).label("bytes"),
            )
            .join(User, User.id == KB.owner_id)
            .outerjoin(
                Document, (Document.knowledge_base_id == KB.id) & Document.deleted_at.is_(None)
            )
            .where(KB.deleted_at.is_(None))
            .group_by(KB.id)
            .order_by(KB.created_at.desc(), KB.id)
        )
        if q:
            query = query.where(containing(KB.name, q) | containing(User.username, q))
        if status:
            query = query.where(KB.moderation_status == status)
        if visibility:
            query = query.where(KB.visibility == visibility)
        return page(self.db, query, offset, limit)

    def resources(self, offset, limit, q="", status=None, kb_id=None, *, jobs=False):
        public = (KB.visibility == "public") & (KB.moderation_status == "active")
        uploader = aliased(User)
        fields = [
            uploader.username.label("uploader_name"),
            KB.name.label("library"),
            User.username.label("owner_name"),
            case((public, Document.filename)).label("file_name"),
            Document.vector_count,
        ]
        if jobs:
            last = (
                select(func.max(Job.attempt))
                .where(Job.document_id == Document.id)
                .correlate(Document)
                .scalar_subquery()
            )
            retry = (
                (Job.status == "failed")
                & (Job.attempt == last)
                & (User.status == "active")
                & (
                    (Document.status == "failed")
                    | ((Document.status == "ready") & Job.reprocess.is_(True))
                )
            )
            query = (
                select(
                    *fields,
                    Job.id,
                    Job.status,
                    Job.attempt,
                    Job.created_at,
                    Job.started_at,
                    Job.finished_at,
                    Job.error_code,
                    retry.label("can_retry"),
                )
                .select_from(Job)
                .join(Document, Document.id == Job.document_id)
                .order_by(Job.created_at.desc(), Job.id)
            )
            model = Job
        else:
            query = (
                select(
                    *fields,
                    Document.id,
                    Document.status,
                    Document.uploaded_at,
                    Document.size_bytes,
                    Document.last_error_code.label("error_code"),
                )
                .select_from(Document)
                .order_by(Document.uploaded_at.desc(), Document.id)
            )
            model = Document
        query = (
            query.join(KB, KB.id == Document.knowledge_base_id)
            .join(uploader, uploader.id == Document.uploaded_by)
            .join(User, User.id == KB.owner_id)
            .where(KB.deleted_at.is_(None), Document.deleted_at.is_(None))
        )
        if q:
            query = query.where(
                containing(model.id, q)
                | containing(KB.name, q)
                | (public & containing(Document.filename, q))
            )
        if status:
            query = query.where(model.status == status)
        if kb_id:
            query = query.where(KB.id == kb_id)
        return page(self.db, query, offset, limit)

    def logs(self, offset, limit, q=""):
        query = (
            select(
                AdminLog.id,
                AdminLog.created_at,
                AdminLog.action,
                AdminLog.target_type,
                AdminLog.target_id,
                AdminLog.result,
                User.username.label("admin_name"),
            )
            .join(User, User.id == AdminLog.admin_id)
            .order_by(AdminLog.created_at.desc(), AdminLog.id)
        )
        if q:
            query = query.where(containing(User.username, q) | containing(AdminLog.target_id, q))
        return page(self.db, query, offset, limit)

    def log(self, admin_id, action, target_type, target_id, result):
        self.db.add(
            AdminLog(
                admin_id=admin_id,
                action=action,
                target_type=target_type,
                target_id=target_id,
                result=result,
            )
        )

    def account(self, uid):
        return record(self.db.get(User, uid))

    def other_admin(self, uid):
        return self.db.scalar(
            select(User.id)
            .where(
                User.id != uid,
                User.system_role == "admin",
                User.status == "active",
                User.must_change_password.is_(False),
            )
            .limit(1)
        )

    def modify_user(self, uid, **changes):
        self.db.execute(update(User).where(User.id == uid).values(**changes))
        if changes.get("status") == "disabled":
            self.db.execute(update(KB).where(KB.owner_id == uid).values(visibility="private"))

    def library(self, kb_id):
        return record(self.db.get(KB, kb_id))

    def retry(self, job_id, actor_id):
        job = self.db.get(Job, job_id)
        if not job:
            return None
        docs = DocumentRepository(self.db)
        doc = docs.document(job.document_id)
        if doc.deleted_at or job.status != "failed" or docs.latest_job(doc.id).id != job_id:
            return None
        owner = self.db.get(User, self.db.get(KB, doc.knowledge_base_id).owner_id)
        if owner.status != "active" or not (
            doc.status == "failed" or (doc.status == "ready" and job.reprocess)
        ):
            return None
        return docs.queue(doc.id, actor_id, None, reprocess=bool(job.reprocess)).id
