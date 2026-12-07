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
