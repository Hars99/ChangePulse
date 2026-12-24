"""Bounded Slack event queue and public-evidence reply worker."""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from logging import getLogger
from queue import Empty, Full, Queue
from typing import Protocol

from sqlalchemy import Engine, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import SlackQueryJob
from app.repository_registry import APPROVED_PUBLIC_REPOSITORIES
from packages.rag.core import AnswerService, Evidence, ProviderFailure

MENTION_PATTERN = re.compile(r"<@[^>]+>")
LOGGER = getLogger("changepulse.slack")


def _diagnostic(event: str, **fields: bool | int | str) -> None:
    """Emit metadata-only diagnostics; callers must never pass Slack payload values."""

    details = " ".join(f"{key}={value}" for key, value in fields.items())
    LOGGER.info("%s %s", event, details)


class SlackClient(Protocol):
    """Small Slack Web API surface used by the worker."""

    def chat_postMessage(
        self, *, channel: str, thread_ts: str, text: str, mrkdwn: bool
    ) -> object: ...


class SlackJobStore(Protocol):
    """Persist metadata-only event dedupe and outcome state."""

    def create(self, item: SlackWorkItem, acknowledgement_ms: int) -> bool: ...

    def finish(self, event_id: str, answer_latency_ms: int) -> None: ...

    def fail(
        self, event_id: str, error_code: str, answer_latency_ms: int | None = None
    ) -> None: ...


@dataclass(frozen=True)
class SlackWorkItem:
    """In-memory query text plus delivery metadata; query text is never persisted."""

    event_id: str
    team_id: str
    channel_id: str
    thread_ts: str
    question: str
    source_scope: tuple[str, ...]


@dataclass(frozen=True)
class SlackAcknowledgement:
    """Result available before Bolt returns its automatic event acknowledgement."""

    accepted: bool
    duplicate: bool
    acknowledgement_ms: int
    rejection_reason: str | None = None


