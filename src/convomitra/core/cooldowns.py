"""Persistent atomic cooldown reservations."""

from __future__ import annotations

import math
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from convomitra.core.validation import require_non_empty_string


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
            scope = require_non_empty_string(scope, "scope")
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
