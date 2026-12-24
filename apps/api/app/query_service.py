"""Reusable public-evidence answer service construction."""

from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import PUBLIC_GITHUB_REPOSITORY_ALLOWLIST, Settings
from app.db import get_engine
from packages.rag.core import AnswerService, Retriever, trained_embedder
from packages.rag.providers import select_provider


def get_answer_service() -> AnswerService:
    """Build the configured public-source answer service for API and worker callers."""

    settings = Settings()
    generator = select_provider(
        settings.generation_provider,
        settings.gemini_api_key,
        settings.gemini_model,
        settings.groq_api_key,
        settings.groq_model,
    )
    return AnswerService(Retriever(get_engine(), trained_embedder().embed), generator)


def get_coverage_note(source_scopes: tuple[str, ...]) -> str:
    """Describe bounded coverage and the oldest recorded repository stream sync."""

    note = "Coverage is limited to selected public code files and bounded source listings."
    repositories = set(source_scopes) & PUBLIC_GITHUB_REPOSITORY_ALLOWLIST
    if not repositories:
        return note + " Check source timestamps; current upstream coverage is not guaranteed."
    timestamps: list[datetime] = []
    incomplete = False
    try:
        with get_engine().connect() as connection:
            for repository in sorted(repositories):
                rows = connection.execute(
                    text(
                        "SELECT last_success_at, status FROM sync_cursors "
                        "WHERE source_group LIKE :prefix"
                    ),
                    {"prefix": f"github:{repository}:%"},
                ).all()
                if not rows:
                    incomplete = True
                for last_success_at, status in rows:
                    if last_success_at is None or status != "synced":
                        incomplete = True
                    if isinstance(last_success_at, datetime):
                        timestamps.append(last_success_at)
    except SQLAlchemyError:
        return note + " Sync status is unavailable; current upstream coverage is not guaranteed."
    if not timestamps:
        return note + " No completed repository sync is recorded."
    oldest = min(timestamps).astimezone(UTC)
    age_hours = max(0, int((datetime.now(UTC) - oldest).total_seconds() // 3600))
    suffix = " Some recorded streams are incomplete." if incomplete else ""
    return (
        f"{note} Oldest recorded repository stream sync: "
        f"{oldest:%Y-%m-%d %H:%M} UTC ({age_hours} hours ago).{suffix} "
        "This does not prove complete upstream coverage."
    )
