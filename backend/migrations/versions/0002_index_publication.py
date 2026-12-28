"""Track published index versions and new processing request intent."""

import sqlalchemy as sa
from alembic import op

revision = "0002_index_publication"
down_revision = "0001_multiuser"


def upgrade():
    op.add_column("knowledge_bases", sa.Column("index_version", sa.String(36)))
    op.add_column("documents", sa.Column("index_key", sa.String(36)))
    op.add_column("processing_jobs", sa.Column("reprocess", sa.Boolean()))


def downgrade():
    op.drop_column("processing_jobs", "reprocess")
    op.drop_column("documents", "index_key")
    op.drop_column("knowledge_bases", "index_version")
