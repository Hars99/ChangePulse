"""Preserve canonical links on each source version for historical citations."""

import sqlalchemy as sa

from alembic import op

revision = "20261223_0008"
down_revision = "20261204_0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("source_versions", sa.Column("canonical_url", sa.String(2048)))
    op.execute(
        "UPDATE source_versions SET canonical_url = sources.canonical_url "
        "FROM sources WHERE source_versions.source_id = sources.id"
    )


def downgrade() -> None:
    op.drop_column("source_versions", "canonical_url")
