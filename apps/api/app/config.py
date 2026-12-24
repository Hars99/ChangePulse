"""Typed, non-secret configuration for the API service."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PUBLIC_GITHUB_REPOSITORY_ALLOWLIST = frozenset({"fastapi/fastapi", "php/php-src"})
FASTAPI_RELEASE_NOTES_URL = "https://fastapi.tiangolo.com/release-notes/"
PYDANTIC_CHANGELOG_URL = "https://docs.pydantic.dev/latest/changelog/"
OFFICIAL_DOCUMENTATION_ALLOWLIST = frozenset(
    {
        FASTAPI_RELEASE_NOTES_URL,
        PYDANTIC_CHANGELOG_URL,
    }
)
PUBLIC_SOURCE_SCOPES = frozenset(
    {"fastapi/fastapi", "php/php-src", "fastapi/official-docs", "pydantic/official-docs"}
)


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables or the repository .env file."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_prefix="CHANGE_PULSE_",
        extra="ignore",
    )

    environment: Literal["local", "test", "production"] = "local"
    database_url: str = "postgresql+psycopg://changepulse:changepulse@localhost:5432/changepulse"
    test_database_url: str | None = None
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    operator_token: str | None = None
    github_repository: str = "fastapi/fastapi"
    official_documentation_url: str = FASTAPI_RELEASE_NOTES_URL
    additional_official_documentation_url: str = PYDANTIC_CHANGELOG_URL
    ingestion_page_size: int = Field(default=20, ge=1, le=100)
    ingestion_max_pages: int = Field(default=1, ge=1, le=10)
    ingestion_max_attempts: int = Field(default=3, ge=1, le=5)
    ingestion_timeout_seconds: float = Field(default=10.0, gt=0, le=30)
    ingestion_poll_interval_seconds: float = Field(default=300.0, ge=5, le=3600)
    chunk_size_words: int = Field(default=160, ge=40, le=500)
    chunk_overlap_words: int = Field(default=30, ge=0, le=100)
    gemini_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("GEMINI_API_KEY", "CHANGE_PULSE_GEMINI_API_KEY"),
    )
    gemini_model: str = "gemini-3.8-flash"
    generation_provider: Literal["echo", "gemini", "groq"] = "echo"
    groq_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("GROQ_API_KEY", "CHANGE_PULSE_GROQ_API_KEY"),
    )
    groq_model: str = "openai/gpt-oss-20b"
    slack_bot_token: str | None = Field(
        default=None,
        validation_alias=AliasChoices("SLACK_BOT_TOKEN", "CHANGE_PULSE_SLACK_BOT_TOKEN"),
    )
    slack_app_token: str | None = Field(
        default=None,
        validation_alias=AliasChoices("SLACK_APP_TOKEN", "CHANGE_PULSE_SLACK_APP_TOKEN"),
    )
    slack_team_id: str | None = None
    slack_app_id: str | None = None
    slack_queue_size: int = Field(default=20, ge=1, le=100)

    @field_validator("github_repository")
    @classmethod
    def validate_github_repository_allowlist(cls, value: str) -> str:
        """Reject configuration that broadens public GitHub access."""

        if value not in PUBLIC_GITHUB_REPOSITORY_ALLOWLIST:
            raise ValueError("github_repository is not allowlisted for V1")
        return value

    @field_validator("official_documentation_url")
    @classmethod
    def validate_documentation_allowlist(cls, value: str) -> str:
        """Reject arbitrary document URLs, including public but unapproved URLs."""

        if value != FASTAPI_RELEASE_NOTES_URL:
            raise ValueError("official_documentation_url is not allowlisted for V1")
        return value

    @field_validator("additional_official_documentation_url")
    @classmethod
    def validate_additional_documentation_allowlist(cls, value: str) -> str:
        """Permit only the reviewed additional public ecosystem source."""

        if value != PYDANTIC_CHANGELOG_URL:
            raise ValueError("additional_official_documentation_url is not allowlisted for V1")
        return value

    @property
    def allowed_source_scopes(self) -> frozenset[str]:
        """Return the fixed V1 public source scopes accepted by query endpoints."""

        return PUBLIC_SOURCE_SCOPES

    def validate_source_scopes(self, scopes: list[str]) -> tuple[str, ...]:
        """Reject arbitrary repositories or URL-like scopes before retrieval SQL is built."""

        normalized = tuple(dict.fromkeys(scopes))
        if not normalized or not set(normalized) <= self.allowed_source_scopes:
            raise ValueError("source scope is not allowlisted")
        return normalized

    def validate_query_scopes(self, scopes: list[str]) -> tuple[str, ...]:
        """Keep one repository per answer while permitting related official docs."""

        normalized = self.validate_source_scopes(scopes)
        if len(set(normalized) & PUBLIC_GITHUB_REPOSITORY_ALLOWLIST) > 1:
            raise ValueError("query spans multiple repositories")
        return normalized

    @model_validator(mode="after")
    def validate_chunking_bounds(self) -> Settings:
        """Reject a chunk overlap that could otherwise create a non-progressing splitter."""

        if self.chunk_overlap_words >= self.chunk_size_words:
            raise ValueError("chunk_overlap_words must be smaller than chunk_size_words")
        return self
