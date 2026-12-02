"""SQLite-backed state primitives for inbound message deduplication."""

from __future__ import annotations

import math
import sqlite3
from dataclasses import dataclass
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

    def try_acquire_many(
        self,
        reservations: tuple[tuple[str, str, int | float], ...],
        *,
        now: datetime | None = None,
    ) -> bool:
        """Atomically acquire several cooldown keys or acquire none of them."""
        if not reservations:
            raise ValueError("At least one cooldown reservation is required.")

        validated: list[tuple[str, str, int | float]] = []
        for scope, subject_id, duration in reservations:
            scope = ProcessedMessageStore._validate_identifier(scope, "scope")
            subject_id = ProcessedMessageStore._validate_identifier(subject_id, "subject_id")
            if (
                isinstance(duration, bool)
                or not isinstance(duration, (int, float))
                or not math.isfinite(duration)
                or duration < 0
            ):
                raise ValueError("cooldown_seconds must be a non-negative number.")
            validated.append((scope, subject_id, duration))

        current_time = now or datetime.now(UTC)
        if current_time.tzinfo is None or current_time.utcoffset() is None:
            raise ValueError("Cooldown evaluation requires a timezone-aware datetime.")
        current_time = current_time.astimezone(UTC)
        current_time_text = current_time.isoformat()

        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            for scope, subject_id, duration in validated:
                row = connection.execute(
                    """
                    SELECT last_allowed_at FROM cooldowns
                    WHERE scope = ? AND subject_id = ?
                    """,
                    (scope, subject_id),
                ).fetchone()
                if row is not None:
                    previous_time = datetime.fromisoformat(row["last_allowed_at"])
                    elapsed = (current_time - previous_time).total_seconds()
                    if elapsed < duration:
                        connection.rollback()
                        return False

            for scope, subject_id, _ in validated:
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
        event_type = ProcessedMessageStore._validate_identifier(event_type, "event_type")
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


@dataclass(frozen=True, slots=True)
class EmergencyStopState:
    """Current persisted state of the global outbound stop control."""

    active: bool
    reason: str
    updated_at: str


class EmergencyStopStore:
    """Persist a global stop switch, initialized in the stopped state.

    The application must check this state immediately before every outbound
    provider call. Activating the stop prevents later authorization decisions;
    it cannot recall a message already handed to a provider.
    """

    _CONTROL_KEY = "global_emergency_stop"

    def __init__(self, database_path: str | Path, *, timeout: float = 10.0) -> None:
        self.database_path = Path(database_path)
        self.timeout = timeout
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS system_controls (
                    control_key TEXT PRIMARY KEY,
                    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
                    reason TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                INSERT OR IGNORE INTO system_controls
                    (control_key, enabled, reason, updated_at)
                VALUES (?, 1, 'startup_default', ?)
                """,
                (self._CONTROL_KEY, datetime.now(UTC).isoformat()),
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
    def _validate_reason(reason: str) -> str:
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("reason must be a non-empty string.")
        return reason

    def activate(self, reason: str) -> EmergencyStopState:
        """Activate the global stop immediately and persist the reason."""
        reason = self._validate_reason(reason)
        return self._set_state(True, reason)

    def deactivate(self, reason: str) -> EmergencyStopState:
        """Release the stop only through an explicit owner action."""
        reason = self._validate_reason(reason)
        return self._set_state(False, reason)

    def _set_state(self, active: bool, reason: str) -> EmergencyStopState:
        updated_at = datetime.now(UTC).isoformat()
        connection = self._connect()
        try:
            connection.execute(
                """
                UPDATE system_controls
                SET enabled = ?, reason = ?, updated_at = ?
                WHERE control_key = ?
                """,
                (int(active), reason, updated_at, self._CONTROL_KEY),
            )
            connection.commit()
        finally:
            connection.close()
        return self.get_state()

    def get_state(self) -> EmergencyStopState:
        """Read the stop state; a missing control row is treated as stopped."""
        connection = self._connect()
        try:
            row = connection.execute(
                """
                SELECT enabled, reason, updated_at
                FROM system_controls
                WHERE control_key = ?
                """,
                (self._CONTROL_KEY,),
            ).fetchone()
            if row is None:
                return EmergencyStopState(
                    active=True,
                    reason="state_missing_fail_closed",
                    updated_at="",
                )
            return EmergencyStopState(
                active=row["enabled"] == 1,
                reason=str(row["reason"]),
                updated_at=str(row["updated_at"]),
            )
        finally:
            connection.close()

    def is_active(self) -> bool:
        """Return whether outbound actions must be blocked."""
        return self.get_state().active
