"""Allowlisted public GitHub and official-documentation adapters."""

from __future__ import annotations

import base64
import binascii
import json
import random
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from app.config import PUBLIC_GITHUB_REPOSITORY_ALLOWLIST, Settings
from services.ingestion.domain import (
    FetchOutcome,
    NormalizedRecord,
    RateLimited,
    SourceStream,
    UpstreamUnavailable,
)
from services.ingestion.normalization import normalize_official_documentation

GITHUB_API_BASE = "https://api.github.com"
CODE_MAX_FILE_BYTES = 300_000
CODE_MAX_TOTAL_BYTES = 1_200_000
CODE_PATHS: dict[str, tuple[str, ...]] = {
    "fastapi/fastapi": (
        "fastapi/applications.py",
        "fastapi/routing.py",
        "fastapi/params.py",
        "fastapi/dependencies/utils.py",
        "fastapi/encoders.py",
    ),
    "php/php-src": (
        "Zend/zend_API.c",
        "Zend/zend_hash.c",
        "main/main.c",
        "ext/standard/basic_functions.c",
        "sapi/cli/php_cli.c",
    ),
}


@dataclass(frozen=True)
class OfficialDocument:
    """One reviewed official document source; no user-provided URL is accepted."""

    cursor_key: str
    owner: str
    collection: str
    upstream_id: str
    title: str
    url: str


@dataclass(frozen=True)
class HttpResponse:
    """Minimal HTTP result that can be supplied by deterministic test fakes."""

    status_code: int
    body: bytes
    headers: Mapping[str, str]


class HttpClient(Protocol):
    """HTTP boundary for source adapters; production uses only public endpoints."""

    def get(self, url: str, headers: Mapping[str, str], timeout_seconds: float) -> HttpResponse:
        """Fetch one URL without following configuration supplied by source text."""


class UrllibHttpClient:
    """Small standard-library client so ingestion has no additional HTTP dependency."""

    def get(self, url: str, headers: Mapping[str, str], timeout_seconds: float) -> HttpResponse:
        request = Request(url, headers=dict(headers), method="GET")
        try:
            with urlopen(request, timeout=timeout_seconds) as response:  # noqa: S310 - URL is allowlisted below.
                return HttpResponse(
                    status_code=response.status,
                    body=response.read(),
                    headers=dict(response.headers.items()),
                )
        except HTTPError as error:
            return HttpResponse(
                status_code=error.code,
                body=error.read(),
                headers=dict(error.headers.items()) if error.headers else {},
            )
        except URLError as error:
            raise UpstreamUnavailable("public source request failed") from error


