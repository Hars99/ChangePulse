"""Add public repository registry and unique Slack channel assignments."""

import sqlalchemy as sa

from alembic import op

revision = "20261204_0007"
down_revision = "20261203_0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "public_repositories",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner", sa.String(255), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("slack_channel_id", sa.String(255), nullable=False, unique=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.UniqueConstraint("owner", "name", name="uq_public_repositories_name"),
    )


def downgrade() -> None:
    op.drop_table("public_repositories")
