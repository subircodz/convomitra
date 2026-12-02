"""SQLite-backed state primitives for inbound message deduplication."""

from __future__ import annotations

import math
import sqlite3
from datetime import UTC, datetime
from pathlib import Path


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
                    PRIMARY KEY (provider, message_id)
                )
                """
            )
            connection.commit()
        finally:
            connection.close()

    @staticmethod
    def _validate_identifier(value: str, field_name: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field_name} must be a non-empty string.")
        return value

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


class ApprovedContactStore:
    """Persist the owner's explicit private-contact allowlist in SQLite."""

    def __init__(self, database_path: str | Path, *, timeout: float = 10.0) -> None:
        self.database_path = Path(database_path)
        self.timeout = timeout
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS approved_contacts (
                    sender_id TEXT PRIMARY KEY,
                    enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
                    approved_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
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
    def _validate_sender_id(sender_id: str) -> str:
        if not isinstance(sender_id, str) or not sender_id.strip():
            raise ValueError("sender_id must be a non-empty string.")
        return sender_id

    def approve(self, sender_id: str) -> None:
        """Add or re-enable a contact after explicit owner approval."""
        sender_id = self._validate_sender_id(sender_id)
        now = datetime.now(UTC).isoformat()
        connection = self._connect()
        try:
            connection.execute(
                """
                INSERT INTO approved_contacts (sender_id, enabled, approved_at, updated_at)
                VALUES (?, 1, ?, ?)
                ON CONFLICT(sender_id) DO UPDATE SET
                    enabled = 1,
                    updated_at = excluded.updated_at
                """,
                (sender_id, now, now),
            )
            connection.commit()
        finally:
            connection.close()

    def revoke(self, sender_id: str) -> bool:
        """Disable an approved contact without deleting its audit-relevant row."""
        sender_id = self._validate_sender_id(sender_id)
        now = datetime.now(UTC).isoformat()
        connection = self._connect()
        try:
            cursor = connection.execute(
                """
                UPDATE approved_contacts
                SET enabled = 0, updated_at = ?
                WHERE sender_id = ? AND enabled = 1
                """,
                (now, sender_id),
            )
            connection.commit()
            return cursor.rowcount == 1
        finally:
            connection.close()

    def is_approved(self, sender_id: str) -> bool:
        """Return True only for an explicitly approved and currently enabled ID."""
        sender_id = self._validate_sender_id(sender_id)
        connection = self._connect()
        try:
            row = connection.execute(
                "SELECT enabled FROM approved_contacts WHERE sender_id = ?",
                (sender_id,),
            ).fetchone()
            return row is not None and row["enabled"] == 1
        finally:
            connection.close()

    def list_approved(self) -> tuple[str, ...]:
        """Return enabled sender identifiers in stable order."""
        connection = self._connect()
        try:
            rows = connection.execute(
                "SELECT sender_id FROM approved_contacts WHERE enabled = 1 ORDER BY sender_id"
            ).fetchall()
            return tuple(str(row["sender_id"]) for row in rows)
        finally:
            connection.close()


class CooldownStore:
    """Atomically reserve per-subject actions subject to a time cooldown.

    The caller should acquire the cooldown immediately before attempting an
    outbound action. A failed send still consumes the cooldown in this initial
    conservative design, avoiding rapid repeated attempts while delivery state
    is uncertain.
    """

    def __init__(self, database_path: str | Path, *, timeout: float = 10.0) -> None:
        self.database_path = Path(database_path)
        self.timeout = timeout
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS cooldowns (
                    scope TEXT NOT NULL,
                    subject_id TEXT NOT NULL,
                    last_allowed_at TEXT NOT NULL,
                    PRIMARY KEY (scope, subject_id)
                )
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

    def try_acquire(
        self,
        scope: str,
        subject_id: str,
        cooldown_seconds: int | float,
        *,
        now: datetime | None = None,
    ) -> bool:
        """Return True and record the action time if the cooldown has elapsed.

        Scope separates policies such as contact and rule. The subject ID
        identifies the contact or rule within that scope. The optional clock
        value is injectable for deterministic tests and must be timezone-aware.
        """
        scope = ProcessedMessageStore._validate_identifier(scope, "scope")
        subject_id = ProcessedMessageStore._validate_identifier(subject_id, "subject_id")
        if (
            isinstance(cooldown_seconds, bool)
            or not isinstance(cooldown_seconds, (int, float))
            or not math.isfinite(cooldown_seconds)
            or cooldown_seconds < 0
        ):
            raise ValueError("cooldown_seconds must be a non-negative number.")

        current_time = now or datetime.now(UTC)
        if current_time.tzinfo is None or current_time.utcoffset() is None:
            raise ValueError("Cooldown evaluation requires a timezone-aware datetime.")
        current_time = current_time.astimezone(UTC)
        current_time_text = current_time.isoformat()

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT last_allowed_at
                FROM cooldowns
                WHERE scope = ? AND subject_id = ?
                """,
                (scope, subject_id),
            ).fetchone()

            if row is not None:
                previous_time = datetime.fromisoformat(row["last_allowed_at"])
                elapsed_seconds = (current_time - previous_time).total_seconds()
                if elapsed_seconds < cooldown_seconds:
                    connection.rollback()
                    return False

            connection.execute(
                """
                INSERT INTO cooldowns (scope, subject_id, last_allowed_at)
                VALUES (?, ?, ?)
                ON CONFLICT(scope, subject_id) DO UPDATE SET
                    last_allowed_at = excluded.last_allowed_at
                """,
                (scope, subject_id, current_time_text),
            )
            connection.commit()
            return True
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
