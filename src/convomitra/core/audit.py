"""Metadata-only append audit log."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from convomitra.core.validation import require_non_empty_string


@dataclass(frozen=True, slots=True)
class AuditEvent:
    """A metadata-only record of a policy or processing decision."""

    event_id: int
    event_type: str
    decision: str
    reason: str
    occurred_at: str
    provider: str | None
    message_id: str | None
    sender_id: str | None
    conversation_id: str | None


class AuditLog:
    """Append-only SQLite audit log that deliberately excludes message text."""

    def __init__(self, database_path: str | Path, *, timeout: float = 10.0) -> None:
        self.database_path = Path(database_path)
        self.timeout = timeout
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    provider TEXT,
                    message_id TEXT,
                    sender_id TEXT,
                    conversation_id TEXT
                )
                """
            )
            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS audit_events_no_update
                BEFORE UPDATE ON audit_events
                BEGIN
                    SELECT RAISE(ABORT, 'audit events are append-only');
                END
                """
            )
            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS audit_events_no_delete
                BEFORE DELETE ON audit_events
                BEGIN
                    SELECT RAISE(ABORT, 'audit events are append-only');
                END
                """
            )
            connection.commit()
        finally:
            connection.close()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=self.timeout)
        connection.row_factory = sqlite3.Row
        connection.execute(f"PRAGMA busy_timeout = {int(self.timeout * 1000)}")
        return connection

    @staticmethod
    def _optional_identifier(value: str | None, field_name: str) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field_name} must be a non-empty string when provided.")
        return value

    def record_event(
        self,
        *,
        event_type: str,
        decision: str,
        reason: str,
        occurred_at: datetime | None = None,
        provider: str | None = None,
        message_id: str | None = None,
        sender_id: str | None = None,
        conversation_id: str | None = None,
    ) -> int:
        """Append an event and return its database ID.

        Message body and generated reply content are intentionally not accepted
        as fields, reducing the amount of personal conversation data retained.
        """
        event_type = require_non_empty_string(event_type, "event_type")
        decision = ProcessedMessageStore._validate_identifier(decision, "decision")
        reason = ProcessedMessageStore._validate_identifier(reason, "reason")
        provider = self._optional_identifier(provider, "provider")
        message_id = self._optional_identifier(message_id, "message_id")
        sender_id = self._optional_identifier(sender_id, "sender_id")
        conversation_id = self._optional_identifier(conversation_id, "conversation_id")

        timestamp = occurred_at or datetime.now(UTC)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError("Audit timestamp must be timezone-aware.")
        timestamp_text = timestamp.astimezone(UTC).isoformat()

        connection = self._connect()
        try:
            cursor = connection.execute(
                """
                INSERT INTO audit_events (
                    event_type, decision, reason, occurred_at,
                    provider, message_id, sender_id, conversation_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_type,
                    decision,
                    reason,
                    timestamp_text,
                    provider,
                    message_id,
                    sender_id,
                    conversation_id,
                ),
            )
            connection.commit()
            return int(cursor.lastrowid)
        finally:
            connection.close()

    def list_events(self, *, limit: int = 100) -> tuple[AuditEvent, ...]:
        """Return newest audit events first, with a bounded result size."""
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer.")
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT event_id, event_type, decision, reason, occurred_at,
                       provider, message_id, sender_id, conversation_id
                FROM audit_events
                ORDER BY event_id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return tuple(
                AuditEvent(
                    event_id=row["event_id"],
                    event_type=row["event_type"],
                    decision=row["decision"],
                    reason=row["reason"],
                    occurred_at=row["occurred_at"],
                    provider=row["provider"],
                    message_id=row["message_id"],
                    sender_id=row["sender_id"],
                    conversation_id=row["conversation_id"],
                )
                for row in rows
            )
        finally:
            connection.close()
