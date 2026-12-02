"""Database-generated dates use the measured DB clock, preserving all other assertions."""

from datetime import UTC, datetime, timedelta

import pytest

from tests.support.v8_pipeline import Correspondence


def test_database_review_time_does_not_assume_host_clock_sync():
    comparison = Correspondence()
    host = datetime(2026, 12, 2, tzinfo=UTC)
    database = host - timedelta(seconds=5)
    comparison.database_window = database, database + timedelta(seconds=1)
    old = {"$date": "2026-12-01T00:00:00.000Z"}
    comparison.date(
        database, old, (("123", "review"), "created_at"), host, host + timedelta(seconds=1)
    )
    with pytest.raises(AssertionError):
        comparison.date(
            database, old, (("123", "review"), "reviewed_at"), host, host + timedelta(seconds=1)
        )
    with pytest.raises(AssertionError):
        comparison.date(
            database + timedelta(milliseconds=1),
            old,
            (("123", "review"), "created_at"),
            host,
            host + timedelta(seconds=1),
        )


def test_document_db_timestamp_requires_metadata_step():
    comparison = Correspondence()
    host = datetime(2026, 12, 2, tzinfo=UTC)
    database = host - timedelta(seconds=5)
    comparison.database_window = database, database + timedelta(seconds=1)
    old = {"$date": "2026-12-01T00:00:00.000Z"}
    with pytest.raises(AssertionError):
        comparison.date(
            database, old, (("123", "document"), "updated_at"), host, host + timedelta(seconds=1)
        )
    comparison.metadata_step = True
    comparison.date(
        database, old, (("123", "document"), "updated_at"), host, host + timedelta(seconds=1)
    )
    with pytest.raises(AssertionError):
        comparison.date(
            database, old, (("123", "document"), "publish_time"), host, host + timedelta(seconds=1)
        )
