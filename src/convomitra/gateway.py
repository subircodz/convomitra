"""Invite-only CONVOMITRA gateway.

The gateway is the only internet-facing process. Tenant dashboards and WhatsApp
connectors bind to loopback and are reached only through an authenticated proxy.
"""
from __future__ import annotations

import atexit
import base64
import hashlib
import hmac
import json
import os
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict, deque
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from convomitra.core.accounts import AccountStore
from convomitra.core.email_otp import EmailOtpStore, send_email_otp

ROOT = Path(__file__).resolve().parents[2]
HOST = "127.0.0.1"
PORT = int(os.environ.get("CONVOMITRA_GATEWAY_PORT", "8080"))
DATA_ROOT = Path(os.environ.get(
    "CONVOMITRA_GATEWAY_DATA",
    Path.home() / ".local/share/convomitra/gateway",
)).expanduser().resolve()
ACCOUNT_DB = DATA_ROOT / "gateway.sqlite3"
TENANTS_ROOT = Path(os.environ.get(
    "CONVOMITRA_TENANTS_DIR",
    Path.home() / ".local/share/convomitra/tenants",
)).expanduser().resolve()
COOKIE_NAME = "convomitra_session"
CSRF_COOKIE = "convomitra_csrf"
SESSION_SECONDS = 12 * 60 * 60
LEGACY_DASHBOARD_URL = os.environ.get("CONVOMITRA_OWNER_DASHBOARD_URL", "http://127.0.0.1:8780")
PUBLIC_BASE_URL = os.environ.get("CONVOMITRA_PUBLIC_BASE_URL", "").rstrip("/")
EDGE_PROXY_SECRET = os.environ.get("CONVOMITRA_EDGE_PROXY_SECRET", "")
OWNER_PROXY_TOKEN = os.environ.get("CONVOMITRA_GATEWAY_PROXY_TOKEN", "")
GOOGLE_CLIENT_ID = os.environ.get("CONVOMITRA_GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.environ.get("CONVOMITRA_GOOGLE_CLIENT_SECRET", "")
SMTP_READY = all(os.environ.get(k) for k in (
    "CONVOMITRA_SMTP_HOST", "CONVOMITRA_SMTP_USERNAME",
    "CONVOMITRA_SMTP_PASSWORD", "CONVOMITRA_SMTP_FROM",
))


@dataclass(frozen=True)
class OIDCProviderConfig:
    """Provider-specific OIDC endpoints behind a provider-neutral sign-in flow."""

    name: str
    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    tokeninfo_endpoint: str


OIDC_PROVIDERS = {
    "google": OIDCProviderConfig(
        name="google",
        issuer="https://accounts.google.com",
        authorization_endpoint="https://accounts.google.com/o/oauth2/v2/auth",
        token_endpoint="https://oauth2.googleapis.com/token",
        tokeninfo_endpoint="https://oauth2.googleapis.com/tokeninfo",
    ),
}
GOOGLE_OIDC = OIDC_PROVIDERS["google"]

DATA_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
TENANTS_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
try:
    os.chmod(DATA_ROOT, 0o700)
    os.chmod(TENANTS_ROOT, 0o700)
except OSError:
    pass

ACCOUNTS = AccountStore(ACCOUNT_DB, max_accounts=4, session_lifetime_seconds=SESSION_SECONDS)


def _load_otp_pepper() -> str:
    configured = os.environ.get("CONVOMITRA_OTP_PEPPER", "")
    if len(configured) >= 32:
        return configured
    secret_path = DATA_ROOT / "otp-pepper"
    try:
        secret = secret_path.read_text(encoding="ascii").strip()
    except FileNotFoundError:
        secret = secrets.token_urlsafe(48)
        descriptor = os.open(secret_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="ascii") as handle:
            handle.write(secret)
    if len(secret) < 32:
        raise RuntimeError("The stored OTP secret is invalid. Back it up before replacing it.")
    return secret


OTP = EmailOtpStore(ACCOUNT_DB, pepper=_load_otp_pepper())
RATE_LOCK = threading.Lock()
RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
OAUTH_LOCK = threading.Lock()
OAUTH_STATES: dict[str, dict[str, Any]] = {}


class IdentityStore:
    """Verified email identities and short-lived pre-registration challenges."""

    def __init__(self, path: Path) -> None:
        self.path = path
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS account_emails (
                    account_id TEXT PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    verified_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pending_emails (
                    challenge_account_id TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=10000")
        try:
            with db:
                yield db
        finally:
            db.close()

    def email_for(self, account_id: str) -> str | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT email FROM account_emails WHERE account_id=?", (account_id,)
            ).fetchone()
        return row["email"] if row else None

    def account_for_email(self, email: str) -> str | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT account_id FROM account_emails WHERE email=? COLLATE NOCASE",
                (email,),
            ).fetchone()
        return row["account_id"] if row else None

    def add_pending(self, challenge_account_id: str, email: str) -> None:
        with self.connect() as db:
            db.execute(
                "INSERT OR REPLACE INTO pending_emails VALUES (?, ?, ?)",
                (challenge_account_id, email.lower(), datetime.now(UTC).isoformat()),
            )

    def pending(self, challenge_account_id: str) -> str | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT email FROM pending_emails WHERE challenge_account_id=?",
                (challenge_account_id,),
            ).fetchone()
        return row["email"] if row else None

    def finish_pending(self, challenge_account_id: str, account_id: str) -> str | None:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT email FROM pending_emails WHERE challenge_account_id=?",
                (challenge_account_id,),
            ).fetchone()
            if not row:
                return None
            email = str(row["email"])
            db.execute(
                "INSERT INTO account_emails(account_id,email,verified_at) VALUES(?,?,?)",
                (account_id, email, datetime.now(UTC).isoformat()),
            )
            db.execute(
                "DELETE FROM pending_emails WHERE challenge_account_id=?",
                (challenge_account_id,),
            )
        return email

    def link_verified(self, account_id: str, email: str) -> None:
        with self.connect() as db:
            db.execute(
                "INSERT INTO account_emails(account_id,email,verified_at) VALUES(?,?,?) "
                "ON CONFLICT(account_id) DO UPDATE SET email=excluded.email, "
                "verified_at=excluded.verified_at",
                (account_id, email.lower(), datetime.now(UTC).isoformat()),
            )


