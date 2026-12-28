import sqlite3

from sqlalchemy import inspect, select

from app.application.identity import IdentityService
from app.infrastructure.db.identity_repository import IdentityRepository
from app.infrastructure.db.migrate import upgrade
from app.infrastructure.db.models import Document
from app.infrastructure.db.repositories import RepositoryStore
from app.infrastructure.db.session import SessionFactory, database_engine
from app.manage import import_legacy


def test_legacy_database_can_be_imported_once_without_losing_source(tmp_path):
    path = tmp_path / "metadata.sqlite3"
    with sqlite3.connect(path) as legacy:
        legacy.executescript("""
            CREATE TABLE documents (
                id TEXT PRIMARY KEY, filename TEXT, stored_name TEXT, content_hash TEXT,
                size_bytes INTEGER, file_type TEXT, uploaded_at TEXT
            );
            CREATE TABLE index_jobs (id TEXT PRIMARY KEY);
            INSERT INTO documents VALUES (
                'old-id','notes.txt','old-id.txt','hash',5,'txt','2026-10-19T00:00:00Z'
            );
        """)
    engine = database_engine(path)
    upgrade(engine)
    factory = SessionFactory(engine)
    identity = IdentityService(RepositoryStore(factory, IdentityRepository))
    kb_id = identity.create_user("import-owner", "test-import-password")
    assert import_legacy(engine, "import-owner") == 1
    assert import_legacy(engine, "import-owner") == 0
    with factory() as db:
        doc = db.scalar(select(Document))
        assert (doc.id, doc.uploaded_at) == ("old-id", "2026-10-19T00:00:00Z")
        assert doc.knowledge_base_id == kb_id and doc.status == "pending"
    assert inspect(engine).has_table("legacy_documents")
    engine.dispose()
