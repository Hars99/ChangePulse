"""Slack Bolt Socket Mode entry point for one configured development workspace."""

from __future__ import annotations

from logging import Formatter, StreamHandler, getLogger
from threading import Event

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from app.config import Settings
from app.db import get_engine
from app.query_service import get_answer_service, get_coverage_note
from app.repository_registry import RepositoryRegistry
from services.slack.service import (
    SlackEventCoordinator,
    SlackQueryWorker,
    SqlSlackJobStore,
)

LOGGER = getLogger("changepulse.slack")


def configure_diagnostic_logging() -> None:
    """Send only this module's metadata-only diagnostics to the worker console."""

    LOGGER.setLevel("INFO")
    LOGGER.propagate = False
    if not LOGGER.handlers:
        handler = StreamHandler()
        handler.setFormatter(Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        LOGGER.addHandler(handler)


def register_handlers(app: App, coordinator: SlackEventCoordinator) -> None:
    """Register handlers which only enqueue eligible events before Bolt auto-acknowledges them."""

    @app.event("app_mention")
    def handle_mention(body: dict[str, object], event: dict[str, object]) -> None:
        LOGGER.info("slack_event_received event_type=app_mention")
        acknowledgement = coordinator.handle(body, event)
        LOGGER.info(
            "event_acknowledged accepted=%s duplicate=%s",
            acknowledgement.accepted,
            acknowledgement.duplicate,
        )

    @app.event({"type": "message", "channel_type": "im"})
    def handle_direct_message(body: dict[str, object], event: dict[str, object]) -> None:
        LOGGER.info("slack_event_received event_type=message_im")
        acknowledgement = coordinator.handle(body, event)
        LOGGER.info(
            "event_acknowledged accepted=%s duplicate=%s",
            acknowledgement.accepted,
            acknowledgement.duplicate,
        )


def run() -> None:
    """Start the local Socket Mode process after all required identity settings exist."""

    configure_diagnostic_logging()
    settings = Settings()
    if (
        not settings.slack_bot_token
        or not settings.slack_app_token
        or not settings.slack_team_id
        or not settings.slack_app_id
    ):
        raise RuntimeError("slack_identity_not_configured")
    store = SqlSlackJobStore(get_engine())
    app = App(token=settings.slack_bot_token)
    registry = RepositoryRegistry(get_engine())
    worker = SlackQueryWorker(
        store,
        get_answer_service,
        app.client,
        settings.slack_queue_size,
        registry.is_active,
        get_coverage_note,
    )
    coordinator = SlackEventCoordinator(
        store,
        worker,
        settings.slack_team_id,
        settings.slack_app_id,
        registry.resolve_channel,
    )
    register_handlers(app, coordinator)
    try:
        interrupted = store.notify_interrupted(app.client)
        LOGGER.info("interrupted_jobs_notified count=%s", interrupted)
    except Exception:
        # Keep Socket Mode available; queued receipts remain for the next
        # restart attempt. Never log Slack response bodies or token details.
        LOGGER.warning("interrupted_job_notification_failed")
    worker.start()
    try:
        handler = SocketModeHandler(app, settings.slack_app_token)
        handler.connect()  # type: ignore[no-untyped-call]
        LOGGER.info("socket_connected")
        LOGGER.info("bolt_app_running")
        Event().wait()
    finally:
        if "handler" in locals():
            handler.close()  # type: ignore[no-untyped-call]
        worker.stop()


if __name__ == "__main__":
    run()
