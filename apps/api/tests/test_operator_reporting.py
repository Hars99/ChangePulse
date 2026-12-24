"""Operator reporting API contract and authorization tests."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient
from pytest import MonkeyPatch


def _run() -> dict[str, object]:
    return {
        "id": "run-1",
        "dataset_version": "fastapi_public_v1",
        "dataset_hash": "a" * 64,
        "corpus_snapshot_hash": "b" * 64,
        "status": "completed",
        "configuration": {"generation_provider": "none", "modes": ["lexical"]},
        "provider_kind": "deterministic",
        "aggregate": {"retrieval": {}},
        "started_at": "2026-12-04T00:00:00+00:00",
        "completed_at": "2026-12-04T00:01:00+00:00",
    }


class _ReportingServiceFake:
    def sources(self) -> dict[str, object]:
        return {
            "counts": {
                "source_count": 1,
                "current_version_count": 1,
                "indexed_version_count": 1,
                "indexed_chunk_count": 2,
            },
            "source_groups": [],
            "sync_cursors": [],
        }

    def evaluation_runs(self) -> list[dict[str, object]]:
        return [_run()]

    def evaluation_run(self, run_id: str) -> dict[str, object] | None:
        if run_id != "run-1":
            return None
        value = _run()
        value["failures"] = []
        return value


def _configure_operator(monkeypatch: MonkeyPatch, token: str | None = "operator-test") -> None:
    monkeypatch.setattr("app.reporting.Settings", lambda: SimpleNamespace(operator_token=token))
    monkeypatch.setattr("app.main.get_reporting_service", lambda: _ReportingServiceFake())


def test_operator_reports_reject_missing_or_invalid_token(
    client: TestClient, monkeypatch: MonkeyPatch
) -> None:
    """Read-only operator reports are never public merely because their data is public."""

    _configure_operator(monkeypatch)

    missing = client.get("/api/v1/sources")
    invalid = client.get("/api/v1/sources", headers={"X-ChangePulse-Operator-Token": "wrong"})

    assert missing.status_code == 401
    assert invalid.status_code == 401
    assert "operator-test" not in missing.text
    assert "operator-test" not in invalid.text

    registry_request = client.get("/api/v1/operator/repositories")
    assert registry_request.status_code == 401


def test_operator_reports_are_read_only_and_safe_for_dashboard(
    client: TestClient, monkeypatch: MonkeyPatch
) -> None:
    """Authorized browser-facing data contains public reporting metadata, never the token."""

    _configure_operator(monkeypatch)
    headers = {"X-ChangePulse-Operator-Token": "operator-test"}

    sources = client.get("/api/v1/sources", headers=headers)
    runs = client.get("/api/v1/evals/runs", headers=headers)
    detail = client.get("/api/v1/evals/runs/run-1", headers=headers)

    assert sources.status_code == 200
    assert sources.json()["counts"]["indexed_chunk_count"] == 2
    assert runs.status_code == 200
    assert runs.json()["runs"][0]["provider_kind"] == "deterministic"
    assert detail.status_code == 200
    assert detail.json()["failures"] == []
    assert "operator-test" not in sources.text + runs.text + detail.text


def test_operator_reports_fail_closed_when_no_token_is_configured(
    client: TestClient, monkeypatch: MonkeyPatch
) -> None:
    """A developer must configure an operator token before status data is exposed."""

    _configure_operator(monkeypatch, token=None)

    response = client.get("/api/v1/evals/runs")

    assert response.status_code == 503
