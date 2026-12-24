"""Persist public source bodies and protect the active version invariant.

Revision ID: 20261116_0002
Revises: 20261116_0001
Create Date: 2026-11-16 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261116_0002"
down_revision: str | None = "20261116_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add permitted normalized content and one-current-version protection."""

    op.add_column(
        "source_versions",
        sa.Column("body", sa.Text(), nullable=False, server_default=""),
    )
    op.create_index(
        "uq_source_versions_current",
        "source_versions",
        ["source_id"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )


def downgrade() -> None:
    """Remove the Phase 02 source-content and active-version additions."""

    op.drop_index("uq_source_versions_current", table_name="source_versions")
    op.drop_column("source_versions", "body")
