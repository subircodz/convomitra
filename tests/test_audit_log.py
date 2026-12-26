import sqlite3
from datetime import UTC, datetime

import pytest

from convomitra.core.audit import AuditLog


def test_audit_event_is_persisted_and_returned(tmp_path) -> None:
    database_path = tmp_path / "state.sqlite3"
    log = AuditLog(database_path)
    event_id = log.record_event(
        event_type="inbound_policy",
        decision="rejected",
        reason="contact_not_approved",
        occurred_at=datetime(2026, 12, 3, 10, 0, tzinfo=UTC),
        provider="test-provider",
        message_id="message-1",
        sender_id="sender-1",
        conversation_id="chat-1",
    )

    events = AuditLog(database_path).list_events()
    assert len(events) == 1
    assert events[0].event_id == event_id
    assert events[0].decision == "rejected"
    assert events[0].reason == "contact_not_approved"
    assert events[0].sender_id == "sender-1"


def test_audit_events_are_append_only_and_newest_first(tmp_path) -> None:
    log = AuditLog(tmp_path / "state.sqlite3")
    first = log.record_event(
        event_type="inbound", decision="allowed", reason="matched"
    )
    second = log.record_event(
        event_type="outbound", decision="blocked", reason="emergency_stop"
    )

    events = log.list_events()
    assert [event.event_id for event in events] == [second, first]


def test_audit_result_limit_is_respected(tmp_path) -> None:
    log = AuditLog(tmp_path / "state.sqlite3")
    for index in range(3):
        log.record_event(
            event_type="test", decision="ignored", reason=f"reason-{index}"
        )

    assert len(log.list_events(limit=2)) == 2


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_invalid_audit_limit_is_rejected(tmp_path, limit) -> None:
    log = AuditLog(tmp_path / "state.sqlite3")
    with pytest.raises(ValueError, match="positive integer"):
        log.list_events(limit=limit)


def test_naive_audit_timestamp_is_rejected(tmp_path) -> None:
    log = AuditLog(tmp_path / "state.sqlite3")
    with pytest.raises(ValueError, match="timezone-aware"):
        log.record_event(
            event_type="test",
            decision="ignored",
            reason="test",
            occurred_at=datetime(2026, 12, 3),
        )


def test_blank_required_audit_fields_are_rejected(tmp_path) -> None:
    log = AuditLog(tmp_path / "state.sqlite3")
    with pytest.raises(ValueError, match="event_type"):
        log.record_event(event_type=" ", decision="ignored", reason="test")
    with pytest.raises(ValueError, match="sender_id"):
        log.record_event(
            event_type="test", decision="ignored", reason="test", sender_id=" "
        )


def test_audit_records_cannot_be_updated_or_deleted(tmp_path) -> None:
    database_path = tmp_path / "state.sqlite3"
    log = AuditLog(database_path)
    log.record_event(event_type="test", decision="allowed", reason="test")

    connection = sqlite3.connect(database_path)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("UPDATE audit_events SET reason = 'changed'")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("DELETE FROM audit_events")
    finally:
        connection.close()
