"""Preserve each public source version's citation title."""

import sqlalchemy as sa

from alembic import op

revision = "20261224_0009"
down_revision = "20261223_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("source_versions", sa.Column("title", sa.String(1024)))
    op.execute(
        "UPDATE source_versions SET title = sources.title "
        "FROM sources WHERE source_versions.source_id = sources.id"
    )


def downgrade() -> None:
    op.drop_column("source_versions", "title")
