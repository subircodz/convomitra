"""SQLite persistence for per-contact communication profiles."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from convomitra.core.communication import (
    AutonomyMode,
    CommunicationTone,
    ContactCommunicationProfile,
    LanguagePreference,
    Relationship,
)
from convomitra.core.validation import require_non_empty_string


class ContactProfileStore:
    """Persist relationship and tone settings independently of contact approval.

    A profile does not approve a contact. The existing approved-contact policy
    remains the authority for deciding whether a private message is eligible.
    """

    def __init__(self, database_path: str | Path, *, timeout: float = 10.0) -> None:
        self.database_path = Path(database_path)
        self.timeout = timeout
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = self._connect()
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS contact_communication_profiles (
                    contact_id TEXT PRIMARY KEY,
                    relationship TEXT NOT NULL,
                    tone TEXT NOT NULL,
                    language TEXT NOT NULL,
                    allow_humour INTEGER NOT NULL CHECK (allow_humour IN (0, 1)),
                    allow_teasing INTEGER NOT NULL CHECK (allow_teasing IN (0, 1)),
                    allow_reactions INTEGER NOT NULL CHECK (allow_reactions IN (0, 1)),
                    autonomy TEXT NOT NULL,
                    special_instructions TEXT NOT NULL DEFAULT ''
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
    def _validate_contact_id(contact_id: str) -> str:
        return require_non_empty_string(contact_id, "contact_id")

    def save(self, profile: ContactCommunicationProfile) -> None:
        """Insert or replace one contact's communication profile."""
        if not isinstance(profile, ContactCommunicationProfile):
            raise ValueError("profile must be a ContactCommunicationProfile.")
        connection = self._connect()
        try:
            connection.execute(
                """
                INSERT INTO contact_communication_profiles (
                    contact_id, relationship, tone, language, allow_humour,
                    allow_teasing, allow_reactions, autonomy, special_instructions
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(contact_id) DO UPDATE SET
                    relationship = excluded.relationship,
                    tone = excluded.tone,
                    language = excluded.language,
                    allow_humour = excluded.allow_humour,
                    allow_teasing = excluded.allow_teasing,
                    allow_reactions = excluded.allow_reactions,
                    autonomy = excluded.autonomy,
                    special_instructions = excluded.special_instructions
                """,
                (
                    profile.contact_id,
                    profile.relationship.value,
                    profile.tone.value,
                    profile.language.value,
                    int(profile.allow_humour),
                    int(profile.allow_teasing),
                    int(profile.allow_reactions),
                    profile.autonomy.value,
                    profile.special_instructions,
                ),
            )
            connection.commit()
        finally:
            connection.close()

    @staticmethod
    def _from_row(row: sqlite3.Row) -> ContactCommunicationProfile:
        return ContactCommunicationProfile(
            contact_id=str(row["contact_id"]),
            relationship=Relationship(row["relationship"]),
            tone=CommunicationTone(row["tone"]),
            language=LanguagePreference(row["language"]),
            allow_humour=bool(row["allow_humour"]),
            allow_teasing=bool(row["allow_teasing"]),
            allow_reactions=bool(row["allow_reactions"]),
            autonomy=AutonomyMode(row["autonomy"]),
            special_instructions=str(row["special_instructions"]),
        )

    def get(self, contact_id: str) -> ContactCommunicationProfile | None:
        """Return a saved profile, or None when the owner has not configured one."""
        contact_id = self._validate_contact_id(contact_id)
        connection = self._connect()
        try:
            row = connection.execute(
                "SELECT * FROM contact_communication_profiles WHERE contact_id = ?",
                (contact_id,),
            ).fetchone()
            return None if row is None else self._from_row(row)
        finally:
            connection.close()

    def get_or_default(self, contact_id: str) -> ContactCommunicationProfile:
        """Return a conservative profile when no relationship has been configured."""
        contact_id = self._validate_contact_id(contact_id)
        return self.get(contact_id) or ContactCommunicationProfile(contact_id=contact_id)

    def list_profiles(self) -> tuple[ContactCommunicationProfile, ...]:
        """Return all saved profiles in stable contact-ID order."""
        connection = self._connect()
        try:
            rows = connection.execute(
                "SELECT * FROM contact_communication_profiles ORDER BY contact_id"
            ).fetchall()
            return tuple(self._from_row(row) for row in rows)
        finally:
            connection.close()

    def delete(self, contact_id: str) -> bool:
        """Delete a profile without changing the contact's approval status."""
        contact_id = self._validate_contact_id(contact_id)
        connection = self._connect()
        try:
            cursor = connection.execute(
                "DELETE FROM contact_communication_profiles WHERE contact_id = ?",
                (contact_id,),
            )
            connection.commit()
            return cursor.rowcount == 1
        finally:
            connection.close()
