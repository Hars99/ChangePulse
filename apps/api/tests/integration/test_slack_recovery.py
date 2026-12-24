"""PostgreSQL recovery of accepted Slack receipts without stored message text."""

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text

from alembic import command
from services.slack.service import SlackWorkItem, SqlSlackJobStore


class Client:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.posts: list[tuple[str, str, str]] = []

    def chat_postMessage(self, *, channel: str, thread_ts: str, text: str, mrkdwn: bool) -> object:
        assert mrkdwn
        if self.fail:
            raise RuntimeError("simulated Slack failure")
        self.posts.append((channel, thread_ts, text))
        return {}


@pytest.mark.integration
def test_restart_notice_is_threaded_and_deduplicated(integration_database_url: str) -> None:
    command.upgrade(Config(str(Path(__file__).parents[2] / "alembic.ini")), "head")
    engine = create_engine(integration_database_url)
    try:
        with engine.begin() as connection:
            connection.execute(text("TRUNCATE slack_query_jobs"))
        store = SqlSlackJobStore(engine)
        item = SlackWorkItem(
            "Ev-restart", "T1", "C1", "123.456", "private question", ("php/php-src",)
        )
        assert store.create(item, 3)
        failing = Client(fail=True)
        with pytest.raises(RuntimeError, match="simulated Slack failure"):
            store.notify_interrupted(failing)
        with engine.connect() as connection:
            assert (
                connection.execute(
                    text("SELECT status FROM slack_query_jobs WHERE event_id = 'Ev-restart'")
                ).scalar_one()
                == "queued"
            )
        client = Client()
        assert store.notify_interrupted(client) == 1
        assert store.notify_interrupted(client) == 0
        assert len(client.posts) == 1
        assert client.posts[0][:2] == ("C1", "123.456")
        assert "resend" in client.posts[0][2]
        assert "private question" not in client.posts[0][2]
        assert not store.create(item, 3)
        with engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT status, error_code FROM slack_query_jobs WHERE event_id = 'Ev-restart'"
                )
            ).one()
        assert row == ("failed", "worker_restarted")
    finally:
        engine.dispose()
