"""System roles, credential rotation, library moderation and audit records."""

import sqlalchemy as sa
from alembic import op

revision = "0004_admin"
down_revision = "0003_library_sharing"


def upgrade():
    op.add_column(
        "users", sa.Column("system_role", sa.String(), nullable=False, server_default="user")
    )
    op.add_column("users", sa.Column("last_login_at", sa.String()))
    op.add_column(
        "users",
        sa.Column("must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "knowledge_bases",
        sa.Column("moderation_status", sa.String(), nullable=False, server_default="active"),
    )
    op.add_column("knowledge_bases", sa.Column("suspended_reason", sa.String()))
    op.create_table(
        "admin_logs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("admin_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("target_type", sa.String(), nullable=False),
        sa.Column("target_id", sa.String(36)),
        sa.Column("result", sa.String(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
    )


def downgrade():
    op.drop_table("admin_logs")
    for col in ("suspended_reason", "moderation_status"):
        op.drop_column("knowledge_bases", col)
    for col in ("must_change_password", "last_login_at", "system_role"):
        op.drop_column("users", col)
