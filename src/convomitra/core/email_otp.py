"""Email OTP challenge storage and delivery for the account gateway.

This module is provider-neutral: it uses SQLite and Python's standard-library
SMTP client, with no paid service SDK or third-party dependency.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import hashlib
import hmac
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="seconds")


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class EmailOtpStore:
    """Store one active OTP challenge per account; persist no raw OTP or token."""

    def __init__(self, database_path: str | Path, *, pepper: str | None = None) -> None:
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self.pepper = pepper or os.environ.get("CONVOMITRA_OTP_PEPPER", "")
        if len(self.pepper) < 32:
            raise RuntimeError("CONVOMITRA_OTP_PEPPER must contain at least 32 characters.")
        with self._connection() as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS email_otp_challenges (
                    account_id TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    challenge_hash TEXT NOT NULL UNIQUE,
                    code_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0
                )"""
            )
            db.execute(
                """CREATE TABLE IF NOT EXISTS email_otp_rate_limits (
                    account_id TEXT PRIMARY KEY,
                    last_issued_at TEXT NOT NULL
                )"""
            )

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.database_path, timeout=10)
        db.execute("PRAGMA busy_timeout = 10000")
        try:
            with db:
                yield db
        finally:
            db.close()

    def issue(
        self,
        account_id: str,
        email: str,
        *,
        lifetime_seconds: int = 300,
        resend_cooldown_seconds: int = 60,
    ) -> dict[str, str]:
        if (
            not account_id
            or not isinstance(email, str)
            or not re.fullmatch(r"[^\\s@]+@[^\\s@]+\\.[^\\s@]+", email.strip())
            or len(email) > 254
        ):
            raise ValueError("An account and valid email address are required.")
        if not 60 <= lifetime_seconds <= 600:
            raise ValueError("OTP lifetime must be between one and ten minutes.")
        if not 30 <= resend_cooldown_seconds <= 600:
            raise ValueError("OTP resend cooldown must be between 30 and 600 seconds.")
        now = _now()
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute(
                "SELECT last_issued_at FROM email_otp_rate_limits WHERE account_id = ?",
                (account_id,),
            ).fetchone()
            if previous:
                created = datetime.fromisoformat(previous[0])
                if (now - created).total_seconds() < resend_cooldown_seconds:
                    raise ValueError("Please wait before requesting another email code.")
            code = f"{secrets.randbelow(1_000_000):06d}"
            challenge = secrets.token_urlsafe(32)
            code_hash = hmac.new(
                self.pepper.encode(), code.encode("ascii"), hashlib.sha256
            ).hexdigest()
            expires = now + timedelta(seconds=lifetime_seconds)
            db.execute(
                """INSERT OR REPLACE INTO email_otp_rate_limits
                   (account_id, last_issued_at) VALUES (?, ?)""",
                (account_id, _iso(now)),
            )
            db.execute(
                """INSERT OR REPLACE INTO email_otp_challenges
                   (account_id, email, challenge_hash, code_hash, created_at, expires_at, attempts)
                   VALUES (?, ?, ?, ?, ?, ?, 0)""",
                (account_id, email.strip().lower(), _hash(challenge), code_hash,
                 _iso(now), _iso(expires)),
            )
        return {"challenge_token": challenge, "code": code, "expires_at": _iso(expires)}

    def verify(self, challenge_token: str, code: str, *, max_attempts: int = 5) -> str | None:
        if not isinstance(challenge_token, str) or not challenge_token:
            return None
        valid_shape = isinstance(code, str) and len(code) == 6 and code.isascii() and code.isdigit()
        candidate = hmac.new(
            self.pepper.encode(),
            (code if valid_shape else secrets.token_hex(16)).encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        with self._connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT account_id, code_hash, expires_at, attempts
                   FROM email_otp_challenges WHERE challenge_hash = ?""",
                (_hash(challenge_token),),
            ).fetchone()
            if not row:
                return None
            account_id, expected, expires_at, attempts = row
            if expires_at <= _iso(_now()) or attempts >= max_attempts:
                db.execute("DELETE FROM email_otp_challenges WHERE account_id = ?", (account_id,))
                return None
            if not hmac.compare_digest(candidate, expected):
                attempts += 1
                if attempts >= max_attempts:
                    db.execute("DELETE FROM email_otp_challenges WHERE account_id = ?", (account_id,))
                else:
                    db.execute(
                        "UPDATE email_otp_challenges SET attempts = ? WHERE account_id = ?",
                        (attempts, account_id),
                    )
                return None
            db.execute("DELETE FROM email_otp_challenges WHERE account_id = ?", (account_id,))
            return account_id

    def cancel(self, challenge_token: str) -> bool:
        if not isinstance(challenge_token, str) or not challenge_token:
            return False
        with self._connection() as db:
            cursor = db.execute(
                "DELETE FROM email_otp_challenges WHERE challenge_hash = ?",
                (_hash(challenge_token),),
            )
        return cursor.rowcount == 1


def send_email_otp(recipient: str, code: str) -> None:
    """Send an OTP using SMTP_SSL or STARTTLS, configured only by environment."""
    host = os.environ.get("CONVOMITRA_SMTP_HOST", "").strip()
    username = os.environ.get("CONVOMITRA_SMTP_USERNAME", "").strip()
    password = os.environ.get("CONVOMITRA_SMTP_PASSWORD", "")
    sender = os.environ.get("CONVOMITRA_SMTP_FROM", "").strip()
    security = os.environ.get("CONVOMITRA_SMTP_SECURITY", "ssl").strip().lower()
    try:
        port = int(os.environ.get("CONVOMITRA_SMTP_PORT", "465"))
    except ValueError as exc:
        raise RuntimeError("Email delivery configuration is invalid.") from exc
    if not all((host, username, password, sender)) or not 1 <= port <= 65535:
        raise RuntimeError("Email delivery is not configured.")
    if security not in {"ssl", "starttls"}:
        raise RuntimeError("Email delivery security must be ssl or starttls.")

    message = EmailMessage()
    message["Subject"] = "Your CONVOMITRA sign-in code"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(
        f"Your CONVOMITRA sign-in code is {code}.\n\n"
        "It expires in 5 minutes and can be used only once. "
        "If you did not request it, ignore this email."
    )
    context = ssl.create_default_context()
    try:
        if security == "ssl":
            with smtplib.SMTP_SSL(host, port, context=context, timeout=15) as client:
                client.login(username, password)
                client.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=15) as client:
                client.ehlo()
                client.starttls(context=context)
                client.ehlo()
                client.login(username, password)
                client.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        raise RuntimeError("Email delivery failed. Check SMTP configuration.") from exc
