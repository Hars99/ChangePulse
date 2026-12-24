"""Deterministic public-adapter tests with no live GitHub or docs requests."""

from __future__ import annotations

import base64
import json
from collections import deque
from collections.abc import Mapping
from datetime import UTC, datetime

import pytest

from app.config import Settings
from services.ingestion.adapters import CODE_PATHS, GitHubAndDocumentationAdapter, HttpResponse
from services.ingestion.domain import RateLimited, UpstreamUnavailable


class FakeHttpClient:
    """Return queued fixture responses while recording request metadata."""

    def __init__(self, responses: list[HttpResponse]) -> None:
        self.responses = deque(responses)
        self.urls: list[str] = []
        self.headers: list[dict[str, str]] = []

    def get(self, url: str, headers: Mapping[str, str], timeout_seconds: float) -> HttpResponse:
        self.urls.append(url)
        self.headers.append(dict(headers))
        return self.responses.popleft()


def _settings(**overrides: object) -> Settings:
    return Settings.model_validate(
        {
            "ingestion_page_size": 2,
            "ingestion_max_pages": 2,
            "ingestion_max_attempts": 2,
            **overrides,
        }
    )


def _json_response(items: list[dict[str, object]], **headers: str) -> HttpResponse:
    return HttpResponse(200, json.dumps(items).encode("utf-8"), headers)


def _issue_search_response(
    items: list[dict[str, object]], *, incomplete: bool = False
) -> HttpResponse:
    return HttpResponse(
        200,
        json.dumps({"incomplete_results": incomplete, "items": items}).encode("utf-8"),
        {},
    )


def _release(identifier: int) -> dict[str, object]:
    return {
        "id": identifier,
        "node_id": f"release-{identifier}",
        "name": f"Release {identifier}",
        "body": "Public release notes",
        "html_url": f"https://github.com/fastapi/fastapi/releases/tag/v{identifier}",
        "updated_at": "2026-01-02T03:04:05Z",
    }


def test_php_streams_are_separate_and_default_head_is_versioned() -> None:
    """PHP uses its own public cursors and tracks the default branch commit."""

    sha = "a" * 40
    client = FakeHttpClient(
        [
            HttpResponse(
                200, json.dumps({"default_branch": "master", "private": False}).encode(), {}
            ),
            HttpResponse(
                200,
                json.dumps(
                    {"sha": sha, "commit": {"committer": {"date": "2026-01-02T03:04:05Z"}}}
                ).encode(),
                {},
            ),
        ]
    )
    adapter = GitHubAndDocumentationAdapter(_settings(), client, repository="php/php-src")
    streams = adapter.streams()
    assert len(streams) == 5
    assert all("php/php-src" in stream.cursor_key for stream in streams)
    outcome = adapter.fetch(streams[-2], '"previous-head"')
    assert outcome.records[0].owner == "php"
    assert outcome.records[0].collection == "php-src"
    assert outcome.records[0].upstream_version == sha
    assert outcome.records[0].canonical_url.endswith(sha)
    assert all("php/php-src" in url for url in client.urls)
    assert all("If-None-Match" not in headers for headers in client.headers)
    assert outcome.etag is None


def test_adapter_rejects_unapproved_repository() -> None:
    with pytest.raises(ValueError, match="not allowlisted"):
        GitHubAndDocumentationAdapter(_settings(), repository="private/example")


def test_code_snapshot_is_pinned_bounded_and_replay_safe() -> None:
    sha = "a" * 40
    payloads = [
        HttpResponse(200, json.dumps({"default_branch": "master", "private": False}).encode(), {}),
        HttpResponse(
            200,
            json.dumps(
                {"sha": sha, "commit": {"committer": {"date": "2026-01-02T03:04:05Z"}}}
            ).encode(),
            {},
        ),
    ]
    for path in CODE_PATHS["php/php-src"]:
        body = f"PHP_FUNCTION({path.split('/')[-1].split('.')[0]}) {{}}\n".encode()
        payloads.append(
            HttpResponse(
                200,
                json.dumps(
                    {
                        "type": "file",
                        "path": path,
                        "encoding": "base64",
                        "size": len(body),
                        "sha": "b" * 40,
                        "content": base64.b64encode(body).decode(),
                    }
                ).encode(),
                {},
            )
        )
    client = FakeHttpClient(payloads)
    adapter = GitHubAndDocumentationAdapter(_settings(), client, repository="php/php-src")

    outcome = adapter.fetch(adapter.streams()[-1], None)

    assert len(outcome.records) == len(CODE_PATHS["php/php-src"])
    assert all(record.source_type == "github_code_c" for record in outcome.records)
    assert all(f"/blob/{sha}/" in record.canonical_url for record in outcome.records)
    assert all(record.upstream_version == f"{sha}:{'b' * 40}" for record in outcome.records)
    assert all(f"ref={sha}" in url for url in client.urls[2:])
    assert outcome.etag == sha

    replay_client = FakeHttpClient(payloads[:2])
    replay = GitHubAndDocumentationAdapter(_settings(), replay_client, repository="php/php-src")
    repeated = replay.fetch(replay.streams()[-1], sha)
    assert repeated.not_modified and repeated.records == ()
    assert len(replay_client.urls) == 2


