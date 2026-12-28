from contextlib import contextmanager
from types import SimpleNamespace

from sqlalchemy import case, inspect, select
from sqlalchemy.exc import SQLAlchemyError

from app.error_codes import StorageFailure
from app.infrastructure.db.models import Conversation, Document, KnowledgeBase


def record(row):
    if row is None:
        return None
    return SimpleNamespace(
        **{column.key: getattr(row, column.key) for column in inspect(type(row)).columns}
    )


class RepositoryStore:
    def __init__(self, sessions, repository):
        self.sessions, self.repository = sessions, repository

    @contextmanager
    def read(self):
        with self.sessions() as db:
            yield self.repository(db)

    @contextmanager
    def write(self):
        try:
            with self.sessions.begin() as db:
                yield self.repository(db)
        except SQLAlchemyError as exc:
            raise StorageFailure from exc


def library_role(user_id: str):
    return case(
        (KnowledgeBase.deleted_at.is_not(None), None),
        (KnowledgeBase.owner_id == user_id, "owner"),
        (
            (KnowledgeBase.visibility == "public") & (KnowledgeBase.moderation_status == "active"),
            "viewer",
        ),
    )


def role_for(db, knowledge_base_id: str, user_id: str) -> str | None:
    return db.scalar(select(library_role(user_id)).where(KnowledgeBase.id == knowledge_base_id))


def scoped_documents(knowledge_base_id: str):
    return select(Document).where(
        Document.knowledge_base_id == knowledge_base_id,
        Document.deleted_at.is_(None),
    )


def conversation_for(db, conversation_id: str, user_id: str):
    return db.scalar(
        select(Conversation)
        .join(KnowledgeBase)
        .where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
            library_role(user_id).is_not(None),
        )
    )
