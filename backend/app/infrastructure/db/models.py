from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKey,
    Index,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.domain.data import new_id, utc_now


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    password_hash: Mapped[str]
    system_role: Mapped[str] = mapped_column(default="user", server_default="user")
    last_login_at: Mapped[str | None]
    must_change_password: Mapped[bool] = mapped_column(default=False, server_default=text("0"))
    status: Mapped[str] = mapped_column(default="active")
    created_at: Mapped[str] = mapped_column(default=utc_now)


class AdminLog(Base):
    __tablename__ = "admin_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    admin_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str]
    target_type: Mapped[str]
    target_id: Mapped[str | None] = mapped_column(String(36))
    result: Mapped[str]
    created_at: Mapped[str] = mapped_column(default=utc_now)


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[int]
    revoked_at: Mapped[int | None]


class KnowledgeBase(Base):
    __tablename__ = "knowledge_bases"
    __table_args__ = (UniqueConstraint("owner_id", "name"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(100))
    moderation_status: Mapped[str] = mapped_column(default="active", server_default="active")
    suspended_reason: Mapped[str | None]
    visibility: Mapped[str] = mapped_column(default="private")
    created_at: Mapped[str] = mapped_column(default=utc_now)
    index_version: Mapped[str | None] = mapped_column(String(36))
    deleted_at: Mapped[str | None]


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (
        CheckConstraint("role IN ('owner','editor','viewer')", name="role"),
        Index("ix_memberships_user", "user_id", "knowledge_base_id"),
    )

    knowledge_base_id: Mapped[str] = mapped_column(
        ForeignKey("knowledge_bases.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), primary_key=True)
    role: Mapped[str]
    created_at: Mapped[str] = mapped_column(default=utc_now)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        Index(
            "uq_documents_active_hash",
            "knowledge_base_id",
            "content_hash",
            unique=True,
            sqlite_where=text("deleted_at IS NULL"),
        ),
        Index("ix_documents_kb_state", "knowledge_base_id", "status", "uploaded_at"),
        CheckConstraint("size_bytes > 0 AND size_bytes <= 52428800", name="size"),
        CheckConstraint(
            "status IN ('pending','processing','ready','failed','deleted')", name="status"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    knowledge_base_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"))
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    filename: Mapped[str] = mapped_column(String(255))
    stored_name: Mapped[str] = mapped_column(unique=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int]
    file_type: Mapped[str]
    uploaded_at: Mapped[str] = mapped_column(default=utc_now)
    indexed_at: Mapped[str | None]
    index_key: Mapped[str | None] = mapped_column(String(36))
    vector_count: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(default="pending")
    deleted_at: Mapped[str | None]
    last_error_code: Mapped[int | None]
    last_error: Mapped[str | None]


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (
        Index(
            "uq_processing_jobs_active",
            "document_id",
            unique=True,
            sqlite_where=text("status IN ('queued','running')"),
        ),
        Index("ix_processing_jobs_queue", "status", "created_at"),
        UniqueConstraint("document_id", "attempt"),
        CheckConstraint(
            "status IN ('queued','running','completed','failed','interrupted')", name="status"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    requested_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    idempotency_key: Mapped[str] = mapped_column(String(36), unique=True, default=new_id)
    reprocess: Mapped[bool | None]
    status: Mapped[str] = mapped_column(default="queued")
    attempt: Mapped[int]
    created_at: Mapped[str] = mapped_column(default=utc_now)
    started_at: Mapped[str | None]
    finished_at: Mapped[str | None]
    error_code: Mapped[int | None]
    error_message: Mapped[str | None]


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (UniqueConstraint("document_id", "ordinal"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    ordinal: Mapped[int]
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    locator: Mapped[dict] = mapped_column(JSON)


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        Index("ix_conversations_owner_kb", "user_id", "knowledge_base_id", "updated_at", "id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    knowledge_base_id: Mapped[str] = mapped_column(ForeignKey("knowledge_bases.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    thread_id: Mapped[str] = mapped_column(String(36), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[str] = mapped_column(default=utc_now)
    updated_at: Mapped[str] = mapped_column(default=utc_now)


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("conversation_id", "client_request_id"),
        Index("ix_messages_conversation_order", "conversation_id", "created_at", "id"),
        CheckConstraint("role IN ('user','assistant')", name="role"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    role: Mapped[str]
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str]
    client_request_id: Mapped[str | None] = mapped_column(String(36))
    reply_to_message_id: Mapped[str | None] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), unique=True
    )
    created_at: Mapped[str] = mapped_column(default=utc_now)


class Citation(Base):
    __tablename__ = "citations"
    __table_args__ = (UniqueConstraint("answer_message_id", "citation_order"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    answer_message_id: Mapped[str] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    chunk_id: Mapped[str | None] = mapped_column(
        ForeignKey("chunks.id", ondelete="SET NULL"), index=True
    )
    citation_order: Mapped[int]
    file_name_snapshot: Mapped[str]
    locator_snapshot: Mapped[dict] = mapped_column(JSON)
    excerpt: Mapped[str] = mapped_column(Text)
    source_status: Mapped[str] = mapped_column(default="available")
