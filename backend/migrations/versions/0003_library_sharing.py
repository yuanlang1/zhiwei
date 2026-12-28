"""Keep legacy libraries private and retain history when a library is deleted."""

import sqlalchemy as sa
from alembic import op

revision = "0003_library_sharing"
down_revision = "0002_index_publication"


def upgrade():
    op.add_column("knowledge_bases", sa.Column("deleted_at", sa.String()))
    # Previous releases never asked owners for consent to share with all accounts.
    op.execute("UPDATE knowledge_bases SET visibility = 'private' WHERE visibility <> 'private'")


def downgrade():
    op.drop_column("knowledge_bases", "deleted_at")
