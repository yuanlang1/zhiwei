from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.config import BACKEND_ROOT


def upgrade(engine) -> None:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    with engine.begin() as connection:
        existing = inspect(connection)
        if existing.has_table("documents") and not existing.has_table("alembic_version"):
            backup_legacy(connection, engine.url.database)
        config.attributes["connection"] = connection
        command.upgrade(config, "head")


def backup_legacy(connection, database):
    import sqlite3
    from pathlib import Path
    from uuid import uuid4

    path = Path(database)
    backup = path.with_name(f"metadata.before-multiuser-{uuid4().hex}.sqlite3")
    target = sqlite3.connect(backup)
    try:
        connection.connection.driver_connection.backup(target)
    finally:
        target.close()
