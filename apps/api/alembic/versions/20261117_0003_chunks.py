"""Create searchable public source chunks.

Revision ID: 20261117_0003
Revises: 20261116_0002
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20261117_0003"
down_revision: str | None = "20261116_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""CREATE TABLE chunks (
        id uuid PRIMARY KEY, source_version_id uuid NOT NULL REFERENCES source_versions(id), ordinal integer NOT NULL,
        text text NOT NULL, embedding vector(64) NOT NULL, tsv tsvector NOT NULL, token_count integer NOT NULL,
        citation_locator varchar(255) NOT NULL, CONSTRAINT uq_chunks_version_ordinal UNIQUE (source_version_id, ordinal)
    )""")
    op.execute("CREATE INDEX ix_chunks_tsv ON chunks USING gin (tsv)")


def downgrade() -> None:
    op.drop_table("chunks")
