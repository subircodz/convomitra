"""SQLite-backed, bounded private conversation history."""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from convomitra.core.communication import ConversationMessage
from convomitra.core.validation import require_non_empty_string


class ConversationHistoryStore:
    """Store actual messages, isolated by provider and contact."""

    def __init__(self, database_path: str | Path, *, timeout: float = 10.0) -> None:
        self.database_path = Path(database_path)
        self.timeout = timeout
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS conversation_messages (
                    provider TEXT NOT NULL,
                    message_id TEXT NOT NULL,
                    contact_id TEXT NOT NULL,
                    sender_id TEXT NOT NULL,
                    text TEXT NOT NULL,
                    sent_at TEXT NOT NULL,
                    is_from_owner INTEGER NOT NULL CHECK (is_from_owner IN (0, 1)),
                    PRIMARY KEY (provider, message_id)
                )
                """
            )
            connection.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_conversation_history
                ON conversation_messages(provider, contact_id, sent_at)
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

    def add_message(
        self, *, provider: str, contact_id: str, message: ConversationMessage
    ) -> bool:
        """Append one real message; return False for a duplicate provider event."""
        require_non_empty_string(provider, "provider")
        require_non_empty_string(contact_id, "contact_id")
        if not isinstance(message, ConversationMessage):
            raise ValueError("message must be a ConversationMessage.")
        if not message.is_from_owner and message.sender_id != contact_id:
            raise ValueError("inbound sender_id must match contact_id.")
        connection = self._connect()
        try:
            cursor = connection.execute(
                """
                INSERT OR IGNORE INTO conversation_messages (
                    provider, message_id, contact_id, sender_id, text, sent_at,
                    is_from_owner
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    provider, message.message_id, contact_id, message.sender_id,
                    message.text, message.sent_at.isoformat(), int(message.is_from_owner),
                ),
            )
            connection.commit()
            return cursor.rowcount == 1
        finally:
            connection.close()

    def get_recent_owner_messages(
        self, *, provider: str, contact_id: str, limit: int | None = 20,
        at_or_before: datetime | None = None,
    ) -> tuple[ConversationMessage, ...]:
        """Read owner-authored messages, optionally bounded by an inbound event time."""
        require_non_empty_string(provider, "provider")
        require_non_empty_string(contact_id, "contact_id")
        if limit is not None and (
            isinstance(limit, bool) or not isinstance(limit, int) or limit < 1
        ):
            raise ValueError("limit must be a positive integer or None.")
        connection = self._connect()
        try:
            query = """
                SELECT message_id, sender_id, text, sent_at, is_from_owner
                FROM conversation_messages
                WHERE provider = ? AND contact_id = ? AND is_from_owner = 1
            """
            params: tuple[object, ...] = (provider, contact_id)
            if at_or_before is not None:
                query += " AND sent_at <= ?"
                params += (at_or_before.isoformat(),)
            query += " ORDER BY sent_at DESC, rowid DESC"
            if limit is not None:
                query += " LIMIT ?"
                params += (limit,)
            rows = connection.execute(query, params).fetchall()
            return tuple(
                ConversationMessage(
                    message_id=str(row["message_id"]),
                    sender_id=str(row["sender_id"]),
                    text=str(row["text"]),
                    sent_at=datetime.fromisoformat(str(row["sent_at"])),
                    is_from_owner=bool(row["is_from_owner"]),
                )
                for row in reversed(rows)
            )
        finally:
            connection.close()

    def get_recent(
        self, *, provider: str, contact_id: str, limit: int = 20
    ) -> tuple[ConversationMessage, ...]:
        """Read the latest messages and return them in chronological order."""
        require_non_empty_string(provider, "provider")
        require_non_empty_string(contact_id, "contact_id")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer.")
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT message_id, sender_id, text, sent_at, is_from_owner
                FROM conversation_messages
                WHERE provider = ? AND contact_id = ?
                ORDER BY sent_at DESC, rowid DESC
                LIMIT ?
                """,
                (provider, contact_id, limit),
            ).fetchall()
            return tuple(
                ConversationMessage(
                    message_id=str(row["message_id"]),
                    sender_id=str(row["sender_id"]),
                    text=str(row["text"]),
                    sent_at=datetime.fromisoformat(str(row["sent_at"])),
                    is_from_owner=bool(row["is_from_owner"]),
                )
                for row in reversed(rows)
            )
        finally:
            connection.close()

    def get_recent_at_or_before(
        self, *, provider: str, contact_id: str, at_or_before: datetime,
        limit: int = 20,
    ) -> tuple[ConversationMessage, ...]:
        """Read context no later than the triggering inbound event."""
        require_non_empty_string(provider, "provider")
        require_non_empty_string(contact_id, "contact_id")
        if not isinstance(at_or_before, datetime):
            raise ValueError("at_or_before must be a datetime.")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer.")
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT message_id, sender_id, text, sent_at, is_from_owner
                FROM conversation_messages
                WHERE provider = ? AND contact_id = ? AND sent_at <= ?
                ORDER BY sent_at DESC, rowid DESC
                LIMIT ?
                """,
                (provider, contact_id, at_or_before.isoformat(), limit),
            ).fetchall()
            return tuple(
                ConversationMessage(
                    message_id=str(row["message_id"]),
                    sender_id=str(row["sender_id"]),
                    text=str(row["text"]),
                    sent_at=datetime.fromisoformat(str(row["sent_at"])),
                    is_from_owner=bool(row["is_from_owner"]),
                )
                for row in reversed(rows)
            )
        finally:
            connection.close()