IDENTITIES = IdentityStore(ACCOUNT_DB)


def _rate_limit(key: str, *, maximum: int = 8, window: int = 300) -> bool:
    now = time.monotonic()
    with RATE_LOCK:
        bucket = RATE_BUCKETS[key]
        while bucket and now - bucket[0] > window:
            bucket.popleft()
        if len(bucket) >= maximum:
            return False
        bucket.append(now)
    return True


def _base_environment() -> dict[str, str]:
    allowed = {"PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT"}
    return {key: value for key, value in os.environ.items() if key in allowed}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class TenantRuntime:
    """One isolated dashboard and connector pair per invited account."""

    def __init__(self, account_id: str) -> None:
        self.account_id = account_id
        self.root = (TENANTS_ROOT / account_id).resolve()
        if self.root.parent != TENANTS_ROOT:
            raise ValueError("Invalid tenant identity.")
        self.connector_dir = self.root / "connector"
        self.app_db = self.root / "application.sqlite3"
        self.connector_port = _free_port()
        self.proxy_token = secrets.token_urlsafe(32)
        self.dashboard_port = _free_port()
        while self.dashboard_port == self.connector_port:
            self.dashboard_port = _free_port()
        self.connector_process: subprocess.Popen | None = None
        self.dashboard_process: subprocess.Popen | None = None
        self.lock = threading.RLock()

    def _alive(self, process: subprocess.Popen | None) -> bool:
        return process is not None and process.poll() is None

    def start(self) -> None:
        with self.lock:
            self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.connector_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            try:
                os.chmod(self.root, 0o700)
                os.chmod(self.connector_dir, 0o700)
            except OSError:
                pass
            connector_env = _base_environment()
            connector_env.update({
                "CONVOMITRA_CONNECTOR_DATA_DIR": str(self.connector_dir),
                "CONVOMITRA_CONNECTOR_PORT": str(self.connector_port),
                "CONVOMITRA_DASHBOARD_URL": f"http://127.0.0.1:{self.dashboard_port}",
                "CONVOMITRA_ENABLE_OUTBOUND_DISPATCH": "false",
                "CONVOMITRA_MAX_NIGHTLY_CONTACTS": "5",
                "CONVOMITRA_SUPPRESS_QR_LOG": "true",
            })
            npm = shutil.which("npm")
            if not npm:
                raise RuntimeError("Node.js/npm is not installed on the CONVOMITRA host.")
            connector_package = ROOT / "whatsapp-connector" / "node_modules"
            if not connector_package.is_dir():
                raise RuntimeError("WhatsApp connector dependencies are missing. Run npm install first.")
            if not self._alive(self.connector_process):
                log_fd = os.open(self.root / "connector.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                with os.fdopen(log_fd, "ab", buffering=0) as log_file:
                    self.connector_process = subprocess.Popen(
                        [npm, "start"], cwd=ROOT / "whatsapp-connector",
                        env=connector_env, stdin=subprocess.DEVNULL,
                        stdout=log_file, stderr=subprocess.STDOUT,
                        close_fds=True,
                    )
            token_path = self.connector_dir / "api-token"
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if self.connector_process.poll() is not None:
                    raise RuntimeError("The tenant WhatsApp connector stopped during startup.")
                if token_path.is_file() and token_path.stat().st_size >= 32:
                    break
                time.sleep(0.2)
            else:
                raise RuntimeError("The tenant WhatsApp connector did not become ready.")
            dashboard_env = _base_environment()
            dashboard_env.update({
                "PYTHONPATH": str(ROOT / "src"),
                "CONVOMITRA_CONNECTOR_DB": str(self.connector_dir / "whatsapp.sqlite3"),
                "CONVOMITRA_CONNECTOR_TOKEN": str(token_path),
                "CONVOMITRA_APP_DB": str(self.app_db),
                "CONVOMITRA_CONNECTOR_URL": f"http://127.0.0.1:{self.connector_port}",
                "CONVOMITRA_DASHBOARD_PORT": str(self.dashboard_port),
                "CONVOMITRA_LLM_PROVIDER": "ollama",
                "CONVOMITRA_OLLAMA_MODEL": "phi3:mini",
                "CONVOMITRA_ENABLE_OUTBOUND_DISPATCH": "false",
                "CONVOMITRA_DISABLE_PROJECT_DOTENV": "true",
                "CONVOMITRA_GATEWAY_PROXY_MODE": "true",
                "CONVOMITRA_GATEWAY_PROXY_TOKEN": self.proxy_token,
            })
            if not self._alive(self.dashboard_process):
                log_fd = os.open(self.root / "dashboard.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                with os.fdopen(log_fd, "ab", buffering=0) as log_file:
                    self.dashboard_process = subprocess.Popen(
                        [sys.executable, "-m", "convomitra.dashboard"],
                        cwd=self.root, env=dashboard_env, stdin=subprocess.DEVNULL,
                        stdout=log_file, stderr=subprocess.STDOUT,
                        close_fds=True,
                    )
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if self.dashboard_process.poll() is not None:
                    raise RuntimeError("The tenant dashboard stopped during startup.")
                try:
                    with urllib.request.urlopen(
                        f"http://127.0.0.1:{self.dashboard_port}/", timeout=1
                    ):
                        return
                except (OSError, urllib.error.URLError):
                    time.sleep(0.2)
            raise RuntimeError("The tenant dashboard did not become ready.")

    def stop(self) -> None:
        with self.lock:
            for process in (self.dashboard_process, self.connector_process):
                if process and process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=3)
            self.dashboard_process = None
            self.connector_process = None


class TenantRuntimeManager:
    def __init__(self) -> None:
        self._runtimes: dict[str, TenantRuntime] = {}
        self._lock = threading.RLock()

    def ensure(self, account_id: str) -> TenantRuntime:
        with self._lock:
            runtime = self._runtimes.get(account_id)
            if runtime is None:
                runtime = TenantRuntime(account_id)
                self._runtimes[account_id] = runtime
            runtime.start()
            return runtime

    def stop(self, account_id: str) -> None:
        with self._lock:
            runtime = self._runtimes.pop(account_id, None)
        if runtime:
            runtime.stop()


RUNTIMES = TenantRuntimeManager()


def _google_start(handler: BaseHTTPRequestHandler) -> None:
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET or not PUBLIC_BASE_URL:
        handler.send_error(503, "Google sign-in is not configured on this server.")
        return
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = hashlib.sha256(verifier.encode()).digest()
    import base64
    challenge_text = base64.urlsafe_b64encode(challenge).rstrip(b"=").decode()
    with OAUTH_LOCK:
        OAUTH_STATES[state] = {
            "nonce": nonce, "verifier": verifier,
            "expires": time.monotonic() + 600,
        }
    params = urllib.parse.urlencode({
        "client_id": GOOGLE_CLIENT_ID,
        "redirect_uri": PUBLIC_BASE_URL + "/auth/google/callback",
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge_text,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    })
    handler.send_response(302)
    secure = "; Secure" if os.environ.get("CONVOMITRA_COOKIE_SECURE", "true").lower() != "false" else ""
    handler.send_header("Set-Cookie", f"convomitra_oauth_state={state}; HttpOnly; SameSite=Lax; Path=/auth/google; Max-Age=600{secure}")
    handler.send_header("Location", GOOGLE_OIDC.authorization_endpoint + "?" + params)
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()


def _google_callback(handler: BaseHTTPRequestHandler) -> None:
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(handler.path).query)
    state = (query.get("state") or [""])[0]
    code = (query.get("code") or [""])[0]
    with OAUTH_LOCK:
        state_data = OAUTH_STATES.pop(state, None)
    state_cookie = _cookie_value(handler, "convomitra_oauth_state")
    if not state_data or not hmac.compare_digest(state_cookie, state) or state_data["expires"] < time.monotonic() or not code:
        handler.send_error(400, "Google sign-in state is invalid or expired.")
        return
    token_request = urllib.request.Request(
        "https://oauth2.googleapis.com/token",
        data=urllib.parse.urlencode({
            "code": code,
            "client_id": GOOGLE_CLIENT_ID,
            "client_secret": GOOGLE_CLIENT_SECRET,
            "redirect_uri": PUBLIC_BASE_URL + "/auth/google/callback",
            "grant_type": "authorization_code",
            "code_verifier": state_data["verifier"],
        }).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(token_request, timeout=12) as response:
            token_data = json.loads(response.read())
        id_token = token_data.get("id_token", "")
        if not id_token:
            raise ValueError("Google did not return an identity token.")
        verify_url = GOOGLE_OIDC.tokeninfo_endpoint + "?" + urllib.parse.urlencode({
            "id_token": id_token,
        })
        with urllib.request.urlopen(verify_url, timeout=12) as response:
            claims = json.loads(response.read())
        token_parts = id_token.split(".")
        if len(token_parts) != 3:
            raise ValueError("Google returned a malformed identity token.")
        payload_part = token_parts[1] + "=" * (-len(token_parts[1]) % 4)
        signed_claims = json.loads(base64.urlsafe_b64decode(payload_part))
        now = int(time.time())
        if (
            claims.get("iss") not in {"accounts.google.com", GOOGLE_OIDC.issuer}
            or claims.get("aud") != GOOGLE_CLIENT_ID
            or signed_claims.get("nonce") != state_data["nonce"]
            or claims.get("email_verified") not in {True, "true"}
            or int(claims.get("exp", "0")) <= now
        ):
            raise ValueError("Google identity token validation failed.")
        account_id = IDENTITIES.account_for_email(str(claims.get("email", "")).lower())
        account = next(
            (item for item in ACCOUNTS.list_accounts(_admin_id())
             if item["id"] == account_id and item["status"] == "active"),
            None,
        ) if account_id else None
        if not account:
            handler.send_error(403, "This Google account is not linked to an invited CONVOMITRA account.")
            return
        _set_session(handler, account)
    except (OSError, urllib.error.URLError, ValueError, KeyError, TypeError) as exc:
        handler.send_error(401, "Google sign-in could not be verified: " + str(exc))


def _admin_id() -> str:
    accounts = ACCOUNTS.list_accounts_for_bootstrap()
    admin = next((row for row in accounts if row["role"] == "admin"), None)
    if not admin:
        raise RuntimeError("No bootstrap administrator exists.")
    return str(admin["id"])


def _session(handler: BaseHTTPRequestHandler) -> tuple[dict[str, str] | None, str]:
    cookie = SimpleCookie()
    cookie.load(handler.headers.get("Cookie", ""))
    morsel = cookie.get(COOKIE_NAME)
    token = morsel.value if morsel else ""
    return ACCOUNTS.authenticate_session(token), token


def _set_session(handler: BaseHTTPRequestHandler, account: dict[str, str]) -> None:
    session = ACCOUNTS.create_session(account["id"])
    secure = os.environ.get("CONVOMITRA_COOKIE_SECURE", "true").lower() != "false"
    suffix = "; Secure" if secure else ""
    handler.send_response(303)
    handler.send_header("Set-Cookie", "convomitra_oauth_state=; HttpOnly; SameSite=Lax; Path=/auth/google; Max-Age=0; Secure")
    handler.send_header("Location", "/")
    handler.send_header(
        "Set-Cookie",
        f"{COOKIE_NAME}={session['session_token']}; HttpOnly; SameSite=Lax; Path=/; Max-Age={SESSION_SECONDS}{suffix}",
    )
    handler.send_header(
        "Set-Cookie",
        f"{CSRF_COOKIE}={session['csrf_token']}; SameSite=Strict; Path=/; Max-Age={SESSION_SECONDS}{suffix}",
    )
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()


def _cookie_value(handler: BaseHTTPRequestHandler, name: str) -> str:
    cookie = SimpleCookie()
    cookie.load(handler.headers.get("Cookie", ""))
    morsel = cookie.get(name)
    return morsel.value if morsel else ""


def _json(handler: BaseHTTPRequestHandler, status: int, payload: Any) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(body)


def _read_json(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    try:
        length = int(handler.headers.get("Content-Length", "0"))
    except ValueError as exc:
        raise ValueError("Invalid request length.") from exc
    if length < 0 or length > 16_384:
        raise ValueError("Request body is too large.")
    if length == 0:
        return {}
    data = json.loads(handler.rfile.read(length))
    if not isinstance(data, dict):
        raise ValueError("A JSON object is required.")
    return data


def _same_origin(handler: BaseHTTPRequestHandler) -> bool:
    origin = handler.headers.get("Origin", "")
    if not origin:
        return False
    default_proto = "http" if os.environ.get("CONVOMITRA_COOKIE_SECURE", "true").lower() == "false" else "https"
    forwarded_proto = handler.headers.get("X-Forwarded-Proto", default_proto).split(",")[0].strip()
    host = handler.headers.get("X-Forwarded-Host", handler.headers.get("Host", ""))
    expected = f"{forwarded_proto}://{host}"
    return hmac.compare_digest(origin.rstrip("/"), expected.rstrip("/"))


def _edge_allowed(handler: BaseHTTPRequestHandler) -> bool:
    if len(EDGE_PROXY_SECRET) < 32:
        return False
    supplied = handler.headers.get("X-Convomitra-Proxy-Token", "")
    return hmac.compare_digest(supplied, EDGE_PROXY_SECRET)


def _csrf_ok(handler: BaseHTTPRequestHandler, session_token: str) -> bool:
    csrf = _cookie_value(handler, CSRF_COOKIE)
    supplied = handler.headers.get("X-CSRF-Token", "")
    return bool(
        _same_origin(handler)
        and csrf
        and hmac.compare_digest(csrf, supplied)
        and ACCOUNTS.verify_csrf(session_token, supplied)
    )


def _proxy(
    handler: BaseHTTPRequestHandler,
    runtime_url: str,
    *,
    proxy_token: str | None = None,
) -> None:
    path = urllib.parse.urlsplit(handler.path).path
    if path == "/api/inbound" or not path.startswith("/api/"):
        _json(handler, 404, {"error": "Not found."})
        return
    if handler.command not in {"GET", "POST", "DELETE"}:
        _json(handler, 405, {"error": "Method not allowed."})
        return
    body = None
    if handler.command in {"POST", "DELETE"}:
        try:
            length = int(handler.headers.get("Content-Length", "0"))
        except ValueError:
            return _json(handler, 400, {"error": "Invalid request length."})
        if length < 0 or length > 16_384:
            return _json(handler, 413, {"error": "Request body is too large."})
        body = handler.rfile.read(length)
    request = urllib.request.Request(
        runtime_url + handler.path,
        data=body,
        method=handler.command,
        headers={
            "Content-Type": "application/json",
            **({"X-Convomitra-Gateway-Token": proxy_token} if proxy_token else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = response.read()
            handler.send_response(response.status)
            handler.send_header("Content-Type", response.headers.get("Content-Type", "application/json"))
            handler.send_header("Content-Length", str(len(result)))
            handler.send_header("Cache-Control", "no-store")
            handler.end_headers()
            handler.wfile.write(result)
    except urllib.error.HTTPError as exc:
        result = exc.read()
        handler.send_response(exc.code)
        handler.send_header("Content-Type", exc.headers.get("Content-Type", "application/json"))
        handler.send_header("Content-Length", str(len(result)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(result)
    except (OSError, urllib.error.URLError, TimeoutError):
        _json(handler, 503, {"error": "CONVOMITRA is currently offline. Please contact Subir to turn on the server."})


class GatewayHandler(BaseHTTPRequestHandler):
    server_version = "CONVOMITRA-Gateway/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        safe_path = urllib.parse.urlsplit(self.path).path
        print(f"gateway: {self.command} {safe_path} {self.protocol_version}", flush=True)

    def do_GET(self) -> None:
        if not _edge_allowed(self):
            return _json(self, 403, {"error": "Gateway proxy authentication failed."})
        if self.path == "/favicon.svg":
            favicon = ROOT / "src/convomitra/favicon.svg"
            if not favicon.is_file():
                return _json(self, 404, {"error": "Favicon not found."})
            body = favicon.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/auth/google/start"):
            return _google_start(self)
        if self.path.startswith("/auth/google/callback"):
            return _google_callback(self)
        if self.path == "/" or self.path == "/index.html":
            account, _ = _session(self)
            if not account:
                return self._portal()
            return self._portal(authenticated=account)
        if self.path == "/app":
            account, _ = _session(self)
            if not account:
                return _json(self, 401, {"error": "Sign in required."})
            if account["role"] == "admin":
                return self._proxy_owner("/dashboard")
            try:
                runtime = RUNTIMES.ensure(account["id"])
                return _proxy_html(
                    self,
                    f"http://127.0.0.1:{runtime.dashboard_port}/dashboard",
                    proxy_token=runtime.proxy_token,
                )
            except Exception:
                return _json(self, 503, {
                    "error": "CONVOMITRA is currently offline. Please contact Subir to turn on the server."
                })
        if self.path == "/api/me":
            account, _ = _session(self)
            if not account:
                return _json(self, 401, {"error": "Sign in required."})
            return _json(self, 200, {
                "username": account["username"], "role": account["role"],
                "email": IDENTITIES.email_for(account["id"]),
            })
        if self.path == "/api/accounts":
            account, _ = _session(self)
            if not account:
                return _json(self, 401, {"error": "Sign in required."})
            if account["role"] != "admin":
                return _json(self, 403, {"error": "Administrator access required."})
            return _json(self, 200, ACCOUNTS.list_accounts(account["id"]))
        if self.path.startswith("/api/"):
            account, _ = _session(self)
            if not account:
                return _json(self, 401, {"error": "Sign in required."})
            if account["role"] == "admin":
                return _proxy(self, LEGACY_DASHBOARD_URL, proxy_token=OWNER_PROXY_TOKEN)
            try:
                runtime = RUNTIMES.ensure(account["id"])
                return _proxy(
                    self,
                    f"http://127.0.0.1:{runtime.dashboard_port}",
                    proxy_token=runtime.proxy_token,
                )
            except Exception:
                return _json(self, 503, {
                    "error": "CONVOMITRA is currently offline. Please contact Subir to turn on the server."
                })
        return _json(self, 404, {"error": "Not found."})

    def _proxy_owner(self, path: str) -> None:
        return _proxy_html(
            self, LEGACY_DASHBOARD_URL + path, proxy_token=OWNER_PROXY_TOKEN
        )

    def _portal(self, authenticated: dict[str, str] | None = None) -> None:
        html = (ROOT / "src/convomitra/gateway.html").read_text(encoding="utf-8")
        body = html.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _authenticated(self, *, mutation: bool = False):
        account, token = _session(self)
        if not account:
            _json(self, 401, {"error": "Sign in required."})
            return None
        if mutation and not _csrf_ok(self, token):
            _json(self, 403, {"error": "Request origin or CSRF token is invalid."})
            return None
        return account

    def do_POST(self) -> None:
        if not _edge_allowed(self):
            return _json(self, 403, {"error": "Gateway proxy authentication failed."})
        ip = self.client_address[0]
        try:
            if self.path in {"/api/register/start", "/api/register/complete", "/api/login", "/api/login/verify"} and not _same_origin(self):
                return _json(self, 403, {"error": "Request origin is invalid."})
            if self.path == "/api/register/start":
                if not _rate_limit("register:" + ip, maximum=4):
                    return _json(self, 429, {"error": "Too many registration attempts. Try later."})
                if not SMTP_READY:
                    return _json(self, 503, {"error": "Email verification is not configured. Ask the administrator to configure SMTP."})
                data = _read_json(self)
                email = str(data.get("email", "")).strip().lower()
                if not _rate_limit("register-email:" + email, maximum=3, window=3600):
                    return _json(self, 429, {"error": "Too many verification requests for this email. Try later."})
                challenge_account_id = "pending-" + secrets.token_urlsafe(18)
                challenge = OTP.issue(challenge_account_id, email)
                IDENTITIES.add_pending(challenge_account_id, email)
                try:
                    send_email_otp(email, challenge["code"])
                except RuntimeError:
                    OTP.cancel(challenge["challenge_token"])
                    return _json(self, 503, {"error": "Email delivery failed. Registration was not completed."})
                return _json(self, 200, {
                    "challenge_token": challenge["challenge_token"],
                    "message": "Check your email for a six-digit verification code.",
                })
            if self.path == "/api/register/complete":
                if not _rate_limit("register-complete:" + ip, maximum=6):
                    return _json(self, 429, {"error": "Too many attempts. Try later."})
                data = _read_json(self)
                challenge_token = str(data.get("challenge_token", ""))
                challenge_account_id = OTP.verify(challenge_token, str(data.get("code", "")))
                if not challenge_account_id:
                    return _json(self, 400, {"error": "The verification code is invalid or expired."})
                email = IDENTITIES.pending(challenge_account_id)
                if not email:
                    return _json(self, 400, {"error": "Registration verification has expired."})
                if IDENTITIES.account_for_email(email):
                    return _json(self, 409, {"error": "This email is already linked to an account."})
                account = ACCOUNTS.register(
                    str(data.get("invitation", "")),
                    str(data.get("username", "")),
                    str(data.get("password", "")),
                )
                IDENTITIES.finish_pending(challenge_account_id, account["id"])
                return _session_json(self, account)
            if self.path == "/api/login":
                if not _rate_limit("login:" + ip, maximum=8):
                    return _json(self, 429, {"error": "Too many sign-in attempts. Try later."})
                data = _read_json(self)
                account = ACCOUNTS.authenticate_password(
                    str(data.get("username", "")), str(data.get("password", ""))
                )
                if not account:
                    return _json(self, 401, {"error": "Username or password is incorrect."})
                email = IDENTITIES.email_for(account["id"])
                if email:
                    if not SMTP_READY:
                        return _json(self, 503, {"error": "Email verification is unavailable. Ask the administrator."})
                    challenge = OTP.issue(account["id"], email)
                    try:
                        send_email_otp(email, challenge["code"])
                    except RuntimeError:
                        OTP.cancel(challenge["challenge_token"])
                        return _json(self, 503, {"error": "Email delivery failed."})
                    return _json(self, 200, {
                        "otp_required": True,
                        "challenge_token": challenge["challenge_token"],
                    })
                return _session_json(self, account)
            if self.path == "/api/login/verify":
                if not _rate_limit("login-otp:" + ip, maximum=8):
                    return _json(self, 429, {"error": "Too many verification attempts. Try later."})
                data = _read_json(self)
                account_id = OTP.verify(
                    str(data.get("challenge_token", "")), str(data.get("code", ""))
                )
                if not account_id:
                    return _json(self, 400, {"error": "The verification code is invalid or expired."})
                account = next(
                    (row for row in ACCOUNTS.list_accounts(_admin_id())
                     if row["id"] == account_id and row["status"] == "active"),
                    None,
                )
                if not account:
                    return _json(self, 401, {"error": "Account is unavailable."})
                return _session_json(self, account)
            if self.path == "/api/logout":
                account = self._authenticated(mutation=True)
                if not account:
                    return
                _, token = _session(self)
                ACCOUNTS.revoke_session(token)
                self.send_response(204)
                self.send_header("Set-Cookie", f"{COOKIE_NAME}=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0; Secure")
                self.send_header("Set-Cookie", f"{CSRF_COOKIE}=; SameSite=Strict; Path=/; Max-Age=0; Secure")
                self.end_headers()
                return
            # Dashboard mutations are protected by the exact browser Origin check
            # and gateway session. Gateway-owned account operations below additionally
            # require the synchronizer CSRF token.
            if (
                self.path.startswith("/api/")
                and not self.path.startswith("/api/invitations")
                and not self.path.startswith("/api/accounts")
            ):
                if not _same_origin(self):
                    return _json(self, 403, {"error": "Request origin is invalid."})
                account, _ = _session(self)
                if not account:
                    return _json(self, 401, {"error": "Sign in required."})
                if account["role"] == "admin":
                    return _proxy(
                        self, LEGACY_DASHBOARD_URL, proxy_token=OWNER_PROXY_TOKEN
                    )
                runtime = RUNTIMES.ensure(account["id"])
                return _proxy(
                    self,
                    f"http://127.0.0.1:{runtime.dashboard_port}",
                    proxy_token=runtime.proxy_token,
                )

            account = self._authenticated(mutation=True)
            if not account:
                return
            if self.path == "/api/invitations":
                if account["role"] != "admin":
                    return _json(self, 403, {"error": "Administrator access required."})
                data = _read_json(self)
                invitation = ACCOUNTS.create_invitation(
                    account["id"], expires_in_seconds=int(data.get("expires_in_seconds", 86400))
                )
                return _json(self, 201, invitation)
            if self.path == "/api/invitations/revoke":
                if account["role"] != "admin":
                    return _json(self, 403, {"error": "Administrator access required."})
                data = _read_json(self)
                revoked = ACCOUNTS.revoke_invitation(
                    account["id"], str(data.get("token", ""))
                )
                return _json(self, 200, {"revoked": revoked})
            if self.path == "/api/accounts/email/start":
                data = _read_json(self)
                email = str(data.get("email", "")).strip().lower()
                if not SMTP_READY:
                    return _json(self, 503, {"error": "Email verification is not configured."})
                existing = IDENTITIES.account_for_email(email)
                if existing and existing != account["id"]:
                    return _json(self, 409, {"error": "This email is already linked to another account."})
                challenge = OTP.issue(account["id"], email)
                try:
                    send_email_otp(email, challenge["code"])
                except RuntimeError:
                    OTP.cancel(challenge["challenge_token"])
                    return _json(self, 503, {"error": "Email delivery failed."})
                IDENTITIES.add_pending(account["id"], email)
                return _json(self, 200, {"challenge_token": challenge["challenge_token"]})
            if self.path == "/api/accounts/email/verify":
                data = _read_json(self)
                verified_id = OTP.verify(
                    str(data.get("challenge_token", "")), str(data.get("code", ""))
                )
                if verified_id != account["id"]:
                    return _json(self, 400, {"error": "The verification code is invalid or expired."})
                email = IDENTITIES.pending(account["id"])
                if not email:
                    return _json(self, 400, {"error": "Email verification expired."})
                IDENTITIES.link_verified(account["id"], email)
                with IDENTITIES.connect() as db:
                    db.execute("DELETE FROM pending_emails WHERE challenge_account_id=?", (account["id"],))
                return _json(self, 200, {"verified": True})
            if self.path.startswith("/api/accounts/") and self.path.endswith("/disable"):
                if account["role"] != "admin":
                    return _json(self, 403, {"error": "Administrator access required."})
                target_id = self.path[len("/api/accounts/"):-len("/disable")].strip("/")
                if not target_id or "/" in target_id:
                    return _json(self, 400, {"error": "Invalid account identifier."})
                changed = ACCOUNTS.disable_account(account["id"], target_id)
                RUNTIMES.stop(target_id)
                return _json(self, 200, {"disabled": changed})
            if account["role"] == "admin":
                return _proxy(
                    self, LEGACY_DASHBOARD_URL, proxy_token=OWNER_PROXY_TOKEN
                )
            runtime = RUNTIMES.ensure(account["id"])
            return _proxy(
                self,
                f"http://127.0.0.1:{runtime.dashboard_port}",
                proxy_token=runtime.proxy_token,
            )
        except (ValueError, PermissionError, KeyError) as exc:
            return _json(self, 400, {"error": str(exc)})
        except Exception:
            return _json(self, 500, {"error": "The request could not be completed."})

    def do_DELETE(self) -> None:
        self.do_POST()

    def _send_portal_redirect(self) -> None:
        self.send_response(303)
        self.send_header("Location", "/")
        self.end_headers()


def _session_json(handler: BaseHTTPRequestHandler, account: dict[str, str]) -> None:
    session = ACCOUNTS.create_session(account["id"])
    secure = os.environ.get("CONVOMITRA_COOKIE_SECURE", "true").lower() != "false"
    suffix = "; Secure" if secure else ""
    handler.send_response(200)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header(
        "Set-Cookie",
        f"{COOKIE_NAME}={session['session_token']}; HttpOnly; SameSite=Lax; Path=/; Max-Age={SESSION_SECONDS}{suffix}",
    )
    handler.send_header(
        "Set-Cookie",
        f"{CSRF_COOKIE}={session['csrf_token']}; SameSite=Strict; Path=/; Max-Age={SESSION_SECONDS}{suffix}",
    )
    payload = json.dumps({
        "authenticated": True, "username": account["username"],
        "role": account["role"], "csrf": session["csrf_token"],
    }).encode()
    handler.send_header("Content-Length", str(len(payload)))
    handler.end_headers()
    handler.wfile.write(payload)


def _proxy_html(
    handler: BaseHTTPRequestHandler,
    url: str,
    *,
    proxy_token: str | None = None,
) -> None:
    try:
        request = urllib.request.Request(
            url,
            headers=(
                {"X-Convomitra-Gateway-Token": proxy_token}
                if proxy_token else {}
            ),
        )
        with urllib.request.urlopen(request, timeout=8) as response:
            body = response.read()
            content_type = response.headers.get("Content-Type", "text/html; charset=utf-8")
        handler.send_response(200)
        handler.send_header("Content-Type", content_type)
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(body)
    except (OSError, urllib.error.URLError, TimeoutError):
        _json(handler, 503, {
            "error": "CONVOMITRA is currently offline. Please contact Subir to turn on the server."
        })


def _validate_configuration() -> None:
    if len(EDGE_PROXY_SECRET) < 32:
        raise RuntimeError("Set CONVOMITRA_EDGE_PROXY_SECRET to a random value of at least 32 characters.")
    if PUBLIC_BASE_URL:
        parsed_public_url = urllib.parse.urlsplit(PUBLIC_BASE_URL)
        if parsed_public_url.scheme != "https" or not parsed_public_url.netloc:
            raise RuntimeError("CONVOMITRA_PUBLIC_BASE_URL must be an HTTPS origin.")
        if len(OWNER_PROXY_TOKEN) < 32:
            raise RuntimeError("Set CONVOMITRA_GATEWAY_PROXY_TOKEN in both gateway and dashboard environments.")


def main() -> None:
    _validate_configuration()
    if not ACCOUNTS.list_accounts_for_bootstrap():
        username = os.environ.get("CONVOMITRA_BOOTSTRAP_USERNAME", "")
        password = os.environ.get("CONVOMITRA_BOOTSTRAP_PASSWORD", "")
        if username and password:
            ACCOUNTS.bootstrap_admin(username, password)
            print("Created the initial CONVOMITRA administrator account.")
        else:
            print("No administrator exists. Set CONVOMITRA_BOOTSTRAP_USERNAME and "
                  "CONVOMITRA_BOOTSTRAP_PASSWORD, then restart the gateway.")
    print(f"CONVOMITRA gateway listening on http://{HOST}:{PORT}")
    print("Expose only this gateway through your tunnel. Dashboard and connector ports stay loopback-only.")
    server = ThreadingHTTPServer((HOST, PORT), GatewayHandler)
    atexit.register(lambda: [runtime.stop() for runtime in list(RUNTIMES._runtimes.values())])
    server.serve_forever()


if __name__ == "__main__":
    main()
