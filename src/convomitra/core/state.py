"""SQLite-backed state primitives for inbound message deduplication."""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from convomitra.core.validation import require_non_empty_string


class ProcessedMessageStore:
    """Persist message claims so duplicate inbound events are rejected.

    Each operation uses its own SQLite connection. A write transaction obtains
    SQLite's reserved write lock before inserting, so concurrent workers cannot
    both claim the same provider/message identifier.

    A successful claim is permanent in this first implementation. If a process
    crashes after claiming but before completing the external action, the event
    remains reserved for manual reconciliation. This deliberately favors
    duplicate prevention over automatic retry until an explicit lease and
    provider-idempotency strategy is designed.
    """

    def __init__(self, database_path: str | Path, *, timeout: float = 10.0) -> None:
        self.database_path = Path(database_path)
        self.timeout = timeout
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=self.timeout)
        connection.row_factory = sqlite3.Row
        connection.execute(f"PRAGMA busy_timeout = {int(self.timeout * 1000)}")
        return connection

    def _initialize(self) -> None:
        connection = self._connect()
        try:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS processed_messages (
                    provider TEXT NOT NULL,
                    message_id TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'processing'
                        CHECK (status IN ('processing', 'completed')),
                    claimed_at TEXT NOT NULL,
                    completed_at TEXT,
                    outbound_authorized_at TEXT,
                    PRIMARY KEY (provider, message_id)
                )
                """
            )
            columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(processed_messages)")
            }
            if "outbound_authorized_at" not in columns:
                connection.execute(
                    "ALTER TABLE processed_messages ADD COLUMN outbound_authorized_at TEXT"
                )
            connection.commit()
        finally:
            connection.close()

    @staticmethod
    def _validate_identifier(value: str, field_name: str) -> str:
        return require_non_empty_string(value, field_name)

    def claim_message(self, provider: str, message_id: str) -> bool:
        """Atomically reserve a message identifier exactly once.

        Returns True only for the worker that creates the reservation. Returns
        False when the provider/message pair has already been claimed.
        """
        provider = self._validate_identifier(provider, "provider")
        message_id = self._validate_identifier(message_id, "message_id")
        claimed_at = datetime.now(UTC).isoformat()

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO processed_messages
                    (provider, message_id, status, claimed_at)
                VALUES (?, ?, 'processing', ?)
                """,
                (provider, message_id, claimed_at),
            )
            connection.commit()
            return cursor.rowcount == 1
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def authorize_outbound_once(self, provider: str, message_id: str) -> bool:
        """Reserve the single outbound authorization for a claimed inbound event."""
        provider = self._validate_identifier(provider, "provider")
        message_id = self._validate_identifier(message_id, "message_id")
        authorized_at = datetime.now(UTC).isoformat()
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                """
                UPDATE processed_messages
                SET outbound_authorized_at = ?
                WHERE provider = ? AND message_id = ?
                  AND status = 'processing'
                  AND outbound_authorized_at IS NULL
                """,
                (authorized_at, provider, message_id),
            )
            connection.commit()
            return cursor.rowcount == 1
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def mark_completed(self, provider: str, message_id: str) -> bool:
        """Mark a previously claimed message as completed.

        Returns False if no matching reservation exists. Repeating this call
        for an already completed message is harmless and returns False.
        """
        provider = self._validate_identifier(provider, "provider")
        message_id = self._validate_identifier(message_id, "message_id")
        completed_at = datetime.now(UTC).isoformat()

        connection = self._connect()
        try:
            cursor = connection.execute(
                """
                UPDATE processed_messages
                SET status = 'completed', completed_at = ?
                WHERE provider = ? AND message_id = ? AND status = 'processing'
                """,
                (completed_at, provider, message_id),
            )
            connection.commit()
            return cursor.rowcount == 1
        finally:
            connection.close()

    def get_status(self, provider: str, message_id: str) -> str | None:
        """Return processing status, or None if the message was never claimed."""
        provider = self._validate_identifier(provider, "provider")
        message_id = self._validate_identifier(message_id, "message_id")

        connection = self._connect()
        try:
            row = connection.execute(
                """
                SELECT status
                FROM processed_messages
                WHERE provider = ? AND message_id = ?
                """,
                (provider, message_id),
            ).fetchone()
            return None if row is None else str(row["status"])
        finally:
            connection.close()
