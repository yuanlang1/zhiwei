from dataclasses import dataclass

from sqlalchemy import func, select, update
from sqlalchemy.orm import aliased

from app.infrastructure.db.models import Chunk, Citation, Conversation, Document, Message
from app.infrastructure.db.repositories import conversation_for, record, role_for


@dataclass
class ConversationRepository:
    db: object

    def role(self, kb_id, user_id):
        return role_for(self.db, kb_id, user_id)

    def conversation(self, conversation_id, user_id):
        return record(conversation_for(self.db, conversation_id, user_id))

    def create(self, **fields):
        row = Conversation(**fields)
        self.db.add(row)
        self.db.flush()
        return record(row)

    def list(self, kb_id, user_id, offset, limit):
        rows = self.db.scalars(
            select(Conversation)
            .where(
                Conversation.knowledge_base_id == kb_id,
                Conversation.user_id == user_id,
            )
            .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return [record(row) for row in rows]

    def message(self, message_id):
        return record(self.db.get(Message, message_id))

    def messages(self, conversation_id):
        rows = self.db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at, Message.role.desc(), Message.id)
        )
        return [record(row) for row in rows]

    def recent_turns(self, conversation_id, limit):
        answer = aliased(Message)
        return self.db.execute(
            select(Message.content, answer.content)
            .join(answer, answer.reply_to_message_id == Message.id)
            .where(
                Message.conversation_id == conversation_id,
                Message.status == "completed",
                answer.status == "completed",
            )
            .order_by(answer.created_at.desc(), answer.id.desc())
            .limit(limit)
        ).all()

    def has_ready_documents(self, kb_id):
        return self.db.scalar(
            select(
                select(Document.id)
                .where(
                    Document.knowledge_base_id == kb_id,
                    Document.status == "ready",
                    Document.deleted_at.is_(None),
                )
                .exists()
            )
        )

    def by_request(self, conversation_id, request_id):
        return record(
            self.db.scalar(
                select(Message).where(
                    Message.conversation_id == conversation_id,
                    Message.client_request_id == request_id,
                )
            )
        )

    def running(self, conversation_id):
        return (
            self.db.scalar(
                select(Message.id).where(
                    Message.conversation_id == conversation_id,
                    Message.status == "running",
                )
            )
            is not None
        )

    def create_message(self, **fields):
        row = Message(**fields)
        self.db.add(row)
        self.db.flush()
        return record(row)

    def update_message(self, message_id, status):
        self.db.execute(update(Message).where(Message.id == message_id).values(status=status))

    def touch(self, conversation_id, now):
        self.db.execute(
            update(Conversation).where(Conversation.id == conversation_id).values(updated_at=now)
        )

    def fail_running(self, message_id=None):
        statement = update(Message).where(Message.status == "running")
        if message_id is not None:
            statement = statement.where(Message.id == message_id)
        self.db.execute(statement.values(status="failed"))

    def answer_to(self, message_id):
        return record(
            self.db.scalar(select(Message).where(Message.reply_to_message_id == message_id))
        )

    def live_chunk(self, chunk_id, kb_id):
        return (
            self.db.scalar(
                select(Chunk.id)
                .join(Document, Document.id == Chunk.document_id)
                .where(
                    Chunk.id == chunk_id,
                    Document.knowledge_base_id == kb_id,
                    Document.status == "ready",
                    Document.deleted_at.is_(None),
                )
            )
            is not None
        )

    def add_citation(self, **fields):
        self.db.add(Citation(**fields))
        self.db.flush()

    def citations(self, message_id):
        rows = self.db.execute(
            select(Citation, Document.id, Document.deleted_at)
            .outerjoin(Chunk, Chunk.id == Citation.chunk_id)
            .outerjoin(
                Document,
                Document.id
                == func.coalesce(
                    Chunk.document_id, Citation.locator_snapshot["document_id"].as_string()
                ),
            )
            .where(Citation.answer_message_id == message_id)
            .order_by(Citation.citation_order)
        )
        return [
            (record(citation), doc_id if deleted_at is None else None)
            for citation, doc_id, deleted_at in rows
        ]
