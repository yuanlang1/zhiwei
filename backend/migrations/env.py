from alembic import context

from app.config import get_settings
from app.infrastructure.db.models import Base
from app.infrastructure.db.session import database_engine


def run(connection):
    context.configure(connection=connection, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


connection = context.config.attributes.get("connection")
if connection is not None:
    run(connection)
else:
    engine = database_engine(get_settings().data_dir / "metadata.sqlite3")
    with engine.begin() as connection:
        run(connection)
    engine.dispose()
