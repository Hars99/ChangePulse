"""Tests for typed, local-first configuration."""

import pytest
from pydantic import ValidationError

from app.config import Settings


def test_local_defaults_do_not_require_feature_secrets() -> None:
    """Foundation startup uses documented local defaults and no vendor credentials."""

    settings = Settings.model_validate({})

    assert settings.environment == "local"
    assert settings.database_url.startswith("postgresql+psycopg://")


def test_gemini_default_uses_the_current_flash_model() -> None:
    """The documented Gemini default is usable without a local model override."""

    assert Settings.model_fields["gemini_model"].default == "gemini-3.8-flash"


def test_generation_provider_defaults_to_explicit_local_echo() -> None:
    """External generation is opt-in and Groq has a pinned model default."""

    assert Settings.model_fields["generation_provider"].default == "echo"
    assert Settings.model_fields["groq_model"].default == "openai/gpt-oss-20b"


def test_invalid_environment_is_rejected() -> None:
    """Reject invalid deployment modes rather than silently accepting misspellings."""

    with pytest.raises(ValidationError):
        Settings.model_validate({"environment": "internet"})


def test_public_source_configuration_cannot_broaden_the_allowlist() -> None:
    """Phase 02 must reject private or arbitrary public source configuration."""

    with pytest.raises(ValidationError):
        Settings.model_validate({"github_repository": "private-org/private-repository"})
    with pytest.raises(ValidationError):
        Settings.model_validate({"official_documentation_url": "https://example.com/docs"})
    with pytest.raises(ValidationError):
        Settings.model_validate({"additional_official_documentation_url": "https://example.com/docs"})


def test_source_scopes_are_fixed_and_validated() -> None:
    """Queries may select reviewed public collections but cannot supply arbitrary sources."""

    settings = Settings.model_validate({})
    assert settings.validate_source_scopes(["fastapi/fastapi", "pydantic/official-docs"]) == (
        "fastapi/fastapi",
        "pydantic/official-docs",
    )
    with pytest.raises(ValueError):
        settings.validate_source_scopes(["private-org/repository"])


def test_invalid_chunk_overlap_is_rejected() -> None:
    """Config cannot create a non-progressing source-aware chunker."""

    with pytest.raises(ValidationError):
        Settings.model_validate({"chunk_size_words": 40, "chunk_overlap_words": 40})
