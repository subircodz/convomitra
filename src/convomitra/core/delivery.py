"""Persistent outbound delivery state and conservative retry controls."""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from pathlib import Path

from convomitra.core.validation import require_non_empty_string


class DeliveryStatus(StrEnum):
    PREPARED = "prepared"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class DeliveryRecord:
    delivery_id: int
    provider: str
    inbound_message_id: str
    recipient_id: str
    idempotency_key: str
    status: DeliveryStatus
    attempts: int
    created_at: str
    updated_at: str
    last_error: str | None


class DeliveryStore:
    """Persist one outbound delivery per inbound event.

    A timeout or process crash after an attempt begins is treated as UNKNOWN,
    not as a safe-to-retry failure. UNKNOWN deliveries can be retried only when
    the provider explicitly guarantees idempotency for the stored key.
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
                CREATE TABLE IF NOT EXISTS outbound_deliveries (
                    delivery_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    provider TEXT NOT NULL,
                    inbound_message_id TEXT NOT NULL,
                    recipient_id TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    status TEXT NOT NULL CHECK (
                        status IN ('prepared', 'sending', 'sent', 'failed', 'unknown')
                    ),
                    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_error TEXT,
                    UNIQUE (provider, inbound_message_id)
                )
                """
            )
            connection.commit()
        finally:
            connection.close()

    @staticmethod
    def _record(row: sqlite3.Row) -> DeliveryRecord:
        return DeliveryRecord(
            delivery_id=row["delivery_id"],
            provider=row["provider"],
            inbound_message_id=row["inbound_message_id"],
            recipient_id=row["recipient_id"],
            idempotency_key=row["idempotency_key"],
            status=DeliveryStatus(row["status"]),
            attempts=row["attempts"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_error=row["last_error"],
        )

    def create(
        self,
        provider: str,
        inbound_message_id: str,
        recipient_id: str,
    ) -> DeliveryRecord:
        """Create or return the single delivery record for an inbound event."""
        provider = require_non_empty_string(provider, "provider")
        inbound_message_id = require_non_empty_string(
            inbound_message_id, "inbound_message_id"
        )
        recipient_id = require_non_empty_string(recipient_id, "recipient_id")
        now = datetime.now(UTC).isoformat()
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """
                INSERT OR IGNORE INTO outbound_deliveries (
                    provider, inbound_message_id, recipient_id,
                    idempotency_key, status, attempts, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'prepared', 0, ?, ?)
                """,
                (
                    provider,
                    inbound_message_id,
                    recipient_id,
                    str(uuid.uuid4()),
                    now,
                    now,
                ),
            )
            row = connection.execute(
                """
                SELECT * FROM outbound_deliveries
                WHERE provider = ? AND inbound_message_id = ?
                """,
                (provider, inbound_message_id),
            ).fetchone()
            if row is None:
                raise RuntimeError("Delivery record could not be created.")
            if row["recipient_id"] != recipient_id:
                raise ValueError("An inbound event cannot be assigned to a different recipient.")
            connection.commit()
            return self._record(row)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def get(self, delivery_id: int) -> DeliveryRecord | None:
        if isinstance(delivery_id, bool) or not isinstance(delivery_id, int) or delivery_id < 1:
            raise ValueError("delivery_id must be a positive integer.")
        connection = self._connect()
        try:
            row = connection.execute(
                "SELECT * FROM outbound_deliveries WHERE delivery_id = ?",
                (delivery_id,),
            ).fetchone()
            return None if row is None else self._record(row)
        finally:
            connection.close()

    def begin_attempt(
        self,
        delivery_id: int,
        *,
        provider_supports_idempotency: bool = False,
    ) -> bool:
        """Reserve a send attempt without allowing unsafe retries.

        PREPARED and definite FAILED records may be attempted. UNKNOWN records
        require provider-side idempotency and reuse the original key.
        """
        if not isinstance(provider_supports_idempotency, bool):
            raise ValueError("provider_supports_idempotency must be a boolean.")
        if isinstance(delivery_id, bool) or not isinstance(delivery_id, int) or delivery_id < 1:
            raise ValueError("delivery_id must be a positive integer.")
        now = datetime.now(UTC).isoformat()
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT status FROM outbound_deliveries WHERE delivery_id = ?",
                (delivery_id,),
            ).fetchone()
            if row is None:
                connection.commit()
                return False
            status = DeliveryStatus(row["status"])
            retryable = status in (DeliveryStatus.PREPARED, DeliveryStatus.FAILED)
            safe_unknown_retry = (
                status is DeliveryStatus.UNKNOWN and provider_supports_idempotency
            )
            if not (retryable or safe_unknown_retry):
                connection.commit()
                return False
            cursor = connection.execute(
                """
                UPDATE outbound_deliveries
                SET status = 'sending', attempts = attempts + 1,
                    updated_at = ?, last_error = NULL
                WHERE delivery_id = ? AND status = ?
                """,
                (now, delivery_id, status.value),
            )
            connection.commit()
            return cursor.rowcount == 1
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def mark_sent(self, delivery_id: int) -> bool:
        """Record confirmed provider acceptance, including reconciliation of UNKNOWN."""
        return self._transition(
            delivery_id,
            allowed=(DeliveryStatus.SENDING, DeliveryStatus.UNKNOWN),
            target=DeliveryStatus.SENT,
        )

    def mark_failed(self, delivery_id: int, error: str) -> bool:
        """Record a definite provider rejection where delivery did not occur."""
        error = require_non_empty_string(error, "error")
        return self._transition(
            delivery_id,
            allowed=(DeliveryStatus.SENDING,),
            target=DeliveryStatus.FAILED,
            error=error,
        )

    def mark_unknown(self, delivery_id: int, reason: str) -> bool:
        """Record an ambiguous outcome, such as a timeout after request submission."""
        reason = require_non_empty_string(reason, "reason")
        return self._transition(
            delivery_id,
            allowed=(DeliveryStatus.SENDING,),
            target=DeliveryStatus.UNKNOWN,
            error=reason,
        )

    def confirm_not_delivered(self, delivery_id: int, evidence: str) -> bool:
        """Resolve UNKNOWN only after evidence confirms provider non-acceptance."""
        evidence = require_non_empty_string(evidence, "evidence")
        return self._transition(
            delivery_id,
            allowed=(DeliveryStatus.UNKNOWN,),
            target=DeliveryStatus.FAILED,
            error=evidence,
        )

    def recover_interrupted_attempts(
        self,
        *,
        stale_after_seconds: int = 300,
    ) -> int:
        """Move only stale SENDING records to UNKNOWN.

        The grace period prevents one live application instance from treating
        another worker's currently active send as abandoned during startup.
        """
        if (
            isinstance(stale_after_seconds, bool)
            or not isinstance(stale_after_seconds, int)
            or stale_after_seconds < 1
        ):
            raise ValueError("stale_after_seconds must be a positive integer.")

        now = datetime.now(UTC)
        cutoff = (now - timedelta(seconds=stale_after_seconds)).isoformat()
        connection = self._connect()
        try:
            cursor = connection.execute(
                """
                UPDATE outbound_deliveries
                SET status = 'unknown', updated_at = ?,
                    last_error = 'Send attempt became stale before its outcome was recorded.'
                WHERE status = 'sending' AND updated_at <= ?
                """,
                (now.isoformat(), cutoff),
            )
            connection.commit()
            return cursor.rowcount
        finally:
            connection.close()

    def _transition(
        self,
        delivery_id: int,
        *,
        allowed: tuple[DeliveryStatus, ...],
        target: DeliveryStatus,
        error: str | None = None,
    ) -> bool:
        if isinstance(delivery_id, bool) or not isinstance(delivery_id, int) or delivery_id < 1:
            raise ValueError("delivery_id must be a positive integer.")
        now = datetime.now(UTC).isoformat()
        placeholders = ", ".join("?" for _ in allowed)
        connection = self._connect()
        try:
            cursor = connection.execute(
                f"""
                UPDATE outbound_deliveries
                SET status = ?, updated_at = ?, last_error = ?
                WHERE delivery_id = ? AND status IN ({placeholders})
                """,
                (target.value, now, error, delivery_id, *(status.value for status in allowed)),
            )
            connection.commit()
            return cursor.rowcount == 1
        finally:
            connection.close()