class SqlSlackJobStore:
    """PostgreSQL-backed Slack event receipt store without raw Slack text."""

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    def create(self, item: SlackWorkItem, acknowledgement_ms: int) -> bool:
        with Session(self._engine) as session:
            session.add(
                SlackQueryJob(
                    event_id=item.event_id,
                    team_id=item.team_id,
                    channel_id=item.channel_id,
                    thread_ts=item.thread_ts,
                    status="queued",
                    acknowledgement_ms=acknowledgement_ms,
                )
            )
            try:
                session.commit()
            except IntegrityError:
                session.rollback()
                return False
        return True

    def notify_interrupted(self, client: SlackClient) -> int:
        """Tell users to resend accepted work lost on restart without storing query text."""

        notified = 0
        while True:
            with Session(self._engine) as session, session.begin():
                job = session.scalar(
                    select(SlackQueryJob)
                    .where(SlackQueryJob.status == "queued")
                    .order_by(SlackQueryJob.created_at, SlackQueryJob.id)
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
                if job is None:
                    return notified
                client.chat_postMessage(
                    channel=job.channel_id,
                    thread_ts=job.thread_ts,
                    text="ChangePulse restarted before answering. Please resend your question.",
                    mrkdwn=True,
                )
                job.status = "failed"
                job.error_code = "worker_restarted"
                job.completed_at = datetime.now(UTC)
                notified += 1

    def finish(self, event_id: str, answer_latency_ms: int) -> None:
        self._update(event_id, "completed", answer_latency_ms=answer_latency_ms)

    def fail(self, event_id: str, error_code: str, answer_latency_ms: int | None = None) -> None:
        self._update(event_id, "failed", error_code=error_code, answer_latency_ms=answer_latency_ms)

    def _update(
        self,
        event_id: str,
        status: str,
        error_code: str | None = None,
        answer_latency_ms: int | None = None,
    ) -> None:
        with Session(self._engine) as session:
            session.execute(
                update(SlackQueryJob)
                .where(SlackQueryJob.event_id == event_id)
                .values(
                    status=status,
                    error_code=error_code,
                    answer_latency_ms=answer_latency_ms,
                    completed_at=datetime.now(UTC),
                )
            )
            session.commit()


class SlackQueryWorker:
    """A single bounded worker invoking cited answers outside Bolt listeners."""

    def __init__(
        self,
        job_store: SlackJobStore,
        answer_service_factory: Callable[[], AnswerService],
        client: SlackClient,
        queue_size: int,
        repository_is_active: Callable[[str], bool] | None = None,
        coverage_note: Callable[[tuple[str, ...]], str] | None = None,
    ) -> None:
        self._job_store = job_store
        self._answer_service_factory = answer_service_factory
        self._client = client
        self._repository_is_active = repository_is_active or (lambda _: True)
        self._coverage_note = coverage_note
        self._queue: Queue[SlackWorkItem | None] = Queue(maxsize=queue_size)
        self._thread = threading.Thread(
            target=self._run, name="changepulse-slack-worker", daemon=True
        )

    def start(self) -> None:
        """Start the one local worker thread once before Socket Mode receives events."""

        if not self._thread.is_alive():
            self._thread.start()
            _diagnostic("worker_started")

    def submit(self, item: SlackWorkItem) -> bool:
        """Queue a query without waiting for retrieval or generation."""

        try:
            self._queue.put_nowait(item)
        except Full:
            self._job_store.fail(item.event_id, "queue_full")
            _diagnostic("event_rejected_reason", reason="queue_full")
            return False
        _diagnostic("job_enqueued")
        return True

    def stop(self) -> None:
        """Stop after the current query when the local Socket Mode process exits."""

        self._queue.put(None)
        self._thread.join(timeout=5)

    def wait_until_idle(self) -> None:
        """Wait for already-accepted local work; used by deterministic tests only."""

        self._queue.join()

    def _run(self) -> None:
        while True:
            try:
                item = self._queue.get(timeout=0.5)
            except Empty:
                continue
            try:
                if item is None:
                    return
                self._answer(item)
            finally:
                self._queue.task_done()

    def _answer(self, item: SlackWorkItem) -> None:
        started = time.monotonic()
        _diagnostic("job_started")
        try:
            if not item.source_scope:
                self._client.chat_postMessage(
                    channel=item.channel_id,
                    thread_ts=item.thread_ts,
                    text="Please ask in the channel assigned to the repository you mean.",
                    mrkdwn=True,
                )
                self._job_store.finish(item.event_id, _elapsed_ms(started))
                _diagnostic("reply_posted", clarification=True)
                return
            if not self._repository_is_active(item.source_scope[0]):
                self._client.chat_postMessage(
                    channel=item.channel_id,
                    thread_ts=item.thread_ts,
                    text="This repository is no longer active. Please ask an administrator.",
                    mrkdwn=True,
                )
                self._job_store.finish(item.event_id, _elapsed_ms(started))
                _diagnostic("reply_posted", repository_disabled=True)
                return
            answer, citations, abstained = self._answer_service_factory().answer(
                item.question, "hybrid", 5, None, item.source_scope
            )
            _diagnostic("retrieval_completed")
            _diagnostic("generation_completed")
            self._client.chat_postMessage(
                channel=item.channel_id,
                thread_ts=item.thread_ts,
                text=format_reply(
                    answer,
                    citations,
                    abstained,
                    self._coverage_note(item.source_scope) if self._coverage_note else None,
                ),
                mrkdwn=True,
            )
            _diagnostic("reply_posted")
            self._job_store.finish(item.event_id, _elapsed_ms(started))
        except ProviderFailure:
            _diagnostic("job_failed", reason="provider_failure")
            self._safe_failure_reply(item, "provider_failure", started)
        except RuntimeError:
            _diagnostic("job_failed", reason="query_failure")
            self._safe_failure_reply(item, "query_failure", started)

    def _safe_failure_reply(self, item: SlackWorkItem, error_code: str, started: float) -> None:
        try:
            self._client.chat_postMessage(
                channel=item.channel_id,
                thread_ts=item.thread_ts,
                text=(
                    "ChangePulse could not query its public-evidence provider right now. "
                    "Please try again shortly."
                ),
                mrkdwn=True,
            )
            _diagnostic("reply_posted", failure_reply=True)
        finally:
            self._job_store.fail(item.event_id, error_code, _elapsed_ms(started))


class SlackEventCoordinator:
    """Validate one-workspace Slack events, persist dedupe, and enqueue without inference."""

    def __init__(
        self,
        job_store: SlackJobStore,
        worker: SlackQueryWorker,
        expected_team_id: str,
        expected_app_id: str,
        resolve_channel: Callable[[str], str | None],
    ) -> None:
        self._job_store = job_store
        self._worker = worker
        self._expected_team_id = expected_team_id
        self._expected_app_id = expected_app_id
        self._resolve_channel = resolve_channel

    def handle(self, body: dict[str, object], event: dict[str, object]) -> SlackAcknowledgement:
        """Return quickly after queuing an eligible mention or direct message exactly once."""

        started = time.monotonic()
        if (
            body.get("team_id") != self._expected_team_id
            or body.get("api_app_id") != self._expected_app_id
        ):
            _diagnostic("identity_validation_result", matched=False)
            _diagnostic("event_rejected_reason", reason="identity_mismatch")
            return SlackAcknowledgement(False, False, _elapsed_ms(started), "identity_mismatch")
        _diagnostic("identity_validation_result", matched=True)
        if event.get("bot_id") or event.get("subtype"):
            _diagnostic("event_rejected_reason", reason="bot_or_subtype")
            return SlackAcknowledgement(False, False, _elapsed_ms(started), "bot_or_subtype")
        event_id = body.get("event_id")
        channel_id = event.get("channel")
        timestamp = event.get("thread_ts") or event.get("ts")
        text = event.get("text")
        if (
            not isinstance(event_id, str)
            or not event_id
            or not isinstance(channel_id, str)
            or not channel_id
            or not isinstance(timestamp, str)
            or not timestamp
            or not isinstance(text, str)
            or not text
        ):
            _diagnostic("event_rejected_reason", reason="invalid_event_metadata")
            return SlackAcknowledgement(
                False, False, _elapsed_ms(started), "invalid_event_metadata"
            )
        question = MENTION_PATTERN.sub("", text).strip()
        if not question:
            _diagnostic("event_rejected_reason", reason="empty_question")
            return SlackAcknowledgement(False, False, _elapsed_ms(started), "empty_question")
        repository = self._resolve_channel(channel_id)
        if repository and any(
            name != repository and name.lower() in question.lower()
            for name in APPROVED_PUBLIC_REPOSITORIES
        ):
            repository = None
            _diagnostic("event_rejected_reason", reason="cross_repository_question")
        if repository is None:
            _diagnostic("event_rejected_reason", reason="unmapped_or_disabled_channel")
        item = SlackWorkItem(
            event_id,
            self._expected_team_id,
            channel_id,
            timestamp,
            question[:2000],
            (repository,) if repository else (),
        )
        acknowledgement_ms = _elapsed_ms(started)
        if not self._job_store.create(item, acknowledgement_ms):
            _diagnostic("event_rejected_reason", reason="duplicate_event")
            return SlackAcknowledgement(False, True, acknowledgement_ms, "duplicate_event")
        if not self._worker.submit(item):
            return SlackAcknowledgement(False, False, acknowledgement_ms, "queue_full")
        return SlackAcknowledgement(True, False, acknowledgement_ms)


def format_reply(
    answer: str, citations: list[Evidence], abstained: bool, coverage_note: str | None = None
) -> str:
    """Render a public answer with backend-validated, clickable Slack citations."""

    if abstained:
        response = _safe_text(answer)
        return response + (f"\n\n{_safe_text(coverage_note)}" if coverage_note else "")
    citation_lines = [
        f"• <{_safe_url(item.canonical_url)}|{_safe_text(item.title)} ({_safe_text(item.locator)})>"
        for item in citations
    ]
    response = f"{_safe_text(answer)}\n\nSources:\n" + "\n".join(citation_lines)
    return response + (f"\n\n{_safe_text(coverage_note)}" if coverage_note else "")


def _elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def _safe_text(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _safe_url(value: str) -> str:
    return value.replace("|", "%7C").replace(">", "%3E")
