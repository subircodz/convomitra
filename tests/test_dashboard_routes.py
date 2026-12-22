from __future__ import annotations

from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread

import pytest

import convomitra.dashboard as dashboard


class AnonymousAuth:
    def get_session_user(self, _token: str) -> None:
        return None


@pytest.fixture
def running_dashboard(tmp_path, monkeypatch: pytest.MonkeyPatch):
    landing = tmp_path / "landing.html"
    landing.write_text("<h1>Public CONVOMITRA landing page</h1>", encoding="utf-8")
    monkeypatch.setattr(dashboard, "LANDING_HTML_PATH", landing)
    monkeypatch.setattr(dashboard, "AUTH", AnonymousAuth())

    server = ThreadingHTTPServer(("127.0.0.1", 0), dashboard.DashboardHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _get(address: tuple[str, int], path: str):
    connection = HTTPConnection(*address, timeout=3)
    connection.request("GET", path)
    response = connection.getresponse()
    result = response.status, response.getheader("Location"), response.read()
    connection.close()
    return result


def test_root_is_public_landing_page(running_dashboard) -> None:
    status, location, body = _get(running_dashboard, "/")
    assert status == 200
    assert location is None
    assert b"Public CONVOMITRA landing page" in body


def test_dashboard_redirects_anonymous_visitors_to_login(running_dashboard) -> None:
    status, location, _ = _get(running_dashboard, "/dashboard")
    assert status == 302
    assert location == "/login"


def test_private_api_rejects_anonymous_visitors(running_dashboard) -> None:
    status, _, body = _get(running_dashboard, "/api/contacts")
    assert status == 401
    assert b"Sign in to continue" in body


def test_password_recovery_pages_are_served(running_dashboard, tmp_path, monkeypatch):
    page = tmp_path / "auth.html"
    page.write_text("<h1>CONVOMITRA account access</h1>", encoding="utf-8")
    monkeypatch.setattr(dashboard, "AUTH_HTML_PATH", page)
    for path in ("/forgot-password", "/reset-password?token=test-token"):
        status, location, body = _get(running_dashboard, path)
        assert status == 200
        assert location is None
        assert b"CONVOMITRA account access" in body


def test_password_recovery_post_routes_call_auth_store(running_dashboard, monkeypatch):
    import json

    class PasswordResetAuth:
        def __init__(self):
            self.requested_email = None
            self.reset = None

        def request_password_reset(self, email):
            self.requested_email = email
            return "If an account exists, check your inbox."

        def reset_password(self, token, password):
            self.reset = (token, password)

    auth = PasswordResetAuth()
    monkeypatch.setattr(dashboard, "AUTH", auth)
    host, port = running_dashboard

    def post(path, payload):
        connection = HTTPConnection(host, port, timeout=3)
        body = json.dumps(payload)
        connection.request(
            "POST",
            path,
            body,
            headers={
                "Content-Type": "application/json",
                "Origin": f"http://{host}:{port}",
            },
        )
        response = connection.getresponse()
        result = response.status, json.loads(response.read())
        connection.close()
        return result

    status, result = post(
        "/auth/password/forgot", {"email": "owner@example.test"}
    )
    assert status == 202
    assert auth.requested_email == "owner@example.test"
    assert "check your inbox" in result["message"].lower()

    status, result = post(
        "/auth/password/reset",
        {"token": "one-time-token", "password": "new-password-long"},
    )
    assert status == 200
    assert auth.reset == ("one-time-token", "new-password-long")
    assert "updated" in result["message"].lower()


def test_google_start_normalizes_loopback_ip_to_localhost(running_dashboard, monkeypatch):
    class GoogleAuth:
        @staticmethod
        def google_redirect_uri():
            return "http://localhost:8780/auth/google/callback"

    host, port = running_dashboard
    monkeypatch.setattr(dashboard, "AUTH", GoogleAuth())
    monkeypatch.setattr(dashboard, "PORT", port)
    status, location, _ = _get(running_dashboard, "/auth/google")
    assert status == 302
    assert location == f"http://localhost:{port}/auth/google"


def test_google_start_does_not_mark_localhost_state_cookie_secure(
    running_dashboard, monkeypatch
):
    class GoogleAuth:
        @staticmethod
        def google_redirect_uri():
            return "http://localhost:8780/auth/google/callback"

        @staticmethod
        def google_authorize_url(state, nonce):
            return "https://accounts.google.com/o/oauth2/v2/auth?state=" + state

    host, port = running_dashboard
    monkeypatch.setattr(dashboard, "AUTH", GoogleAuth())
    connection = HTTPConnection(host, port, timeout=3)
    connection.request("GET", "/auth/google", headers={"Host": f"localhost:{port}"})
    response = connection.getresponse()
    cookie = response.getheader("Set-Cookie", "")
    assert response.status == 302
    assert response.getheader("Location", "").startswith("https://accounts.google.com/")
    assert "convomitra_oauth_state=" in cookie
    assert "Secure" not in cookie
    response.read()
    connection.close()