class GitHubAndDocumentationAdapter:
    """Fetch one configured public GitHub repo and one exact official docs URL."""

    def __init__(
        self,
        settings: Settings,
        http_client: HttpClient | None = None,
        sleeper: Callable[[float], None] = time.sleep,
        random_float: Callable[[], float] = random.random,
        repository: str | None = None,
    ) -> None:
        self._settings = settings
        self._http_client = http_client or UrllibHttpClient()
        self._sleeper = sleeper
        self._random_float = random_float
        selected = repository or settings.github_repository
        if selected not in PUBLIC_GITHUB_REPOSITORY_ALLOWLIST:
            raise ValueError("repository is not allowlisted")
        self._repo_key = selected
        self._owner, self._repository = selected.split("/", maxsplit=1)

    def streams(self) -> tuple[SourceStream, ...]:
        """Return the only approved Phase 02 source streams."""

        repo_key = self._repo_key
        return (
            SourceStream(f"github:{repo_key}:releases", "github_releases"),
            SourceStream(f"github:{repo_key}:issues", "github_issues"),
            SourceStream(f"github:{repo_key}:pulls", "github_pull_requests"),
            *(
                tuple(
                    SourceStream(document.cursor_key, "official_docs")
                    for document in self._documents()
                )
                if repo_key == "fastapi/fastapi"
                else ()
            ),
            SourceStream(f"github:{repo_key}:head", "github_head"),
            SourceStream(f"github:{repo_key}:code", "github_code"),
        )

    def fetch(self, stream: SourceStream, etag: str | None) -> FetchOutcome:
        """Fetch one source stream with bounded retries and pagination."""

        if stream.kind == "official_docs":
            return self._fetch_documentation(stream, etag)
        if stream.kind == "github_head":
            return self._fetch_head(etag)
        if stream.kind == "github_code":
            return self._fetch_code(etag)
        return self._fetch_github_listing(stream, etag)

    def _fetch_head(self, etag: str | None) -> FetchOutcome:
        """Record the public default branch and current commit as one versioned source."""

        # Repository metadata can be unchanged while its branch pointer moves.
        del etag
        branch, sha, date = self._resolve_head()
        record = NormalizedRecord(
            source_type="github_default_branch",
            owner=self._owner,
            collection=self._repository,
            upstream_id="default-branch",
            canonical_url=f"https://github.com/{self._repo_key}/tree/{sha}",
            title=f"Default branch {branch} at {sha[:12]}",
            body=f"Default branch: {branch}\nCommit: {sha}",
            source_updated_at=date,
            upstream_version=sha,
        )
        return FetchOutcome((record,), None)

    def _resolve_head(self) -> tuple[str, str, datetime]:
        """Resolve one public default-branch commit without following a source URL."""

        root = f"{GITHUB_API_BASE}/repos/{self._owner}/{self._repository}"
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "ChangePulse/0.1"}
        response = self._request(root, headers)
        try:
            metadata = json.loads(response.body)
            branch = metadata["default_branch"]
        except (ValueError, KeyError, TypeError) as error:
            raise UpstreamUnavailable("public repository metadata is invalid") from error
        if metadata.get("private") is not False:
            raise UpstreamUnavailable("public repository visibility is unconfirmed")
        if not isinstance(branch, str) or not branch or any(c in branch for c in "?#/\\"):
            raise UpstreamUnavailable("public default branch is invalid")
        commit_response = self._request(f"{root}/commits/{branch}", headers)
        try:
            commit = json.loads(commit_response.body)
            sha = commit["sha"]
            date = commit["commit"]["committer"]["date"]
        except (ValueError, KeyError, TypeError) as error:
            raise UpstreamUnavailable("public commit metadata is invalid") from error
        if (
            not isinstance(sha, str)
            or len(sha) != 40
            or any(c not in "0123456789abcdef" for c in sha)
        ):
            raise UpstreamUnavailable("public commit identifier is invalid")
        if not isinstance(date, str):
            raise UpstreamUnavailable("public commit timestamp is invalid")
        return branch, sha, _github_time(date)

    def _fetch_code(self, previous_head: str | None) -> FetchOutcome:
        """Fetch only reviewed public files, pinned to one observed commit."""

        _, sha, date = self._resolve_head()
        if previous_head == sha:
            return FetchOutcome((), sha, not_modified=True)
        records: list[NormalizedRecord] = []
        total_bytes = 0
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "ChangePulse/0.1"}
        for path in CODE_PATHS[self._repo_key]:
            url = (
                f"{GITHUB_API_BASE}/repos/{self._owner}/{self._repository}/contents/"
                f"{quote(path, safe='/')}?{urlencode({'ref': sha})}"
            )
            response = self._request(url, headers, allow_not_found=True)
            source_type = "github_code_python" if path.endswith(".py") else "github_code_c"
            canonical_url = (
                f"https://github.com/{self._repo_key}/blob/{sha}/{quote(path, safe='/')}"
            )
            if response.status_code == 404:
                records.append(
                    NormalizedRecord(
                        source_type,
                        self._owner,
                        self._repository,
                        path,
                        canonical_url,
                        path,
                        "",
                        date,
                        sha,
                        action="delete",
                        deletion_confirmed=True,
                    )
                )
                continue
            try:
                payload = json.loads(response.body)
                if (
                    not isinstance(payload, dict)
                    or payload.get("type") != "file"
                    or payload.get("path") != path
                    or payload.get("encoding") != "base64"
                    or not isinstance(payload.get("content"), str)
                    or not isinstance(payload.get("size"), int)
                    or payload["size"] > CODE_MAX_FILE_BYTES
                    or not isinstance(payload.get("sha"), str)
                    or len(payload["sha"]) != 40
                    or any(character not in "0123456789abcdef" for character in payload["sha"])
                ):
                    raise ValueError("invalid public code metadata")
                encoded = "".join(payload["content"].split())
                raw = base64.b64decode(encoded, validate=True)
                if len(raw) != payload["size"]:
                    raise ValueError("public code size mismatch")
                body = raw.decode("utf-8")
            except (ValueError, UnicodeDecodeError, binascii.Error, TypeError) as error:
                raise UpstreamUnavailable("public code file is invalid or exceeds limit") from error
            total_bytes += len(raw)
            if total_bytes > CODE_MAX_TOTAL_BYTES:
                raise UpstreamUnavailable("public code snapshot exceeds limit")
            records.append(
                NormalizedRecord(
                    source_type,
                    self._owner,
                    self._repository,
                    path,
                    canonical_url,
                    path,
                    body,
                    date,
                    f"{sha}:{payload['sha']}",
                )
            )
        return FetchOutcome(tuple(records), sha)

    def _fetch_github_listing(self, stream: SourceStream, etag: str | None) -> FetchOutcome:
        endpoint = {
            "github_releases": "releases",
            "github_pull_requests": "pulls",
        }.get(stream.kind)
        records: list[NormalizedRecord] = []
        response_etag: str | None = None
        for page in range(1, self._settings.ingestion_max_pages + 1):
            if stream.kind == "github_issues":
                # The repository /issues endpoint includes pull requests. A
                # bounded page can therefore contain no real issues at all.
                query = urlencode(
                    {
                        "q": f"repo:{self._repo_key} is:issue",
                        "sort": "updated",
                        "order": "desc",
                        "per_page": self._settings.ingestion_page_size,
                        "page": page,
                    }
                )
                url = f"{GITHUB_API_BASE}/search/issues?{query}"
            else:
                query = urlencode(
                    {
                        "state": "all",
                        "sort": "updated",
                        "direction": "desc",
                        "per_page": self._settings.ingestion_page_size,
                        "page": page,
                    }
                )
                url = f"{GITHUB_API_BASE}/repos/{self._owner}/{self._repository}/{endpoint}?{query}"
            headers = {"Accept": "application/vnd.github+json", "User-Agent": "ChangePulse/0.1"}
            if page == 1 and etag:
                headers["If-None-Match"] = etag
            response = self._request(url, headers)
            if response.status_code == 304:
                return FetchOutcome(records=(), etag=etag, not_modified=True)
            payload = (
                self._json_issue_search(response)
                if stream.kind == "github_issues"
                else self._json_list(response)
            )
            if page == 1:
                response_etag = _header(response.headers, "etag")
            records.extend(
                self._normalize_github_item(stream.kind, item)
                for item in payload
                if not (stream.kind == "github_issues" and "pull_request" in item)
            )
            if len(payload) < self._settings.ingestion_page_size:
                break
        return FetchOutcome(records=tuple(records), etag=response_etag)

    def _documents(self) -> tuple[OfficialDocument, ...]:
        return (
            OfficialDocument(
                "official-docs:fastapi:release-notes",
                "fastapi",
                "official-docs",
                "release-notes",
                "FastAPI release notes",
                self._settings.official_documentation_url,
            ),
            OfficialDocument(
                "official-docs:pydantic:changelog",
                "pydantic",
                "official-docs",
                "changelog",
                "Pydantic changelog",
                self._settings.additional_official_documentation_url,
            ),
        )

    def _fetch_documentation(self, stream: SourceStream, etag: str | None) -> FetchOutcome:
        document = next(
            (item for item in self._documents() if item.cursor_key == stream.cursor_key), None
        )
        if document is None:
            raise UpstreamUnavailable("documentation stream is not allowlisted")
        headers = {"User-Agent": "ChangePulse/0.1"}
        if etag:
            headers["If-None-Match"] = etag
        response = self._request(document.url, headers, allow_not_found=True)
        if response.status_code == 304:
            return FetchOutcome(records=(), etag=etag, not_modified=True)
        observed_at = datetime.now(UTC)
        if response.status_code == 404:
            return FetchOutcome(
                records=(
                    NormalizedRecord(
                        source_type="official_documentation",
                        owner=document.owner,
                        collection=document.collection,
                        upstream_id=document.upstream_id,
                        canonical_url=document.url,
                        title=document.title,
                        body="",
                        source_updated_at=observed_at,
                        upstream_version=observed_at.isoformat(),
                        action="delete",
                        deletion_confirmed=True,
                    ),
                ),
                etag=None,
            )
        modified = _http_date(_header(response.headers, "last-modified")) or observed_at
        raw_body = response.body.decode("utf-8", errors="replace")
        return FetchOutcome(
            records=(
                NormalizedRecord(
                    source_type="official_documentation",
                    owner=document.owner,
                    collection=document.collection,
                    upstream_id=document.upstream_id,
                    canonical_url=document.url,
                    title=document.title,
                    body=normalize_official_documentation(
                        raw_body, _is_html(response.headers, raw_body)
                    ),
                    source_updated_at=modified,
                    upstream_version=_header(response.headers, "etag") or modified.isoformat(),
                ),
            ),
            etag=_header(response.headers, "etag"),
        )

    def _request(
        self, url: str, headers: Mapping[str, str], allow_not_found: bool = False
    ) -> HttpResponse:
        for attempt in range(1, self._settings.ingestion_max_attempts + 1):
            response = self._http_client.get(url, headers, self._settings.ingestion_timeout_seconds)
            if response.status_code in {429} or (
                response.status_code == 403
                and _header(response.headers, "x-ratelimit-remaining") == "0"
            ):
                raise RateLimited(_rate_limit_reset(_header(response.headers, "x-ratelimit-reset")))
            if response.status_code == 404 and allow_not_found:
                return response
            if 200 <= response.status_code < 300 or response.status_code == 304:
                return response
            if response.status_code < 500 or attempt == self._settings.ingestion_max_attempts:
                raise UpstreamUnavailable("public source returned an unexpected response")
            self._sleeper((2 ** (attempt - 1)) + self._random_float())
        raise AssertionError("bounded retry loop must return or raise")

    @staticmethod
    def _json_list(response: HttpResponse) -> list[dict[str, object]]:
        try:
            payload = json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise UpstreamUnavailable("public source returned invalid JSON") from error
        if not isinstance(payload, list) or not all(isinstance(item, dict) for item in payload):
            raise UpstreamUnavailable("public source returned an unexpected payload")
        return payload

    @staticmethod
    def _json_issue_search(response: HttpResponse) -> list[dict[str, object]]:
        """Reject incomplete search pages before their cursor can advance."""

        try:
            payload = json.loads(response.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise UpstreamUnavailable("public issue search returned invalid JSON") from error
        if not isinstance(payload, dict) or payload.get("incomplete_results") is not False:
            raise UpstreamUnavailable("public issue search was incomplete")
        items = payload.get("items")
        if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
            raise UpstreamUnavailable("public issue search returned an unexpected payload")
        return items

    def _normalize_github_item(self, kind: str, item: dict[str, object]) -> NormalizedRecord:
        upstream_id = str(item["id"])
        updated_raw = item.get("updated_at") or item.get("published_at") or item.get("created_at")
        if not isinstance(updated_raw, str):
            raise UpstreamUnavailable("public source record has no usable timestamp")
        updated_at = _github_time(updated_raw)
        source_type = {
            "github_releases": "github_release",
            "github_issues": "github_issue",
            "github_pull_requests": "github_pull_request",
        }[kind]
        title = str(item.get("title") or item.get("name") or item.get("tag_name") or upstream_id)
        canonical_url = str(item.get("html_url") or "")
        if not canonical_url.startswith(f"https://github.com/{self._repo_key}/"):
            raise UpstreamUnavailable("public source record has no canonical GitHub URL")
        body = str(item.get("body") or "")
        version = str(item.get("node_id") or updated_at.isoformat())
        return NormalizedRecord(
            source_type=source_type,
            owner=self._owner,
            collection=self._repository,
            upstream_id=upstream_id,
            canonical_url=canonical_url,
            title=title,
            body=body,
            source_updated_at=updated_at,
            upstream_version=version,
        )


def _header(headers: Mapping[str, str], name: str) -> str | None:
    """Read a case-insensitive HTTP header from production or fake clients."""

    for key, value in headers.items():
        if key.lower() == name:
            return value
    return None


def _is_html(headers: Mapping[str, str], body: str) -> bool:
    content_type = _header(headers, "content-type") or ""
    return "html" in content_type.lower() or "<html" in body.lower() or "<article" in body.lower()


def _github_time(value: str) -> datetime:
    """Parse GitHub's UTC timestamps into timezone-aware values."""

    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise UpstreamUnavailable("public source timestamp lacks timezone")
    return parsed.astimezone(UTC)


def _http_date(value: str | None) -> datetime | None:
    """Parse an optional HTTP Last-Modified timestamp safely."""

    if value is None:
        return None
    parsed = parsedate_to_datetime(value)
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _rate_limit_reset(value: str | None) -> datetime | None:
    """Convert GitHub's reset epoch header into an aware UTC timestamp."""

    if value is None:
        return None
    try:
        return datetime.fromtimestamp(int(value), UTC)
    except ValueError:
        return None
