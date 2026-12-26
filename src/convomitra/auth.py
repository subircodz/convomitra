"""Authentication primitives for the CONVOMITRA dashboard.

Uses SQLite-backed users and opaque sessions, scrypt password hashes, email
verification links sent through configured SMTP, and Google's tokeninfo endpoint
to validate OpenID Connect ID tokens. No provider secrets are stored in source.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import smtplib
import sqlite3
import ssl
import time
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

SESSION_SECONDS = 60 * 60 * 24 * 7
VERIFY_SECONDS = 60 * 60
PASSWORD_RESET_SECONDS = 20 * 60
PASSWORD_RESET_MESSAGE = (
    "If an account exists for that email address, a password reset link will be sent. "
    "Check your inbox."
)
GOOGLE_AUTHORIZE = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN = "https://oauth2.googleapis.com/token"
GOOGLE_TOKENINFO = "https://oauth2.googleapis.com/tokeninfo"


class AuthError(ValueError):
    """Expected authentication or account validation failure."""


def _now() -> int:
    return int(time.time())


def _email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or value.count("@") != 1:
        raise AuthError("Enter a valid email address.")
    local, domain = value.rsplit("@", 1)
    if not local or not domain or "." not in domain or any(c.isspace() for c in value):
        raise AuthError("Enter a valid email address.")
    return value


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AuthStore:
    """Persistent user, verification-token and session storage."""

    def __init__(self, database: Path):
        self.database = Path(database)
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def _init_db(self) -> None:
        with self._connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS auth_users (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    password_hash TEXT,
                    google_sub TEXT UNIQUE,
                    email_verified INTEGER NOT NULL DEFAULT 0,
                    role TEXT NOT NULL DEFAULT 'user',
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS auth_sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES auth_users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS auth_verifications (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES auth_users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_auth_sessions_expiry
                    ON auth_sessions(expires_at);
                CREATE INDEX IF NOT EXISTS idx_auth_verifications_expiry
                    ON auth_verifications(expires_at);
                CREATE TABLE IF NOT EXISTS auth_password_resets (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES auth_users(id) ON DELETE CASCADE,
                    expires_at INTEGER NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_auth_password_resets_expiry
                    ON auth_password_resets(expires_at);
                CREATE TABLE IF NOT EXISTS auth_password_reset_attempts (
                    email_hash TEXT NOT NULL,
                    attempted_at INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_auth_password_reset_attempts_email_time
                    ON auth_password_reset_attempts(email_hash, attempted_at);
                CREATE TABLE IF NOT EXISTS auth_login_attempts (
                    email_hash TEXT NOT NULL,
                    attempted_at INTEGER NOT NULL,
                    succeeded INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_auth_attempts_email_time
                    ON auth_login_attempts(email_hash, attempted_at);
            """)
            db.execute("PRAGMA foreign_keys=ON")

    @staticmethod
    def _password_hash(password: str, salt: bytes | None = None) -> str:
        if len(password) < 12 or len(password) > 256:
            raise AuthError("Password must be between 12 and 256 characters.")
        salt = salt or secrets.token_bytes(16)
        digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
        return "scrypt$" + salt.hex() + "$" + digest.hex()

    @staticmethod
    def _password_matches(password: str, encoded: str) -> bool:
        try:
            algorithm, salt_hex, expected = encoded.split("$", 2)
            if algorithm != "scrypt":
                return False
            actual = hashlib.scrypt(
                password.encode("utf-8"), salt=bytes.fromhex(salt_hex),
                n=2**14, r=8, p=1,
            ).hex()
            return hmac.compare_digest(actual, expected)
        except (ValueError, TypeError):
            return False

    @staticmethod
    def _role_for(email: str) -> str:
        admin = os.environ.get("CONVOMITRA_ADMIN_EMAIL", "").strip().lower()
        return "admin" if admin and hmac.compare_digest(email, admin) else "user"

    def create_email_account(self, name: str, email: str, password: str) -> str:
        name = name.strip()
        if not name or len(name) > 100:
            raise AuthError("Enter your name (maximum 100 characters).")
        email = _email(email)
        password_hash = self._password_hash(password)
        if not os.environ.get("CONVOMITRA_SMTP_HOST", "").strip() or not os.environ.get("CONVOMITRA_SMTP_FROM", "").strip():
            raise AuthError("Email signup is not configured yet. Configure SMTP before enabling registration.")
        if not os.environ.get("CONVOMITRA_PUBLIC_BASE_URL", "").startswith("https://"):
            raise AuthError("CONVOMITRA_PUBLIC_BASE_URL must be an HTTPS URL.")
        user_id = secrets.token_urlsafe(18)
        token = secrets.token_urlsafe(32)
        now = _now()
        with self._connect() as db:
            try:
                db.execute(
                    """INSERT INTO auth_users
                       (id,name,email,password_hash,role,created_at)
                       VALUES (?,?,?,?,?,?)""",
                    (user_id, name, email, password_hash, self._role_for(email), now),
                )
                db.execute(
                    "INSERT INTO auth_verifications(token_hash,user_id,expires_at) VALUES (?,?,?)",
                    (_hash_token(token), user_id, now + VERIFY_SECONDS),
                )
            except sqlite3.IntegrityError as exc:
                raise AuthError("An account with this email already exists. Sign in instead.") from exc
        try:
            self._send_verification(email, name, token)
        except Exception as exc:
            with self._connect() as db:
                db.execute("DELETE FROM auth_verifications WHERE user_id=?", (user_id,))
                db.execute("DELETE FROM auth_users WHERE id=?", (user_id,))
            raise AuthError("Verification email could not be sent. Check the mail configuration and try again.") from exc
        return "Check your email for the verification link."

    def _send_verification(self, email: str, name: str, token: str) -> None:
        host = os.environ.get("CONVOMITRA_SMTP_HOST", "").strip()
        sender = os.environ.get("CONVOMITRA_SMTP_FROM", "").strip()
        if not host or not sender:
            raise AuthError(
                "Email signup is not configured yet. Set CONVOMITRA_SMTP_HOST and "
                "CONVOMITRA_SMTP_FROM before enabling registration."
            )
        port = int(os.environ.get("CONVOMITRA_SMTP_PORT", "587"))
        username = os.environ.get("CONVOMITRA_SMTP_USER", "")
        password = os.environ.get("CONVOMITRA_SMTP_PASSWORD", "")
        scheme = os.environ.get("CONVOMITRA_PUBLIC_BASE_URL", "").rstrip("/")
        if not scheme.startswith("https://"):
            raise AuthError("CONVOMITRA_PUBLIC_BASE_URL must be an HTTPS URL.")
        link = scheme + "/auth/verify?" + urlencode({"token": token})
        message = EmailMessage()
        message["Subject"] = "Verify your CONVOMITRA account"
        message["From"] = sender
        message["To"] = email
        message.set_content(
            f"Hello {name},\n\nVerify your CONVOMITRA account using this link "
            f"(valid for one hour):\n{link}\n\nIf you did not create this account, "
            "you can ignore this email."
        )
        context = ssl.create_default_context()
        with smtplib.SMTP(host, port, timeout=15) as smtp:
            smtp.starttls(context=context)
            if username:
                smtp.login(username, password)
            smtp.send_message(message)

    def request_password_reset(self, email: str) -> str:
        """Send a one-time password reset link without revealing account existence."""
        email = _email(email)
        now = _now()
        email_key = _hash_token(email)
        token = ""
        user = None
        with self._connect() as db:
            db.execute(
                "DELETE FROM auth_password_reset_attempts WHERE attempted_at<?",
                (now - 86400,),
            )
            attempts = db.execute(
                """SELECT COUNT(*) AS count FROM auth_password_reset_attempts
                   WHERE email_hash=? AND attempted_at>?""",
                (email_key, now - 3600),
            ).fetchone()["count"]
            if attempts >= 3:
                return PASSWORD_RESET_MESSAGE
            db.execute(
                "INSERT INTO auth_password_reset_attempts(email_hash,attempted_at) VALUES (?,?)",
                (email_key, now),
            )
            user = db.execute(
                """SELECT id,name,email FROM auth_users
                   WHERE email=? AND email_verified=1""",
                (email,),
            ).fetchone()
            if user is None:
                return PASSWORD_RESET_MESSAGE
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM auth_password_resets WHERE user_id=?", (user["id"],))
            db.execute(
                """INSERT INTO auth_password_resets(token_hash,user_id,expires_at,created_at)
                   VALUES (?,?,?,?)""",
                (_hash_token(token), user["id"], now + PASSWORD_RESET_SECONDS, now),
            )
        try:
            self._send_password_reset(user["email"], user["name"], token)
        except Exception:
            with self._connect() as db:
                db.execute("DELETE FROM auth_password_resets WHERE token_hash=?", (_hash_token(token),))
            print("dashboard: password reset email delivery failed.", flush=True)
        return PASSWORD_RESET_MESSAGE

    def _send_password_reset(self, email: str, name: str, token: str) -> None:
        """Deliver a short-lived reset link using the configured SMTP account."""
        host = os.environ.get("CONVOMITRA_SMTP_HOST", "").strip()
        sender = os.environ.get("CONVOMITRA_SMTP_FROM", "").strip()
        username = (
            os.environ.get("CONVOMITRA_SMTP_USER", "").strip()
            or os.environ.get("CONVOMITRA_SMTP_USERNAME", "").strip()
        )
        password = os.environ.get("CONVOMITRA_SMTP_PASSWORD", "")
        security = os.environ.get("CONVOMITRA_SMTP_SECURITY", "starttls").strip().lower()
        try:
            port = int(os.environ.get("CONVOMITRA_SMTP_PORT", "465" if security == "ssl" else "587"))
        except ValueError as exc:
            raise AuthError("Email delivery configuration is invalid.") from exc
        if not all((host, sender, username, password)) or not 1 <= port <= 65535:
            raise AuthError("Password reset email is not configured.")
        if security not in {"ssl", "starttls"}:
            raise AuthError("Email delivery security must be ssl or starttls.")
        base_url = os.environ.get(
            "CONVOMITRA_DASHBOARD_RESET_BASE_URL", "http://localhost:8780"
        ).rstrip("/")
        parsed = urlsplit(base_url)
        if not (
            parsed.scheme == "https" and parsed.netloc
            or parsed.scheme == "http" and parsed.hostname == "localhost"
        ):
            raise AuthError(
                "Set CONVOMITRA_DASHBOARD_RESET_BASE_URL to an HTTPS URL or localhost URL."
            )
        link = base_url + "/reset-password?" + urlencode({"token": token})
        message = EmailMessage()
        message["Subject"] = "Reset your CONVOMITRA password"
        message["From"] = sender
        message["To"] = email
        message.set_content(
            f"Hello {name},\n\nUse this one-time link to reset your CONVOMITRA password. "
            f"It expires in 20 minutes:\n{link}\n\n"
            "If you did not request this change, ignore this email. "
            "Your current password will remain unchanged."
        )
        context = ssl.create_default_context()
        if security == "ssl":
            with smtplib.SMTP_SSL(host, port, context=context, timeout=15) as smtp:
                smtp.login(username, password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=15) as smtp:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
                smtp.login(username, password)
                smtp.send_message(message)

    def reset_password(self, token: str, password: str) -> None:
        """Consume a valid reset token, update the password, and revoke all sessions."""
        if not isinstance(token, str) or not token or len(token) > 256:
            raise AuthError("This password reset link is invalid or expired.")
        password_hash = self._password_hash(password)
        now = _now()
        with self._connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                """SELECT user_id FROM auth_password_resets
                   WHERE token_hash=? AND expires_at>?""",
                (_hash_token(token), now),
            ).fetchone()
            if row is None:
                raise AuthError("This password reset link is invalid or expired.")
            user_id = row["user_id"]
            db.execute(
                "UPDATE auth_users SET password_hash=? WHERE id=?",
                (password_hash, user_id),
            )
            db.execute("DELETE FROM auth_password_resets WHERE user_id=?", (user_id,))
            db.execute("DELETE FROM auth_sessions WHERE user_id=?", (user_id,))

    def verify_email(self, token: str) -> None:
        now = _now()
        with self._connect() as db:
            row = db.execute(
                """SELECT user_id FROM auth_verifications
                   WHERE token_hash=? AND expires_at>?""",
                (_hash_token(token), now),
            ).fetchone()
            if row is None:
                raise AuthError("This verification link is invalid or expired.")
            db.execute("UPDATE auth_users SET email_verified=1 WHERE id=?", (row["user_id"],))
            db.execute("DELETE FROM auth_verifications WHERE user_id=?", (row["user_id"],))

    def authenticate_password(self, email: str, password: str) -> dict:
        email = _email(email)
        email_key = _hash_token(email)
        now = _now()
        with self._connect() as db:
            db.execute("DELETE FROM auth_login_attempts WHERE attempted_at<?", (now - 86400,))
            attempts = db.execute(
                "SELECT COUNT(*) AS count FROM auth_login_attempts WHERE email_hash=? AND attempted_at>?",
                (email_key, now - 900),
            ).fetchone()["count"]
            if attempts >= 10:
                raise AuthError("Too many sign-in attempts. Wait 15 minutes and try again.")
            row = db.execute("SELECT * FROM auth_users WHERE email=?", (email,)).fetchone()
        if row is None or not row["password_hash"] or not self._password_matches(
            password, row["password_hash"]
        ):
            with self._connect() as db:
                db.execute(
                    "INSERT INTO auth_login_attempts(email_hash,attempted_at,succeeded) VALUES (?,?,0)",
                    (email_key, now),
                )
            raise AuthError("Email or password is incorrect.")
        with self._connect() as db:
            db.execute("DELETE FROM auth_login_attempts WHERE email_hash=?", (email_key,))
        if not row["email_verified"]:
            raise AuthError("Verify your email before signing in.")
        return self._public_user(row)

    def authenticate_google(self, id_token: str, expected_nonce: str) -> dict:
        if not id_token or len(id_token) > 12_000:
            raise AuthError("Google sign-in could not be verified.")
        request = Request(
            GOOGLE_TOKENINFO + "?" + urlencode({"id_token": id_token}),
            headers={"Accept": "application/json"},
        )
        try:
            with urlopen(request, timeout=10) as response:
                claims = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise AuthError("Google sign-in verification failed. Please try again.") from exc
        client_id = os.environ.get("CONVOMITRA_GOOGLE_CLIENT_ID", "").strip()
        if (
            not client_id
            or claims.get("aud") != client_id
            or claims.get("iss") not in {"accounts.google.com", "https://accounts.google.com"}
            or claims.get("email_verified") not in {"true", True}
            or int(claims.get("exp", "0")) <= _now()
            or not claims.get("sub")
            or not expected_nonce
            or not hmac.compare_digest(str(claims.get("nonce", "")), expected_nonce)
        ):
            raise AuthError("Google account verification failed.")
        email = _email(str(claims.get("email", "")))
        name = str(claims.get("name") or email.split("@", 1)[0])[:100]
        google_sub = str(claims["sub"])
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM auth_users WHERE google_sub=?", (google_sub,)
            ).fetchone()
            if row is None:
                existing = db.execute(
                    "SELECT * FROM auth_users WHERE email=?", (email,)
                ).fetchone()
                if existing is not None:
                    if existing["google_sub"] and existing["google_sub"] != google_sub:
                        raise AuthError("This email is already linked to another Google account.")
                    db.execute(
                        "UPDATE auth_users SET google_sub=?,email_verified=1 WHERE id=?",
                        (google_sub, existing["id"]),
                    )
                    row = db.execute(
                        "SELECT * FROM auth_users WHERE id=?", (existing["id"],)
                    ).fetchone()
                else:
                    user_id = secrets.token_urlsafe(18)
                    db.execute(
                        """INSERT INTO auth_users
                           (id,name,email,google_sub,email_verified,role,created_at)
                           VALUES (?,?,?,?,1,?,?)""",
                        (user_id, name, email, google_sub, self._role_for(email), _now()),
                    )
                    row = db.execute(
                        "SELECT * FROM auth_users WHERE id=?", (user_id,)
                    ).fetchone()
        return self._public_user(row)

    @staticmethod
    def _public_user(row: sqlite3.Row) -> dict:
        return {
            "id": row["id"], "name": row["name"], "email": row["email"],
            "role": (
                "admin"
                if os.environ.get("CONVOMITRA_ADMIN_EMAIL", "").strip().lower()
                == str(row["email"]).lower()
                and os.environ.get("CONVOMITRA_ADMIN_EMAIL", "").strip()
                else "user"
            ),
            "email_verified": bool(row["email_verified"]),
        }

    def create_session(self, user: dict) -> str:
        token = secrets.token_urlsafe(32)
        now = _now()
        with self._connect() as db:
            db.execute("DELETE FROM auth_sessions WHERE expires_at<=?", (now,))
            db.execute(
                "INSERT INTO auth_sessions(token_hash,user_id,expires_at,created_at) VALUES (?,?,?,?)",
                (_hash_token(token), user["id"], now + SESSION_SECONDS, now),
            )
        return token

    def get_session_user(self, token: str) -> dict | None:
        if not token or len(token) > 256:
            return None
        with self._connect() as db:
            row = db.execute(
                """SELECT u.* FROM auth_sessions s JOIN auth_users u ON u.id=s.user_id
                   WHERE s.token_hash=? AND s.expires_at>? AND u.email_verified=1""",
                (_hash_token(token), _now()),
            ).fetchone()
        return self._public_user(row) if row else None

    def revoke_session(self, token: str) -> None:
        if token:
            with self._connect() as db:
                db.execute("DELETE FROM auth_sessions WHERE token_hash=?", (_hash_token(token),))

    @staticmethod
    def google_redirect_uri() -> str:
        return os.environ.get(
            "CONVOMITRA_GOOGLE_DASHBOARD_REDIRECT_URI",
            "http://localhost:8780/auth/google/callback",
        ).strip()

    def google_authorize_url(self, state: str, nonce: str) -> str:
        client_id = os.environ.get("CONVOMITRA_GOOGLE_CLIENT_ID", "").strip()
        redirect_uri = self.google_redirect_uri()
        parsed = urlsplit(redirect_uri)
        local_http = parsed.scheme == "http" and parsed.hostname == "localhost"
        if (
            not client_id or not os.environ.get("CONVOMITRA_GOOGLE_CLIENT_SECRET", "").strip()
            or not parsed.netloc or not parsed.path.endswith("/auth/google/callback")
            or not (parsed.scheme == "https" or local_http)
        ):
            raise AuthError(
                "Google sign-in is not configured. Add the dashboard callback URI "
                "to your Google OAuth client and set the client ID."
            )
        return GOOGLE_AUTHORIZE + "?" + urlencode({
            "client_id": client_id, "redirect_uri": redirect_uri,
            "response_type": "code", "scope": "openid email profile",
            "state": state, "nonce": nonce, "prompt": "select_account",
        })

    def exchange_google_code(self, code: str) -> str:
        client_id = os.environ.get("CONVOMITRA_GOOGLE_CLIENT_ID", "").strip()
        client_secret = os.environ.get("CONVOMITRA_GOOGLE_CLIENT_SECRET", "").strip()
        redirect_uri = self.google_redirect_uri()
        if not client_id or not client_secret or not redirect_uri:
            raise AuthError("Google OAuth credentials are not configured.")
        payload = urlencode({
            "code": code, "client_id": client_id, "client_secret": client_secret,
            "redirect_uri": redirect_uri, "grant_type": "authorization_code",
        }).encode("ascii")
        request = Request(
            GOOGLE_TOKEN, data=payload, method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with urlopen(request, timeout=10) as response:
                result = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise AuthError("Google sign-in could not be completed.") from exc
        return str(result.get("id_token", ""))
