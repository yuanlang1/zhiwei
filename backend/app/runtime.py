from functools import lru_cache

from filelock import FileLock, Timeout
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.application.admin import AdminService
from app.application.conversations import ConversationService
from app.application.documents import DocumentsService
from app.application.identity import IdentityService
from app.application.processing import ProcessingService
from app.application.retrieval import RetrievalService
from app.config import Settings, get_settings
from app.infrastructure.db.admin_repository import AdminRepository
from app.infrastructure.db.conversation_repository import ConversationRepository
from app.infrastructure.db.document_repository import DocumentRepository
from app.infrastructure.db.identity_repository import IdentityRepository
from app.infrastructure.db.repositories import RepositoryStore
from app.infrastructure.db.session import SessionFactory, database_engine
from app.infrastructure.embedding import Embeddings
from app.infrastructure.parsing import parse_chunks
from app.infrastructure.retrieval.chroma import ChromaIndex


class Runtime:
    def __init__(self, settings: Settings, *, client=None, embeddings=None):
        self.settings = settings
        settings.uploads_dir.mkdir(parents=True, exist_ok=True)
        settings.tmp_dir.mkdir(parents=True, exist_ok=True)
        self.engine = database_engine(settings.data_dir / "metadata.sqlite3")
        self.sessions = SessionFactory(self.engine)
        self.embeddings = embeddings or Embeddings(settings)
        self.chroma = ChromaIndex(settings, client)
        document_store = RepositoryStore(self.sessions, DocumentRepository)
        self.identity = IdentityService(RepositoryStore(self.sessions, IdentityRepository))
        self.admin = AdminService(RepositoryStore(self.sessions, AdminRepository), self.health)
        self.documents = DocumentsService(settings, document_store, self.chroma)
        self.processing = ProcessingService(
            settings, document_store, self.embeddings, self.chroma, parse_chunks
        )
        self.retrieval = RetrievalService(document_store, self.embeddings, self.chroma)
        self.conversations = ConversationService(
            RepositoryStore(self.sessions, ConversationRepository), self.retrieval
        )

    def worker_lock(self):
        return FileLock(self.settings.data_dir / "worker.lock", timeout=0)

    def health(self):
        try:
            with self.sessions() as db:
                sqlite = db.scalar(text("SELECT 1")) == 1
        except SQLAlchemyError:
            sqlite = False
        try:
            with self.worker_lock():
                worker = False
        except Timeout:
            worker = True
        return {
            "fastapi": True,
            "sqlite": sqlite,
            "chroma": self.chroma.healthy(),
            "worker": worker,
        }

    def close(self):
        self.embeddings.close()
        self.engine.dispose()


@lru_cache
def get_runtime() -> Runtime:
    return Runtime(get_settings())
