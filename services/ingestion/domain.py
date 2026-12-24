"""Normalized public-source records and bounded upstream failure types."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

SourceAction = Literal["upsert", "delete"]


@dataclass(frozen=True)
class NormalizedRecord:
    """One public record ready for transactional version persistence."""

    source_type: str
    owner: str
    collection: str
    upstream_id: str
    canonical_url: str
    title: str
    body: str
    source_updated_at: datetime
    upstream_version: str
    action: SourceAction = "upsert"
    deletion_confirmed: bool = False

    @property
    def content_hash(self) -> str:
        """Return a content-only hash, independent of transient observation metadata."""

        payload = "\n".join((self.action, self.body)).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True)
class SourceStream:
    """A bounded polling stream and its isolated sync cursor identity."""

    cursor_key: str
    kind: Literal[
        "github_releases",
        "github_issues",
        "github_pull_requests",
        "github_head",
        "github_code",
        "official_docs",
    ]


@dataclass(frozen=True)
class FetchOutcome:
    """A successful upstream response after pagination and conditional handling."""

    records: tuple[NormalizedRecord, ...]
    etag: str | None
    not_modified: bool = False


class IngestionError(RuntimeError):
    """Base class for a safe, metadata-only ingestion failure."""

    error_code = "upstream_unavailable"


class UpstreamUnavailable(IngestionError):
    """An upstream request exhausted its bounded transient retry budget."""


class RateLimited(IngestionError):
    """An upstream rate limit with its declared retry time."""

    error_code = "rate_limited"

    def __init__(self, retry_at: datetime | None) -> None:
        super().__init__("upstream rate limit reached")
        self.retry_at = retry_at
