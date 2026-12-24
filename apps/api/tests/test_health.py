"""HTTP contract tests for safe process and dependency health responses."""

from datetime import datetime

from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from packages.rag.core import Evidence


def test_healthz_is_live_without_database(client: TestClient) -> None:
    """Liveness must not depend on external services."""

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readyz_reports_ready_when_database_is_available(
    client: TestClient, monkeypatch: MonkeyPatch
) -> None:
    """Readiness reports a minimal safe success payload."""

    monkeypatch.setattr("app.main.database_is_ready", lambda: True)

    response = client.get("/readyz")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readyz_hides_database_error_details_when_unavailable(
    client: TestClient, monkeypatch: MonkeyPatch
) -> None:
    """Readiness failure must expose no host, credential, or driver detail."""

    monkeypatch.setattr("app.main.database_is_ready", lambda: False)

    response = client.get("/readyz")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}


class _AnswerServiceFake:
    def __init__(self) -> None:
        self.scopes: tuple[str, ...] | None = None

    def answer(
        self,
        question: str,
        mode: str,
        top_k: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None = None,
    ) -> tuple[str, list[Evidence], bool]:
        del question, mode, top_k, as_of
        self.scopes = source_scopes
        return "supported", [], False


def test_query_accepts_configured_public_scopes_only(
    client: TestClient, monkeypatch: MonkeyPatch
) -> None:
    """The API accepts reviewed source collections but never arbitrary repository names."""

    service = _AnswerServiceFake()
    monkeypatch.setattr("app.main.get_answer_service", lambda: service)

    allowed = client.post(
        "/api/v1/query",
        json={"question": "What changed?", "source_scope": ["pydantic/official-docs"]},
    )
    rejected = client.post(
        "/api/v1/query",
        json={"question": "What changed?", "source_scope": ["other/repository"]},
    )

    assert allowed.status_code == 200
    assert service.scopes == ("pydantic/official-docs",)
    assert "bounded" in allowed.json()["coverage_note"]
    assert rejected.status_code == 403


def test_query_requires_one_explicit_repository_scope(
    client: TestClient, monkeypatch: MonkeyPatch
) -> None:
    service = _AnswerServiceFake()
    monkeypatch.setattr("app.main.get_answer_service", lambda: service)
    missing = client.post("/api/v1/query", json={"question": "What changed?"})
    mixed = client.post(
        "/api/v1/query",
        json={
            "question": "Compare the repositories",
            "source_scope": ["fastapi/fastapi", "php/php-src"],
        },
    )
    mismatched = client.post(
        "/api/v1/query",
        json={
            "question": "What changed in php/php-src?",
            "source_scope": ["fastapi/fastapi"],
        },
    )
    assert missing.status_code == 422
    assert mixed.status_code == 403
    assert mismatched.status_code == 422
    assert service.scopes is None


def test_disabled_repository_cannot_reach_answer_service(
    client: TestClient, monkeypatch: MonkeyPatch
) -> None:
    service = _AnswerServiceFake()
    monkeypatch.setattr("app.main.get_answer_service", lambda: service)

    class DisabledRegistry:
        def is_active(self, repository: str) -> bool:
            assert repository == "php/php-src"
            return False

    monkeypatch.setattr("app.main.get_repository_registry", DisabledRegistry)
    response = client.post(
        "/api/v1/query",
        json={
            "question": "What does zend_hash_find do?",
            "source_scope": ["php/php-src"],
        },
    )
    assert response.status_code == 403
    assert service.scopes is None
