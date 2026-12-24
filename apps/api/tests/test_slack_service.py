"""Deterministic Slack transport tests; no Slack workspace or model is required."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Event
from typing import cast

from packages.rag.core import AnswerService, Evidence, ProviderFailure
from services.slack.service import (
    SlackEventCoordinator,
    SlackQueryWorker,
    SlackWorkItem,
    format_reply,
)


@dataclass
class MemoryJobStore:
    """Minimal in-memory receipt store with the same event-ID uniqueness contract."""

    event_ids: set[str] = field(default_factory=set)
    finished: list[tuple[str, int]] = field(default_factory=list)
    failed: list[tuple[str, str, int | None]] = field(default_factory=list)

    def create(self, item: SlackWorkItem, acknowledgement_ms: int) -> bool:
        del acknowledgement_ms
        if item.event_id in self.event_ids:
            return False
        self.event_ids.add(item.event_id)
        return True

    def finish(self, event_id: str, answer_latency_ms: int) -> None:
        self.finished.append((event_id, answer_latency_ms))

    def fail(self, event_id: str, error_code: str, answer_latency_ms: int | None = None) -> None:
        self.failed.append((event_id, error_code, answer_latency_ms))


@dataclass
class RecordingSlack:
    posts: list[dict[str, object]] = field(default_factory=list)

    def chat_postMessage(self, *, channel: str, thread_ts: str, text: str, mrkdwn: bool) -> object:
        self.posts.append(
            {"channel": channel, "thread_ts": thread_ts, "text": text, "mrkdwn": mrkdwn}
        )
        return {"ok": True}


def evidence() -> Evidence:
    """Provide one backend-controlled public citation."""

    return Evidence(
        chunk_id="chunk-1",
        source_id="source-1",
        source_version_id="version-1",
        title="FastAPI release notes",
        canonical_url="https://fastapi.tiangolo.com/release-notes/",
        locator="chunk:0",
        source_updated_at=datetime(2026, 1, 1, tzinfo=UTC),
        text="Public release content",
        score=1.0,
    )


class AnswerServiceFake:
    """Controlled answer implementation compatible with the RAG answer service."""

    def __init__(self) -> None:
        self.calls = 0

    def answer(
        self,
        question: str,
        mode: str,
        top_k: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None = None,
    ) -> tuple[str, list[Evidence], bool]:
        del question, mode, top_k, as_of, source_scopes
        self.calls += 1
        return "FastAPI changed.", [evidence()], False


class SlowAnswerServiceFake(AnswerServiceFake):
    """Blocks retrieval/generation until the test releases it."""

    def __init__(self) -> None:
        super().__init__()
        self.started = Event()
        self.release = Event()

    def answer(
        self,
        question: str,
        mode: str,
        top_k: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None = None,
    ) -> tuple[str, list[Evidence], bool]:
        self.started.set()
        assert self.release.wait(timeout=2)
        return super().answer(question, mode, top_k, as_of, source_scopes)


class FailingAnswerServiceFake:
    """Simulate a selected upstream provider failure."""

    def answer(
        self,
        question: str,
        mode: str,
        top_k: int,
        as_of: datetime | None,
        source_scopes: tuple[str, ...] | None = None,
    ) -> tuple[str, list[Evidence], bool]:
        del question, mode, top_k, as_of, source_scopes
        raise ProviderFailure("groq_http_error")


def event_body(event_id: str = "Ev-1") -> tuple[dict[str, object], dict[str, object]]:
    return (
        {"team_id": "T1", "api_app_id": "A1", "event_id": event_id},
        {"channel": "C1", "ts": "123.456", "text": "<@U1> What changed?"},
    )


def coordinator_for(
    service: object,
) -> tuple[SlackEventCoordinator, SlackQueryWorker, RecordingSlack, MemoryJobStore]:
    store = MemoryJobStore()
    client = RecordingSlack()
    worker = SlackQueryWorker(store, lambda: cast(AnswerService, service), client, queue_size=2)
    coordinator = SlackEventCoordinator(
        store,
        worker,
        "T1",
        "A1",
        lambda channel: "fastapi/fastapi" if channel == "C1" else None,
    )
    return coordinator, worker, client, store


def test_slow_query_is_acknowledged_before_background_answer() -> None:
    service = SlowAnswerServiceFake()
    coordinator, worker, client, _ = coordinator_for(service)
    worker.start()
    try:
        body, event = event_body()
        acknowledgement = coordinator.handle(body, event)
        assert acknowledgement.accepted is True
        assert acknowledgement.acknowledgement_ms < 1000
        assert service.started.wait(timeout=1)
        assert client.posts == []
        service.release.set()
        worker.wait_until_idle()
        assert len(client.posts) == 1
    finally:
        worker.stop()


def test_duplicate_event_does_not_repeat_model_call_or_thread_reply() -> None:
    service = AnswerServiceFake()
    coordinator, worker, client, store = coordinator_for(service)
    worker.start()
    try:
        body, event = event_body()
        first = coordinator.handle(body, event)
        second = coordinator.handle(body, event)
        worker.wait_until_idle()
        assert first.accepted is True
        assert second.duplicate is True
        assert service.calls == 1
        assert len(client.posts) == 1
        assert client.posts[0]["channel"] == "C1"
        assert client.posts[0]["thread_ts"] == "123.456"
        assert store.finished[0][0] == "Ev-1"
    finally:
        worker.stop()


def test_citation_format_is_clickable_and_escapes_untrusted_text() -> None:
    rendered = format_reply(
        "A < B",
        [evidence()],
        abstained=False,
        coverage_note="Coverage is bounded & may lag upstream.",
    )
    assert "A &lt; B" in rendered
    assert (
        "<https://fastapi.tiangolo.com/release-notes/|FastAPI release notes (chunk:0)>" in rendered
    )
    assert "Coverage is bounded &amp; may lag upstream." in rendered


def test_clarification_reply_preserves_safe_message_without_citations() -> None:
    rendered = format_reply(
        "Which release <or> code symbol do you mean?",
        [],
        abstained=True,
        coverage_note="Coverage is bounded & may lag upstream.",
    )
    assert "Which release &lt;or&gt; code symbol do you mean?" in rendered
    assert "Sources:" not in rendered
    assert "Coverage is bounded &amp; may lag upstream." in rendered


def test_provider_failure_posts_short_thread_reply() -> None:
    coordinator, worker, client, store = coordinator_for(FailingAnswerServiceFake())
    worker.start()
    try:
        body, event = event_body()
        assert coordinator.handle(body, event).accepted is True
        worker.wait_until_idle()
        assert "could not query" in str(client.posts[0]["text"])
        assert store.failed[0][1] == "provider_failure"
    finally:
        worker.stop()


def test_disabled_repository_is_rechecked_before_queued_answer() -> None:
    service = AnswerServiceFake()
    store = MemoryJobStore()
    client = RecordingSlack()
    worker = SlackQueryWorker(
        store,
        lambda: cast(AnswerService, service),
        client,
        queue_size=2,
        repository_is_active=lambda _: False,
    )
    item = SlackWorkItem(
        "Ev-disabled", "T1", "C1", "123.456", "What changed?", ("fastapi/fastapi",)
    )
    assert store.create(item, 1)
    worker.start()
    try:
        assert worker.submit(item)
        worker.wait_until_idle()
        assert service.calls == 0
        assert len(client.posts) == 1
        assert client.posts[0]["thread_ts"] == "123.456"
        assert "no longer active" in str(client.posts[0]["text"])
    finally:
        worker.stop()


def test_wrong_workspace_is_ignored() -> None:
    coordinator, worker, client, _ = coordinator_for(AnswerServiceFake())
    body, event = event_body()
    body["team_id"] = "other-workspace"
    acknowledgement = coordinator.handle(body, event)
    assert acknowledgement.accepted is False
    assert client.posts == []
    del worker


def test_unmapped_channel_gets_clarification_without_model_call() -> None:
    service = AnswerServiceFake()
    coordinator, worker, client, store = coordinator_for(service)
    worker.start()
    try:
        body, event = event_body()
        event["channel"] = "CUNKNOWN"
        assert coordinator.handle(body, event).accepted is True
        assert coordinator.handle(body, event).duplicate is True
        worker.wait_until_idle()
        assert service.calls == 0
        assert len(client.posts) == 1
        assert "channel assigned" in str(client.posts[0]["text"])
        assert store.finished[0][0] == "Ev-1"
    finally:
        worker.stop()


def test_cross_repository_question_gets_clarification() -> None:
    service = AnswerServiceFake()
    coordinator, worker, client, _ = coordinator_for(service)
    worker.start()
    try:
        body, event = event_body()
        event["text"] = "<@U1> What changed in php/php-src?"
        assert coordinator.handle(body, event).accepted is True
        worker.wait_until_idle()
        assert service.calls == 0
        assert len(client.posts) == 1
    finally:
        worker.stop()
