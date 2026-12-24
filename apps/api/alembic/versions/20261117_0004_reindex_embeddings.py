"""Rebuild derived chunks for the 384-dimension local embedding model.

Revision ID: 20261117_0004
Revises: 20261117_0003
"""
from collections.abc import Sequence

from alembic import op

revision: str = "20261117_0004"
down_revision: str | None = "20261117_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None
def upgrade() -> None:
    op.execute("DELETE FROM chunks")
    op.execute("UPDATE source_versions SET indexed_at = NULL")
    op.execute("ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(384)")
def downgrade() -> None:
    op.execute("DELETE FROM chunks")
    op.execute("UPDATE source_versions SET indexed_at = NULL")
    op.execute("ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(64)")