def test_code_snapshot_failure_does_not_return_partial_records() -> None:
    sha = "a" * 40
    client = FakeHttpClient(
        [
            HttpResponse(
                200, json.dumps({"default_branch": "main", "private": False}).encode(), {}
            ),
            HttpResponse(
                200,
                json.dumps(
                    {"sha": sha, "commit": {"committer": {"date": "2026-01-02T03:04:05Z"}}}
                ).encode(),
                {},
            ),
            HttpResponse(
                200,
                json.dumps(
                    {
                        "type": "file",
                        "path": "fastapi/applications.py",
                        "size": 300001,
                        "encoding": "base64",
                        "sha": "b" * 40,
                        "content": "",
                    }
                ).encode(),
                {},
            ),
        ]
    )
    adapter = GitHubAndDocumentationAdapter(_settings(), client, repository="fastapi/fastapi")
    with pytest.raises(UpstreamUnavailable, match="exceeds limit"):
        adapter.fetch(adapter.streams()[-1], None)


def test_private_repository_metadata_blocks_code_fetch() -> None:
    client = FakeHttpClient(
        [HttpResponse(200, json.dumps({"default_branch": "main", "private": True}).encode(), {})]
    )
    adapter = GitHubAndDocumentationAdapter(_settings(), client, repository="fastapi/fastapi")
    with pytest.raises(UpstreamUnavailable, match="visibility"):
        adapter.fetch(adapter.streams()[-1], None)
    assert len(client.urls) == 1


def test_github_pagination_is_bounded_and_uses_conditional_etag() -> None:
    """The release adapter fetches only configured pages and preserves the first ETag."""

    client = FakeHttpClient(
        [
            _json_response([_release(1), _release(2)], ETag='"release-etag"'),
            _json_response([_release(3)]),
        ]
    )
    adapter = GitHubAndDocumentationAdapter(_settings(), client, sleeper=lambda _: None)

    outcome = adapter.fetch(adapter.streams()[0], '"previous-etag"')

    assert len(outcome.records) == 3
    assert outcome.etag == '"release-etag"'
    assert len(client.urls) == 2
    assert client.headers[0]["If-None-Match"] == '"previous-etag"'
    assert "If-None-Match" not in client.headers[1]


def test_issues_exclude_pull_requests_and_pulls_remain_distinct() -> None:
    """Server-side issue search and the pull stream store distinct sources."""

    issue = {
        "id": 1,
        "node_id": "issue-1",
        "title": "Issue",
        "body": "Public issue",
        "html_url": "https://github.com/fastapi/fastapi/issues/1",
        "updated_at": "2026-01-02T03:04:05Z",
    }
    pull = {
        "id": 2,
        "node_id": "pull-2",
        "title": "Pull",
        "body": "Public pull request",
        "html_url": "https://github.com/fastapi/fastapi/pull/2",
        "updated_at": "2026-01-02T03:04:05Z",
        "pull_request": {},
    }
    client = FakeHttpClient([_issue_search_response([issue, pull]), _json_response([pull])])
    adapter = GitHubAndDocumentationAdapter(_settings(ingestion_page_size=10), client)

    issue_outcome = adapter.fetch(adapter.streams()[1], None)
    pull_outcome = adapter.fetch(adapter.streams()[2], None)

    assert [record.source_type for record in issue_outcome.records] == ["github_issue"]
    assert [record.source_type for record in pull_outcome.records] == ["github_pull_request"]
    assert client.urls[0].startswith("https://api.github.com/search/issues?")
    assert "is%3Aissue" in client.urls[0]


def test_incomplete_issue_search_does_not_return_records_or_advance_cursor() -> None:
    client = FakeHttpClient([_issue_search_response([], incomplete=True)])
    adapter = GitHubAndDocumentationAdapter(_settings(), client)

    with pytest.raises(UpstreamUnavailable, match="incomplete"):
        adapter.fetch(adapter.streams()[1], None)


def test_rate_limit_is_reported_without_retrying_until_unknown_time() -> None:
    """A rate-limited stream exposes the reset time to the job retry state."""

    client = FakeHttpClient(
        [HttpResponse(403, b"{}", {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1"})]
    )
    adapter = GitHubAndDocumentationAdapter(_settings(), client)

    with pytest.raises(RateLimited) as raised:
        adapter.fetch(adapter.streams()[0], None)

    assert raised.value.retry_at == datetime.fromtimestamp(1, UTC)
    assert len(client.urls) == 1


def test_transient_error_retries_with_bounded_backoff() -> None:
    """One transient server failure is retried and does not broaden request scope."""

    delays: list[float] = []
    client = FakeHttpClient([HttpResponse(503, b"", {}), _json_response([])])
    adapter = GitHubAndDocumentationAdapter(
        _settings(), client, sleeper=delays.append, random_float=lambda: 0.25
    )

    outcome = adapter.fetch(adapter.streams()[0], None)

    assert outcome.records == ()
    assert delays == [1.25]


def test_official_html_keeps_headings_code_and_links() -> None:
    """Documentation normalization removes markup without losing citation-relevant structure."""

    html = (
        b"<html><body><h2>Changes</h2><p>Use <a href='https://example.test/api'>API</a>.</p>"
        b"<pre><code>example()</code></pre><script>ignored()</script></body></html>"
    )
    adapter = GitHubAndDocumentationAdapter(
        _settings(), FakeHttpClient([HttpResponse(200, html, {"Content-Type": "text/html"})])
    )

    outcome = adapter.fetch(adapter.streams()[3], None)

    body = outcome.records[0].body
    assert "## Changes" in body
    assert "[API](https://example.test/api)" in body
    assert "```" in body and "example()" in body
    assert "ignored" not in body


def test_additional_official_documentation_stream_is_fixed_and_allowlisted() -> None:
    """The Pydantic changelog is a reviewed second document, not an arbitrary URL input."""

    adapter = GitHubAndDocumentationAdapter(_settings(), FakeHttpClient([]))

    streams = adapter.streams()

    assert streams[4].cursor_key == "official-docs:pydantic:changelog"
