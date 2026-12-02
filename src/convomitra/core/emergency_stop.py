"""Persistent global emergency stop control."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from convomitra.core.validation import require_non_empty_string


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
        return require_non_empty_string(reason, "reason")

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
