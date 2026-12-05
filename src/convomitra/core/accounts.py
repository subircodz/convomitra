"""Invite-only account, invitation, and session storage.

This module is the persistence/security foundation. HTTP routes and per-user
runtime orchestration are intentionally separate concerns.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

_PASSWORD_ITERATIONS = 600_000
_USERNAME = re.compile(r"^[a-zA-Z0-9_.-]{3,32}$")
_TOKEN_BYTES = 32


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="seconds")


def _token_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _password_hash(password: str, salt: bytes | None = None) -> tuple[str, str]:
    salt_value = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt_value, _PASSWORD_ITERATIONS
    )
    return salt_value.hex(), digest.hex()


class AccountStore:
    """Persist owner/admin, invited accounts, one-time invitations and sessions.

    The store never persists raw invitation, session, CSRF, or password values.
    Callers must still enforce authentication, CSRF, rate limits and per-account
    runtime isolation at the HTTP and process boundaries.
    """

    def __init__(
        self,
        database_path: str | Path,
        *,
        max_accounts: int = 4,
        session_lifetime_seconds: int = 12 * 60 * 60,
    ) -> None:
        if max_accounts < 2:
            raise ValueError("max_accounts must allow an owner and at least one invite.")
        if session_lifetime_seconds < 300:
            raise ValueError("session lifetime must be at least five minutes.")
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.max_accounts = max_accounts
        self.session_lifetime_seconds = session_lifetime_seconds
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS accounts (
                    id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    password_salt TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('admin', 'member')),
                    status TEXT NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active', 'disabled')),
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS invitations (
                    token_hash TEXT PRIMARY KEY,
                    created_by TEXT NOT NULL REFERENCES accounts(id),
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    used_at TEXT
                );
                CREATE TABLE IF NOT EXISTS account_sessions (
                    token_hash TEXT PRIMARY KEY,
                    account_id TEXT NOT NULL REFERENCES accounts(id),
                    csrf_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sessions_account
                    ON account_sessions(account_id);
                CREATE INDEX IF NOT EXISTS idx_invitations_expiry
                    ON invitations(expires_at, used_at);
                """
            )

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _validate_username(username: str) -> str:
        value = username.strip() if isinstance(username, str) else ""
        if not _USERNAME.fullmatch(value):
            raise ValueError(
                "Username must be 3-32 characters using letters, numbers, dot, "
                "underscore or hyphen."
            )
        return value

    @staticmethod
    def _validate_password(password: str) -> None:
        if not isinstance(password, str) or len(password) < 12:
            raise ValueError("Password must contain at least 12 characters.")
        if len(password) > 256:
            raise ValueError("Password is too long.")

    def bootstrap_admin(self, username: str, password: str) -> dict[str, str]:
        """Create the first and only bootstrap administrator."""
        username = self._validate_username(username)
        self._validate_password(password)
        salt, digest = _password_hash(password)
        account_id = secrets.token_urlsafe(18)
        now = _iso(_now())
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT 1 FROM accounts LIMIT 1").fetchone():
                raise ValueError("Initial administrator has already been created.")
            connection.execute(
                """INSERT INTO accounts
                   (id, username, password_salt, password_hash, role, created_at)
                   VALUES (?, ?, ?, ?, 'admin', ?)""",
                (account_id, username, salt, digest, now),
            )
        return {"id": account_id, "username": username, "role": "admin"}

    def create_invitation(
        self, admin_account_id: str, *, expires_in_seconds: int = 24 * 60 * 60
    ) -> dict[str, str]:
        """Create a one-use invitation. The raw token is returned exactly once."""
        if not 60 <= expires_in_seconds <= 7 * 24 * 60 * 60:
            raise ValueError("Invitation expiry must be between one minute and seven days.")
        raw_token = secrets.token_urlsafe(_TOKEN_BYTES)
        now = _now()
        expires = now + timedelta(seconds=expires_in_seconds)
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            admin = connection.execute(
                "SELECT role, status FROM accounts WHERE id = ?", (admin_account_id,)
            ).fetchone()
            if not admin or admin["role"] != "admin" or admin["status"] != "active":
                raise PermissionError("An active administrator is required.")
            account_count = connection.execute(
                "SELECT COUNT(*) AS total FROM accounts"
            ).fetchone()["total"]
            pending_count = connection.execute(
                """SELECT COUNT(*) AS total FROM invitations
                   WHERE used_at IS NULL AND expires_at > ?""",
                (_iso(now),),
            ).fetchone()["total"]
            if account_count + pending_count >= self.max_accounts:
                raise ValueError("The configured account and invitation limit is reached.")
            connection.execute(
                """INSERT INTO invitations
                   (token_hash, created_by, created_at, expires_at)
                   VALUES (?, ?, ?, ?)""",
                (_token_hash(raw_token), admin_account_id, _iso(now), _iso(expires)),
            )
        return {"token": raw_token, "expires_at": _iso(expires)}

    def revoke_invitation(self, admin_account_id: str, invitation_token: str) -> bool:
        """Revoke an unused invitation before it is redeemed."""
        if not isinstance(invitation_token, str) or not invitation_token:
            return False
        with self._connection() as connection:
            admin = connection.execute(
                "SELECT role, status FROM accounts WHERE id = ?", (admin_account_id,)
            ).fetchone()
            if not admin or admin["role"] != "admin" or admin["status"] != "active":
                raise PermissionError("An active administrator is required.")
            cursor = connection.execute(
                "DELETE FROM invitations WHERE token_hash = ? AND used_at IS NULL",
                (_token_hash(invitation_token),),
            )
        return cursor.rowcount == 1

    def register(self, invitation_token: str, username: str, password: str) -> dict[str, str]:
        """Redeem a valid invitation once and create a member account."""
        username = self._validate_username(username)
        self._validate_password(password)
        if not isinstance(invitation_token, str) or not invitation_token:
            raise ValueError("A valid invitation is required.")
        salt, digest = _password_hash(password)
        account_id = secrets.token_urlsafe(18)
        now = _iso(_now())
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            invitation = connection.execute(
                """SELECT token_hash FROM invitations
                   WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?""",
                (_token_hash(invitation_token), now),
            ).fetchone()
            if not invitation:
                raise ValueError("Invitation is invalid, expired or already used.")
            account_count = connection.execute(
                "SELECT COUNT(*) AS total FROM accounts"
            ).fetchone()["total"]
            if account_count >= self.max_accounts:
                raise ValueError("The configured account limit is reached.")
            connection.execute(
                """INSERT INTO accounts
                   (id, username, password_salt, password_hash, role, created_at)
                   VALUES (?, ?, ?, ?, 'member', ?)""",
                (account_id, username, salt, digest, now),
            )
            connection.execute(
                "UPDATE invitations SET used_at = ? WHERE token_hash = ?",
                (now, invitation["token_hash"]),
            )
        return {"id": account_id, "username": username, "role": "member"}

    def authenticate_password(self, username: str, password: str) -> dict[str, str] | None:
        """Verify credentials without revealing whether the username exists."""
        name = username.strip() if isinstance(username, str) else ""
        supplied = password if isinstance(password, str) else ""
        with self._connection() as connection:
            row = connection.execute(
                """SELECT id, username, password_salt, password_hash, role, status
                   FROM accounts WHERE username = ? COLLATE NOCASE""",
                (name,),
            ).fetchone()
        if len(supplied) > 256:
            _password_hash("invalid-password")
            return None
        if not row or row["status"] != "active":
            _password_hash(supplied or "invalid-password")
            return None
        _, candidate = _password_hash(supplied, bytes.fromhex(row["password_salt"]))
        if not hmac.compare_digest(candidate, row["password_hash"]):
            return None
        return {"id": row["id"], "username": row["username"], "role": row["role"]}

    def create_session(self, account_id: str) -> dict[str, str]:
        """Create opaque session and CSRF tokens; only their hashes are persisted."""
        session_token = secrets.token_urlsafe(_TOKEN_BYTES)
        csrf_token = secrets.token_urlsafe(_TOKEN_BYTES)
        now = _now()
        expires = now + timedelta(seconds=self.session_lifetime_seconds)
        with self._connection() as connection:
            account = connection.execute(
                "SELECT status FROM accounts WHERE id = ?", (account_id,)
            ).fetchone()
            if not account or account["status"] != "active":
                raise PermissionError("An active account is required.")
            connection.execute(
                """INSERT INTO account_sessions
                   (token_hash, account_id, csrf_hash, created_at, expires_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    _token_hash(session_token), account_id, _token_hash(csrf_token),
                    _iso(now), _iso(expires),
                ),
            )
        return {
            "session_token": session_token,
            "csrf_token": csrf_token,
            "expires_at": _iso(expires),
        }

    def authenticate_session(self, session_token: str) -> dict[str, str] | None:
        if not isinstance(session_token, str) or not session_token:
            return None
        now = _iso(_now())
        with self._connection() as connection:
            row = connection.execute(
                """SELECT a.id, a.username, a.role
                   FROM account_sessions s
                   JOIN accounts a ON a.id = s.account_id
                   WHERE s.token_hash = ? AND s.expires_at > ? AND a.status = 'active'""",
                (_token_hash(session_token), now),
            ).fetchone()
        return dict(row) if row else None

    def verify_csrf(self, session_token: str, csrf_token: str) -> bool:
        if not session_token or not csrf_token:
            return False
        with self._connection() as connection:
            row = connection.execute(
                """SELECT csrf_hash FROM account_sessions
                   WHERE token_hash = ? AND expires_at > ?""",
                (_token_hash(session_token), _iso(_now())),
            ).fetchone()
        return bool(row and hmac.compare_digest(row["csrf_hash"], _token_hash(csrf_token)))

    def revoke_session(self, session_token: str) -> bool:
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM account_sessions WHERE token_hash = ?",
                (_token_hash(session_token),),
            )
        return cursor.rowcount == 1

    def disable_account(self, admin_account_id: str, account_id: str) -> bool:
        """Disable a member and revoke all its sessions; admins cannot self-disable here."""
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            admin = connection.execute(
                "SELECT role, status FROM accounts WHERE id = ?", (admin_account_id,)
            ).fetchone()
            if not admin or admin["role"] != "admin" or admin["status"] != "active":
                raise PermissionError("An active administrator is required.")
            target = connection.execute(
                "SELECT role, status FROM accounts WHERE id = ?", (account_id,)
            ).fetchone()
            if not target or target["role"] == "admin":
                return False
            connection.execute(
                "UPDATE accounts SET status = 'disabled' WHERE id = ?", (account_id,)
            )
            connection.execute(
                "DELETE FROM account_sessions WHERE account_id = ?", (account_id,)
            )
        return target["status"] != "disabled"

    def list_accounts(self, admin_account_id: str) -> list[dict[str, Any]]:
        with self._connection() as connection:
            admin = connection.execute(
                "SELECT role, status FROM accounts WHERE id = ?", (admin_account_id,)
            ).fetchone()
            if not admin or admin["role"] != "admin" or admin["status"] != "active":
                raise PermissionError("An active administrator is required.")
            rows = connection.execute(
                """SELECT id, username, role, status, created_at
                   FROM accounts ORDER BY created_at, username"""
            ).fetchall()
        return [dict(row) for row in rows]


    def list_accounts_for_bootstrap(self) -> list[dict[str, Any]]:
        """Return minimal account records for trusted local bootstrap orchestration."""
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT id, username, role, status, created_at FROM accounts ORDER BY created_at"
            ).fetchall()
        return [dict(row) for row in rows]
