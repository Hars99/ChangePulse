"""Local operator registry for the two approved public repositories."""

from __future__ import annotations

import uuid

from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

APPROVED_PUBLIC_REPOSITORIES = frozenset({"fastapi/fastapi", "php/php-src"})


class RepositoryRegistry:
    """Persist one active Slack channel per approved public repository."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def list(self) -> list[dict[str, object]]:
        with self.engine.connect() as connection:
            rows = (
                connection.execute(
                    text(
                        "SELECT id::text, owner, name, slack_channel_id, active, created_at "
                        "FROM public_repositories ORDER BY owner, name"
                    )
                )
                .mappings()
                .all()
            )
        return [dict(row) for row in rows]

    def register(self, repository: str, channel_id: str) -> dict[str, object]:
        if repository not in APPROVED_PUBLIC_REPOSITORIES:
            raise ValueError("repository_not_approved")
        if not channel_id.startswith("C") or len(channel_id) > 255 or not channel_id[1:].isalnum():
            raise ValueError("invalid_channel_id")
        owner, name = repository.split("/", 1)
        identifier = uuid.uuid4()
        try:
            with self.engine.begin() as connection:
                connection.execute(
                    text(
                        "INSERT INTO public_repositories "
                        "(id, owner, name, slack_channel_id, active) "
                        "VALUES (:id, :owner, :name, :channel, true)"
                    ),
                    {"id": identifier, "owner": owner, "name": name, "channel": channel_id},
                )
        except IntegrityError as error:
            raise ValueError("repository_or_channel_already_registered") from error
        return {
            "id": str(identifier),
            "owner": owner,
            "name": name,
            "slack_channel_id": channel_id,
            "active": True,
        }

    def disable(self, repository: str) -> bool:
        if repository not in APPROVED_PUBLIC_REPOSITORIES:
            return False
        owner, name = repository.split("/", 1)
        with self.engine.begin() as connection:
            result = connection.execute(
                text(
                    "UPDATE public_repositories SET active = false "
                    "WHERE owner = :owner AND name = :name AND active"
                ),
                {"owner": owner, "name": name},
            )
        return bool(result.rowcount)

    def resolve_channel(self, channel_id: str) -> str | None:
        with self.engine.connect() as connection:
            row = (
                connection.execute(
                    text(
                        "SELECT owner, name FROM public_repositories "
                        "WHERE slack_channel_id = :channel AND active"
                    ),
                    {"channel": channel_id},
                )
                .mappings()
                .one_or_none()
            )
        return f"{row['owner']}/{row['name']}" if row else None

    def is_active(self, repository: str) -> bool:
        """Check operator revocation before a direct repository-scoped query."""

        if repository not in APPROVED_PUBLIC_REPOSITORIES:
            return False
        owner, name = repository.split("/", 1)
        with self.engine.connect() as connection:
            return bool(
                connection.execute(
                    text(
                        "SELECT EXISTS (SELECT 1 FROM public_repositories "
                        "WHERE owner = :owner AND name = :name AND active)"
                    ),
                    {"owner": owner, "name": name},
                ).scalar_one()
            )
