"""Persistent approved-contact allowlist storage."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from convomitra.core.validation import require_non_empty_string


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
        return require_non_empty_string(sender_id, "sender_id")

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
